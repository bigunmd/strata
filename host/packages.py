"""Signed local archives. Never extract paths supplied by an archive."""
import hashlib
import io
import os
import re
import stat
import tempfile
import tomllib
import zipfile
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .grants import Grants
from .key_policy import KeyPolicy, trusted
from .locations import regular
from .signatures import Certificate, unpack
from .recovery import Recovery, needs_reset
from .transport import endpoint
from .imports import valid_schema
from .storage import Storage
from .targets import ADAPTERS, TARGETS, LaunchError, native_target

SDK_VERSION = 1
MAGIC = b"STRATA\x00\x01"
LIMIT = 32 * 1024 * 1024
NAME = re.compile(r"[a-z][a-z0-9-]{0,62}")
BINARY = re.compile(r"[a-z0-9][a-z0-9_-]{0,80}(?:\.exe)?")
ASSET = re.compile(r"[a-z0-9_-]{1,80}\.(css|js)")
INCLUDE = re.compile(r"<!-- include ([a-z0-9_-]+[.](?:js|css)) -->")


class PackageError(LaunchError):
    pass


def require(condition, message):
    if not condition:
        raise PackageError(message)


def contents(manifest, target):
    """Validate the manifest before using any name as a path."""
    require(isinstance(manifest, dict) and set(manifest) - {"save", "actions", "sdk", "updates"} == {
        "id", "title", "version", "resources", "protocol", "modes"
    }, "Invalid manifest fields.")
    if "sdk" in manifest:
        require(type(manifest["sdk"]) is int and manifest["sdk"] == SDK_VERSION,
                f"Unsupported Strata SDK version. Expected {SDK_VERSION}.")
        require(type(manifest.get("actions")) is int and manifest["actions"] == 1,
                "Strata SDK v1 requires actions = 1.")
    if "updates" in manifest:
        endpoint(manifest["updates"])
    if "save" in manifest:
        require(valid_schema(manifest["save"]), "Invalid save schema.")
    if "actions" in manifest:
        require(type(manifest["actions"]) is int and manifest["actions"] == 1,
                "Unsupported native action contract.")
    app_id, title = manifest["id"], manifest["title"]
    require(NAME.fullmatch(app_id) and app_id != "library", "Invalid application ID.")
    require(isinstance(title, str) and 1 <= len(title) <= 60 and title.isprintable()
            and title.strip() == title, "Invalid title.")
    require(re.fullmatch(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}", manifest["version"]),
            "Expected a three-part app version.")
    require(type(manifest["protocol"]) is int and manifest["protocol"] == 2,
            "This package requires an unsupported protocol.")
    assets = manifest["resources"]
    require(isinstance(assets, list) and len(assets) == len(set(assets))
            and all(ASSET.fullmatch(name) for name in assets), "Invalid UI resources.")
    files = {"index.html", "app.toml", *assets}
    modes = manifest["modes"]
    require(isinstance(modes, dict) and modes, "No native modes declared.")
    for name, mode in modes.items():
        require(NAME.fullmatch(name) and isinstance(mode, dict)
                and set(mode) - {"label"} == {"requires", "variants"}
                and mode["requires"] in ("cpu", "gpu"), "Invalid mode or permission.")
        label = mode.get("label", name)
        require(isinstance(label, str) and 1 <= len(label) <= 64 and label.strip() == label
                and label.isprintable(), "Invalid mode label.")
        variants = mode["variants"]
        require(isinstance(variants, dict) and set(variants) <= TARGETS, "Unknown platform.")
        require(target in variants, f"No {name} variant for {target}.")
        for platform, binary in variants.items():
            require(BINARY.fullmatch(binary),
                    "Invalid binary name.")
            path = f"bin/{platform}/{binary}"
            require(path not in files, "Each mode needs its own native binary.")
            files.add(path)
    return files


@dataclass(frozen=True)
class Package:
    raw: bytes
    manifest: dict
    files: dict
    publisher_id: str
    cert: Certificate | None = None

    @property
    def signing(self):
        if self.cert:
            return f"Ed25519 + ML-DSA-65 · key generation {self.cert.generation}"
        return "Ed25519 · package v1"

    @property
    def publisher(self):
        return self.publisher_id[:16]

    @property
    def identity(self):
        return hashlib.sha256(self.raw).hexdigest()

    def html(self):
        return INCLUDE.sub(lambda m: self.files[m[1]].decode(), self.files["index.html"].decode())


