"""Optional per-installation permissions, outside exported and movable app data."""
import fcntl
import json
import os

from .locations import atomic_write, check_directory, regular
from .targets import LaunchError


# Earlier permissions did not distinguish this policy or the reviewed CUDA exception.
POLICY = "linux-sandbox-v1"


class Grants:
    def __init__(self, store):
        self.store = store
        self.folder = store.root / "permissions"

    def path(self, key):
        check_directory(self.folder, required=False)
        return self.folder / (self.store.path(key).stem + ".json")

    def clear(self, key):
        self.path(key).unlink(missing_ok=True)

    def _read(self, path, binding):
        info = regular(path)
        if not info or info.st_size > 2048:
            return set()
        try:
            record = json.loads(path.read_bytes())
            if not isinstance(record, dict) or record.get("installation") != binding:
                return set()
            caps = record.get("allow")
            if isinstance(caps, list) and all(c in ("cpu", "gpu") for c in caps):
                return set(caps)
        except (ValueError, RecursionError):
            pass
        return set()

    def for_app(self, app, instance):
        key = app.manifest["id"]
        binding = [POLICY, key, app.publisher_id, app.identity, *instance]
        return self._read(self.path(key), binding)

    def change(self, key, identity, instance, *, allow=(), revoke=()):
        # Serialize independent CPU/GPU updates without blocking a running solver's shared lock.
        with self.store.use(key) as app:
            if app.identity != identity or self.store.instance(key) != instance:
                raise LaunchError("Installation changed. Reopen the app.")
            declared = {entry["requires"] for entry in app.manifest["modes"].values()}
            if not set(allow) <= declared:
                raise LaunchError("This capability is not declared.")
            self.folder.mkdir(mode=0o700, exist_ok=True)
            path = self.path(key)
            fd = os.open(self.folder, os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                binding = [POLICY, key, app.publisher_id, identity, *instance]
                caps = (self._read(path, binding) | set(allow)) - set(revoke)
                if caps:
                    record = {"installation": binding, "allow": sorted(caps)}
                    atomic_write(path, json.dumps(record).encode(), replace=True)
                else:
                    path.unlink(missing_ok=True)
                return caps
            finally:
                os.close(fd)
