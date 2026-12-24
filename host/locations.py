"""Profile-owned routing for two records. No paths come from app messages."""
import hashlib
import os
import re
import stat
import tempfile
import uuid
from pathlib import Path

from .targets import LaunchError

MARKER = ".strata-owner"
OFFLINE = "Data folder unavailable or changed. Reconnect the original drive and refresh the library."


def regular(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise LaunchError("Invalid application record.")
    return info


def check_directory(path, *, required=True):
    try:
        info = path.lstat()
    except FileNotFoundError:
        if required:
            raise LaunchError(OFFLINE) from None
        return
    if not stat.S_ISDIR(info.st_mode):
        raise LaunchError("Expected a directory without symbolic links.")


def atomic_write(path, raw, *, replace):
    # A hard link publishes a complete new file without replacing an existing one.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        published = False
        try:
            temp.write(raw)
            temp.flush()
            os.fsync(temp.fileno())
            temp.close()
            if replace:
                os.replace(temp.name, path)
                published = True
            else:
                try:
                    os.link(temp.name, path)
                except FileExistsError:
                    raise LaunchError("File already exists. Choose a new name.") from None
        finally:
            if not published:
                Path(temp.name).unlink(missing_ok=True)


def matches(path, raw):
    info = regular(path)
    return info is not None and info.st_size == len(raw) and path.read_bytes() == raw


def remove_copies(folder, copies):
    """Leave unrelated files and modified copies alone, including on rollback."""
    complete = True
    for name, raw in copies.items():
        try:
            check_directory(folder)
            path = folder / name
            if not matches(path, raw):
                complete = False
                continue
            path.unlink()
        except (LaunchError, OSError):
            complete = False
    return complete


class Location:
    def __init__(self, profile, package):
        self.profile = Path(profile).resolve()
        key = package.manifest["id"]
        self.default = self.profile / "storage" / package.publisher_id / key
        self.route = self.default.with_name(f".{key}.location")
        self.scope = hashlib.sha256(bytes(self.default)).hexdigest()
        self.name = f"Strata-{key}-{self.scope[:12]}"

    def local(self, create=False):
        for part in (self.default.parent.parent, self.default.parent):
            if create:
                part.mkdir(mode=0o700, exist_ok=True)
            check_directory(part, required=create)

    def current(self):
        self.local()
        info = regular(self.route)
        if info is None:
            return self.default, None
        if info.st_size <= 4200:
            token, _, raw = self.route.read_bytes().partition(b"\n")
            path = Path(os.fsdecode(raw))
            if (re.fullmatch(b"[0-9a-f]{32}", token) and path.is_absolute()
                    and path.name == self.name and ".." not in path.parts and b"\0" not in raw):
                return path, token
        raise LaunchError("Invalid storage location record. No files were changed.")

    def marker(self, token):
        return self.scope.encode() + b"\n" + token

    def folder(self, create=False):
        path, token = self.current()
        if token is None:
            if create:
                self.local(True)
                path.mkdir(mode=0o700, exist_ok=True)
            check_directory(path, required=create)
        else:
            # Never recreate a missing mount point or fall back to an empty local save.
            if path.resolve() != path or not matches(path / MARKER, self.marker(token)):
                raise LaunchError(OFFLINE)
            check_directory(path)
        return path

    def outside(self, parent):
        if not parent.is_absolute() or parent.resolve() != parent:
            raise LaunchError("Choose an absolute local folder without symbolic links.")
        check_directory(parent)
        if parent.is_relative_to(self.profile) or any(
                (p / MARKER).exists() for p in (parent, *parent.parents)):
            raise LaunchError("Choose a folder outside the profile and managed app folders.")

    def destination(self, parent):
        if parent is None:
            return self.default
        self.outside(parent)
        return parent / self.name

    def move(self, parent, records):
        """Caller holds the installed package's exclusive lock throughout."""
        source, old_token = self.current()
        self.folder()
        target = self.destination(parent)
        if target == source:
            raise LaunchError("This is already the active location.")
        self.local(True)
        token = uuid.uuid4().hex.encode() if parent is not None else None
        created = {}
        new_folder = True
        try:
            target.mkdir(mode=0o700)
        except FileExistsError:
            if token:
                raise LaunchError("Destination already exists. Choose another location.") from None
            check_directory(target)
            if any(regular(target / slot) for slot in ("data", "cache")):
                raise LaunchError("The default folder already contains records. No data was moved.")
            new_folder = False
        try:
            items = dict(records)
            if token:
                items[MARKER] = self.marker(token)
            for name, raw in items.items():
                atomic_write(target / name, raw, replace=False)
                created[name] = raw
            if any(not matches(target / name, raw) for name, raw in items.items()):
                raise LaunchError("Could not verify the new copies. The original location is still active.")
            if self.folder() != source or any(not matches(source / name, raw) for name, raw in records.items()):
                raise LaunchError("Source changed. Refresh before moving data.")
            # Commit after verifying the complete destination. Never remove originals before this.
            if token:
                atomic_write(self.route, token + b"\n" + bytes(target), replace=True)
            else:
                self.route.unlink()
        except BaseException:
            # An interruption immediately after the atomic switch must keep the new records.
            if self.current()[0] == target:
                raise
            remove_copies(target, created)
            try:
                if new_folder:
                    target.rmdir()
            except OSError:
                pass
            raise
        # Re-open through the committed route before retiring a single original.
        try:
            if self.folder() != target or any(not matches(target / k, v) for k, v in records.items()):
                raise LaunchError(OFFLINE)
        except (LaunchError, OSError):
            return f"New location unavailable. Originals were kept in {source}. Reconnect the drive."
        old = dict(records)
        if old_token:
            old[MARKER] = self.marker(old_token)
        if not remove_copies(source, old):
            return f"Location changed. Some old copies remain in {source}."
        try:
            source.rmdir()
        except FileNotFoundError:
            pass
        except OSError:
            return f"Location changed. Other files were left in {source}."
        return "Saved data and cache now use the new location."