def verify(raw, public_key, target):
    require(target in ADAPTERS, f"No runtime adapter for {target}.")
    require(len(raw) <= LIMIT, "Package exceeds file limits.")
    cert = None
    if len(public_key) == 32:
        require(raw.startswith(MAGIC) and len(MAGIC)+64 < len(raw),
                "Not a supported Strata package. Dual packages need a separate publisher trust file.")
        signature, body = raw[len(MAGIC):len(MAGIC)+64], raw[len(MAGIC)+64:]
        try:
            Ed25519PublicKey.from_public_bytes(public_key).verify(signature, MAGIC + body)
        except (InvalidSignature, ValueError) as exc:
            raise PackageError("Signature mismatch. The file changed or its publisher is not trusted.") from exc
        publisher_id = hashlib.sha256(public_key).hexdigest()
    else:
        body, publisher_id, cert = unpack(raw, public_key)

    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            entries = archive.infolist()
            require(1 <= len(entries) <= 64 and sum(e.file_size for e in entries) <= LIMIT,
                    "Package exceeds file limits.")
            files = {}
            for entry in entries:
                require(entry.compress_type == zipfile.ZIP_STORED and not entry.flag_bits & 1
                        and entry.orig_filename == entry.filename and entry.filename not in files
                        and stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG),
                        "Expected unique, uncompressed regular files.")
                files[entry.filename] = archive.read(entry)
        manifest = tomllib.loads(files["app.toml"].decode())
        require(set(files) == contents(manifest, target), "Missing or undeclared package files.")
        for name in manifest["resources"]:
            files[name].decode()
        page = files["index.html"].decode()
        require(page.strip() and set(INCLUDE.findall(page)) == set(manifest["resources"]),
                "UI resources do not match the manifest.")
        for mode in manifest["modes"].values():
            binary = files[f"bin/{target}/{mode['variants'][target]}"]
            require(len(binary) >= 64 and binary[:6] == b"\x7fELF\x02\x01"
                    and binary[16:18] in (b"\x02\x00", b"\x03\x00")
                    and binary[18:20] == b"\x3e\x00", "Expected a Linux x86-64 executable.")
    except (KeyError, TypeError, ValueError, EOFError, zipfile.BadZipFile, NotImplementedError) as exc:
        raise PackageError("Invalid archive, manifest or UI encoding.") from exc
    return Package(raw, manifest, files, publisher_id, cert)


def compare(installed, candidate):
    """Return current or available. Never authorize a rollback or a republished version."""
    before, after = installed.manifest, candidate.manifest
    require(installed.publisher_id == candidate.publisher_id and before["id"] == after["id"],
            "This release belongs to another app or publisher.")
    if installed.identity == candidate.identity:
        return "current"
    if installed.cert and candidate.cert:
        candidate.cert.follows(installed.cert)
        if candidate.cert.generation > installed.cert.generation:
            require(installed.files == candidate.files, "Rotate keys on unchanged app files before upgrading.")
            return "available"
    old, new = (tuple(map(int, m["version"].split("."))) for m in (before, after))
    require(new != old, "Different packages have the same version.")
    require(new > old, "An older release cannot replace the installed version.")
    return "available"


