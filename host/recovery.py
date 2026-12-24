"""One reversible local release per installation. Never take a recovery path from an app."""
from dataclasses import dataclass
import hashlib
import os
import struct
import tempfile
from typing import TYPE_CHECKING

from .imports import validate
from .locations import atomic_write, check_directory, regular
from .storage import Storage, quota
from .targets import LaunchError

if TYPE_CHECKING:
    from .packages import Package

# Marker, profile scope, incoming digest, save length (-1 means absent), followed
# by the UTF-8 record and the original signed package. A checksum covers all fields.
HEADER = struct.Struct(">8s32s32si")
MAGIC = b"STRREC01"


@dataclass(frozen=True)
class Point:
    app: "Package"
    data: str | None
    target: str
    checksum: str


def needs_reset(package, value):
    if value is None or "save" not in package.manifest:
        return False
    try:
        validate(value, package.manifest["save"])
    except LaunchError:
        return True
    return False


def sync_directory(path):
    fd = os.open(path, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class Recovery:
    def __init__(self, store, current):
        self.store = store
        self.current = current
        self.key = current.manifest["id"]
        self.storage = Storage(store.root, current)
        self.folder = store.root / "recovery" / current.publisher_id
        self.pending = self.folder / (self.key + ".pending")
        self.previous = self.folder / (self.key + ".previous")
        self.scope = bytes.fromhex(self.storage.location.scope)
        for part in (self.folder.parent, self.folder):
            check_directory(part, required=False)

    def size(self):
        info = regular(self.previous)
        return info.st_size if info else 0

    def discard(self):
        if regular(self.previous):
            self.previous.unlink()

    def encode(self, target, value):
        raw = value.encode() if value is not None else b""
        header = HEADER.pack(MAGIC, self.scope, bytes.fromhex(target),
                             len(raw) if value is not None else -1)
        body = header + raw + self.current.raw
        return hashlib.sha256(body).digest() + body

    def read(self, path):
        from .packages import LIMIT, require
        info = regular(path)
        bound = 32 + HEADER.size + quota("data") + LIMIT
        require(info and 32 + HEADER.size < info.st_size <= bound, "Missing or invalid recovery copy.")
        with path.open("rb") as stream:
            checksum = stream.read(32)
            body = stream.read(bound)
        require(len(body) == info.st_size - 32 and hashlib.sha256(body).digest() == checksum,
                "Recovery copy failed its integrity check.")
        magic, scope, target, length = HEADER.unpack_from(body)
        require(magic == MAGIC and scope == self.scope and -1 <= length <= quota("data"),
                "Invalid recovery record for this profile.")
        end = HEADER.size + max(0, length)
        package = self.store.verify(body[end:])
        require(package.manifest["id"] == self.key and package.publisher_id == self.current.publisher_id,
                "Recovery publisher or app changed.")
        require(not self.current.cert or (package.cert and package.cert.keys == self.current.cert.keys),
                "Recovery cannot change the approved signing keys.")
        try:
            value = body[HEADER.size:end].decode() if length >= 0 else None
        except UnicodeError as exc:
            raise LaunchError("Invalid saved data in the recovery copy.") from exc
        return Point(package, value, target.hex(), checksum.hex())

    def point(self):
        point = self.read(self.previous)
        if point.target != self.current.identity:
            raise LaunchError("Recovery copy does not match this release.")
        return point

    def set_data(self, value):
        if self.storage.read("data") == value:
            return
        if value is None:
            self.storage.clear("data")
        else:
            self.storage.write("data", value)
        sync_directory(self.storage.location.folder())

    def reconcile(self):
        """With the package locked, use the committed package digest as the decision."""
        point = self.read(self.pending)
        if self.current.identity == point.target:
            os.replace(self.pending, self.previous)
        elif self.current.identity == point.app.identity:
            self.set_data(point.data)
            self.pending.unlink()
        else:
            raise LaunchError("Interrupted update belongs to another release. Recovery stopped.")
        sync_directory(self.folder)

    def switch(self, package, data, *, clear_cache):
        """Caller owns the original exclusive lock. Also lock the replacement through commit."""
        import fcntl

        original = self.storage.read("data")
        for folder in (self.folder.parent, self.folder):
            folder.mkdir(mode=0o700, exist_ok=True)
            check_directory(folder)
        regular(self.previous)
        path = self.store.path(self.key)
        with tempfile.NamedTemporaryFile(dir=self.store.apps, delete=False) as staged:
            try:
                fcntl.flock(staged.fileno(), fcntl.LOCK_EX)
                staged.write(package.raw)
                staged.flush()
                os.fsync(staged.fileno())
                if regular(self.pending):
                    raise LaunchError("Resolve the unfinished update before continuing.")
                atomic_write(self.pending, self.encode(package.identity, original), replace=True)
                sync_directory(self.folder)
                try:
                    self.set_data(data)
                    if clear_cache:
                        self.storage.clear("cache")
                    os.replace(staged.name, path)
                except Exception:
                    # Keep the journal if the drive is full or disconnected. No page
                    # may open a mismatched save before the next successful repair.
                    self.reconcile()
                    raise
                sync_directory(self.store.apps)
                os.replace(self.pending, self.previous)
                sync_directory(self.folder)
            finally:
                try:
                    os.unlink(staged.name)
                except FileNotFoundError:
                    pass
