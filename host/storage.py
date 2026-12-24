"""Two private UTF-8 records per verified publisher and application in a profile."""
import subprocess
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from .locations import Location, atomic_write, regular
from .targets import ADAPTERS, LaunchError, native_target

SLOTS = {"data": 1, "cache": 2}


def check_size(slot, size):
    if not isinstance(slot, str) or slot not in SLOTS:
        raise LaunchError("Unknown storage area.")
    if not 0 <= size < 1 << 24:
        raise LaunchError("Record exceeds the storage protocol limit.")
    target = native_target()
    if target not in ADAPTERS:
        raise LaunchError("Storage runtime unavailable.")
    binary = Path(__file__).resolve().parents[1] / "build" / target / ADAPTERS[target]
    frame = bytes([4, SLOTS[slot]]) + size.to_bytes(3, "little")
    try:
        result = subprocess.run([binary], input=frame, capture_output=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise LaunchError("Storage runtime unavailable.") from exc
    if result.returncode == 75:
        raise LaunchError(f"Storage quota exceeded for {slot}.")
    limit = int.from_bytes(result.stdout, "little")
    if result.returncode or len(result.stdout) != 3 or not limit or size > limit:
        raise LaunchError("Invalid storage decision.")
    return limit


@cache
def quota(slot):
    return check_size(slot, 0)


@dataclass(frozen=True)
class Usage:
    package: int
    data: int
    cache: int

    @property
    def total(self):
        return self.package + self.data + self.cache


class Storage:
    def __init__(self, profile, package):
        self.location = Location(profile, package)
        self.package = package

    def _file(self, slot, create=False):
        if not isinstance(slot, str) or slot not in SLOTS:
            raise LaunchError("Unknown storage area.")
        path = self.location.folder(create) / slot
        info = regular(path)
        return path, info.st_size if info else 0

    def move(self, parent):
        records = {}
        for slot in SLOTS:
            value = self.read(slot)
            if value is not None:
                records[slot] = value.encode("utf-8")
        return self.location.move(parent, records)

    def export(self, target):
        value = self.read("data")
        if value is None:
            raise LaunchError("No saved data yet.")
        self.location.outside(target.parent)
        atomic_write(target, value.encode("utf-8"), replace=False)

    def usage(self):
        return Usage(len(self.package.raw), self._file("data")[1], self._file("cache")[1])

    def read(self, slot):
        path, _ = self._file(slot)
        try:
            with path.open("rb") as source:
                limit = quota(slot)
                raw = source.read(limit + 1)
        except FileNotFoundError:
            return None
        if len(raw) > limit:
            raise LaunchError("Stored record exceeds its quota.")
        try:
            return raw.decode("utf-8")
        except UnicodeError as exc:
            raise LaunchError("Invalid UTF-8 record. No data was changed.") from exc

    def write(self, slot, value):
        if not isinstance(value, str):
            raise LaunchError("Expected a text record.")
        raw = value.encode("utf-8")
        check_size(slot, len(raw))
        path, _ = self._file(slot, create=True)
        atomic_write(path, raw, replace=True)
        return len(raw)

    def clear(self, slot):
        path, _ = self._file(slot)
        path.unlink(missing_ok=True)


def handle(store, key, identity, message, instance=None):
    """The native tab supplies identity and scope. The page can only name a slot."""
    op, slot = message.get("op"), message.get("slot")
    fields = {"type", "id", "op", "slot"}
    if op == "put":
        fields.add("value")
    if op not in ("get", "put") or set(message) != fields:
        raise LaunchError("Invalid storage request.")
    with store.use(key) as app:
        if app.identity != identity or (instance and store.instance(key) != instance):
            raise LaunchError("App changed. Reopen it before accessing storage.")
        storage = Storage(store.root, app)
        if op == "get":
            return storage.read(slot)
        return storage.write(slot, message["value"])