class Store:
    def __init__(self, profile=None):
        root = Path(profile or os.environ.get("STRATA_PROFILE") or Path.home()/".local/share/strata")
        self.root = root
        self.apps = root / "apps"
        self.grants = Grants(self)
        self.trust = root / "trust" / "local.pub"

    def path(self, app_id):
        require(NAME.fullmatch(app_id), "Invalid app ID.")
        return self.apps / (app_id + ".strata")

    def instance(self, key):
        info = self.path(key).lstat()
        return info.st_dev, info.st_ino, info.st_ctime_ns

    def verify(self, raw):
        package = verify(raw, trusted(self), native_target())
        if package.cert:
            KeyPolicy(self, package).inspect(package)
        return package

    def inspect(self, path):
        require(path.is_file() and not path.is_symlink() and path.suffix == ".strata",
                "Choose a regular .strata file.")
        with path.open("rb") as source:
            return self.verify(source.read(LIMIT+1))

    def install(self, candidate, reserved, *, approval=None):
        # Commit exactly the bytes previewed in the dialog, never re-read the source path.
        package = self.verify(candidate.raw)
        key = package.manifest["id"]
        require(key not in reserved, "A bundled app already uses this ID.")
        self.apps.mkdir(parents=True, exist_ok=True, mode=0o700)
        require(not self.apps.is_symlink(), "Invalid applications directory.")
        if package.cert:
            import fcntl
            directory = os.open(self.apps, os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
                require(not self.path(key).exists(), "Already installed. Review this as an update.")
                policy = KeyPolicy(self, package)
                if policy.inspect(package):
                    require(approval == package.identity, "Explicit signing key approval required.")
                policy.record(package)
                self._install(key, package)
            finally:
                os.close(directory)
        else:
            self._install(key, package)

    def _install(self, key, package):
        with tempfile.NamedTemporaryFile(dir=self.apps) as stage:
            stage.write(package.raw)
            stage.flush()
            os.fsync(stage.fileno())
            try:
                os.link(stage.name, self.path(key))
            except FileExistsError as exc:
                raise PackageError("Already installed. Remove this app before reinstalling.") from exc

    @contextmanager
    def use(self, key, *, exclusive=False):
        # The Linux adapter holds a shared lock for the full native process lifetime.
        import fcntl

        path = self.path(key)
        require(not self.apps.is_symlink() and path.is_file() and not path.is_symlink(),
                "App is not installed.")
        with path.open("rb") as source:
            try:
                fcntl.flock(source, (fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH) | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise PackageError("App is busy. Wait for its job to finish.") from exc
            require(os.path.samestat(os.fstat(source.fileno()), path.stat()), "App file changed.")
            package = self.verify(source.read(LIMIT+1))
            require(package.manifest["id"] == key, "Installed app ID mismatch.")
            recovery = Recovery(self, package)
            policy = KeyPolicy(self, package) if package.cert else None
            if regular(recovery.pending) or (policy and regular(policy.pending)):
                if not exclusive:
                    try:
                        fcntl.flock(source, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError as exc:
                        raise PackageError("Recovery in progress. Refresh the library.") from exc
                    require(os.path.samestat(os.fstat(source.fileno()), path.stat()), "App changed during recovery.")
                if regular(recovery.pending):
                    recovery.reconcile()
            if policy:
                policy.reconcile(package)
            yield package

    def get(self, key):
        with self.use(key) as package:
            return package

    @contextmanager
    def manage(self, key, identity):
        with self.use(key, exclusive=True) as app:
            require(app.identity == identity, "App changed. Refresh the library.")
            yield Storage(self.root, app)

    def clear_cache(self, key, identity):
        with self.manage(key, identity) as storage:
            storage.clear("cache")

    def rotate(self, key, identity, instance, candidate, *, approval):
        with self.use(key, exclusive=True) as installed:
            require(installed.identity == identity and self.instance(key) == instance,
                    "Installation changed. Review signing keys again.")
            package = self.verify(candidate.raw)
            require(installed.cert and package.cert and compare(installed, package) == "available",
                    "Expected a dual-signed key transition.")
            KeyPolicy(self, installed).rotate(installed, package, approval)
        # Reopen the new inode under its own lock. A process interruption is also
        # reconciled by use() before any subsequent launch or storage operation.
        return self.get(key)

    def update(self, key, identity, instance, candidate, *, reset=False):
        """Commit only the reviewed release while the previous installation is idle."""
        with self.use(key, exclusive=True) as installed:
            require(installed.identity == identity and self.instance(key) == instance,
                    "Installation changed. Check again.")
            package = self.verify(candidate.raw)
            require(compare(installed, package) == "available", "Already up to date.")
            require(not installed.cert or (package.cert and installed.cert.keys == package.cert.keys),
                    "A signing key change requires a separate review.")
            recovery = Recovery(self, installed)
            value = recovery.storage.read("data")
            require(needs_reset(package, value) == reset,
                    "Saved data requires a new compatibility review before updating.")
            recovery.switch(package, None if reset else value, clear_cache=reset)

    def restore(self, key, identity, instance, checksum):
        """Only a local recovery point can reverse the normal version order."""
        with self.use(key, exclusive=True) as installed:
            require(installed.identity == identity and self.instance(key) == instance,
                    "Installation changed. Review recovery again.")
            recovery = Recovery(self, installed)
            point = recovery.point()
            require(point.checksum == checksum, "The recovery copy changed. Review again.")
            recovery.switch(point.app, point.data, clear_cache=True)

    def remove(self, key, identity, *, delete_data=False):
        with self.manage(key, identity) as storage:
            storage.clear("cache")
            if delete_data:
                storage.clear("data")
            Recovery(self, storage.package).discard()
            self.grants.clear(key)
            self.path(key).unlink()
