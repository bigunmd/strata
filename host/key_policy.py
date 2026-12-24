"""Per-profile, per-app release key floor. Only the native host records approval."""
from hashlib import sha256

from .locations import atomic_write, check_directory, regular
from .recovery import Recovery, sync_directory
from .signatures import MAX_CERT, MAX_TRUST, certificate, check, split_trust


def bounded(path, limit):
    info = regular(path)
    check(info and 0 < info.st_size <= limit, "Missing or invalid publisher trust record.")
    with path.open("rb") as stream:
        return stream.read(limit + 1)


def trusted(store):
    check_directory(store.trust.parent, required=False)
    check(store.trust.is_file(), "No local publisher is trusted in this profile.")
    return bounded(store.trust, MAX_TRUST)


class KeyPolicy:
    def __init__(self, store, package):
        self.store = store
        self.key = package.manifest["id"]
        self.folder = store.trust.parent / "pins" / package.publisher_id
        self.pin = self.folder / (self.key + ".cert")
        self.pending = self.folder / (self.key + ".next")
        self.local = package.local_trust is not None
        self.authority, self.initial = split_trust(package.local_trust if self.local else trusted(store))
        check(sha256(self.authority).hexdigest() == package.publisher_id, "Publisher changed.")
        for path in (self.folder.parent, self.folder):
            check_directory(path, required=False)

    def floor(self):
        if regular(self.pin):
            current = certificate(self.authority, bounded(self.pin, MAX_CERT))
            # A local companion may already carry the *new* generation.
            # unpack checked it separately. The package must also follow our pin.
            if not self.local:
                current.follows(self.initial)
            return current
        return self.initial

    def inspect(self, package):
        floor = self.floor()
        package.cert.follows(floor)
        return package.cert.generation > floor.generation

    def record(self, package):
        package.cert.follows(self.floor())
        for path in (self.folder.parent, self.folder):
            path.mkdir(mode=0o700, exist_ok=True)
            check_directory(path)
        atomic_write(self.pin, package.cert.raw, replace=True)
        sync_directory(self.folder)

    def reconcile(self, installed):
        """Under the app lock, finalize only the exact replacement approved in GTK."""
        advanced = self.inspect(installed)
        if regular(self.pending):
            marker = bounded(self.pending, 64)
            check(len(marker) == 64, "Invalid publisher transition record.")
            digest = bytes.fromhex(installed.identity)
            if digest == marker[32:]:
                self.record(installed)
                Recovery(self.store, installed).discard()
                self.store.grants.clear(self.key)
            else:
                check(not advanced and digest == marker[:32], "Incomplete publisher transition.")
            self.pending.unlink()
            sync_directory(self.folder)
        else:
            check(not advanced, "This signing key has not been approved for the installed app.")

    def rotate(self, installed, candidate, approval):
        check(approval == candidate.identity, "Explicit signing key approval required.")
        check(self.inspect(candidate), "Expected a new release key generation.")
        candidate.cert.follows(installed.cert)
        check(installed.files == candidate.files, "Rotate keys on unchanged app files before upgrading.")
        recovery = Recovery(self.store, installed)
        regular(recovery.previous)
        check(not regular(self.pending), "A publisher transition is already pending.")
        # The installed file itself is the commit point. Before rename only the
        # outgoing package is valid. Afterwards the next locked open retires it.
        self.record(installed)
        marker = bytes.fromhex(installed.identity + candidate.identity)
        atomic_write(self.pending, marker, replace=True)
        sync_directory(self.folder)
        atomic_write(self.store.path(self.key), candidate.raw, replace=True)
        sync_directory(self.store.apps)
