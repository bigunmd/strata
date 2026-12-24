import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from host.locations import MARKER, atomic_write
from host.packages import Store
from host.storage import LaunchError, Storage, handle
from lab_fixture import lab_profile


class Locations(unittest.TestCase):
    def setUp(self):
        lab_profile(self)
        self.key = self.app.manifest["id"]
        self.storage = Storage(self.store.root, self.app)
        self.storage.write("data", '{"version":1}')
        self.storage.write("cache", "preview")
        self.local = self.storage.location.default
        self.parent = self.root / "Other drive"
        self.parent.mkdir()
        self.target = self.storage.location.destination(self.parent)

    def move(self, parent):
        with self.store.manage(self.key, self.app.identity) as storage:
            return storage.move(parent)

    def test_move_save_reinstall_clear_and_return(self):
        trust = self.store.trust.read_bytes()
        original = self.storage.usage()
        self.move(self.parent)
        self.assertFalse(self.local.exists())
        store = Store(self.store.root)
        app = store.get(self.key)
        restored = Storage(store.root, app)
        self.assertEqual(restored.location.folder(), self.target)
        self.assertEqual(restored.usage(), original)
        self.assertEqual(restored.read("cache"), "preview")
        handle(store, self.key, app.identity, dict(type="storage", id=1, op="put", slot="data", value="next"))
        self.assertEqual((self.target / "data").read_text(), "next")
        store.clear_cache(self.key, app.identity)
        store.remove(self.key, app.identity)
        store.install(self.app, {})
        self.assertEqual(self.storage.read("data"), "next")
        self.assertIsNone(self.storage.read("cache"))
        self.move(None)
        self.assertFalse(self.target.exists())
        self.assertEqual((self.local / "data").read_text(), "next")
        self.move(self.parent)
        store.remove(self.key, app.identity, delete_data=True)
        self.assertIsNone(self.storage.read("data"))
        self.assertEqual(store.trust.read_bytes(), trust)

    def test_other_files_survive_and_destinations_are_exclusive(self):
        other = self.local / "notes"
        other.write_text("leave")
        self.target.mkdir()
        with self.assertRaises(LaunchError):
            self.move(self.parent)
        self.target.rmdir()
        self.move(self.parent)
        (self.local / "data").write_text("different")
        with self.assertRaises(LaunchError):
            self.move(None)
        self.assertEqual(other.read_text(), "leave")
        self.assertEqual((self.local / "data").read_text(), "different")
        self.assertEqual(self.storage.read("cache"), "preview")

    def test_write_and_switch_failures_leave_source_active(self):
        def interrupted(path, raw, **options):
            if path.name == "cache":
                raise InterruptedError("copy interrupted")
            atomic_write(path, raw, **options)

        for failure in (patch("host.locations.atomic_write", side_effect=interrupted),
                        patch("host.locations.os.replace", side_effect=OSError("no space"))):
            with failure, self.assertRaises(OSError):
                self.move(self.parent)
            self.assertEqual(self.storage.location.folder(), self.local)
            self.assertEqual(self.storage.read("data"), '{"version":1}')
            self.assertEqual(self.storage.read("cache"), "preview")
            self.assertFalse(self.target.exists())

    def test_interruption_after_commit_keeps_both_copies(self):
        replace_route = os.replace

        def committed(*args):
            replace_route(*args)
            raise InterruptedError()

        with patch("host.locations.os.replace", side_effect=committed), self.assertRaises(InterruptedError):
            self.move(self.parent)
        self.assertEqual(self.storage.location.folder(), self.target)
        self.assertEqual(self.storage.read("data"), (self.local / "data").read_text())

    def test_disconnected_or_wrong_drive_fails_closed(self):
        self.move(self.parent)
        unplugged = self.root / "unplugged"
        self.parent.rename(unplugged)
        for attempt in [lambda: self.storage.read("data"), lambda: self.storage.write("data", "new"),
                        self.storage.usage, lambda: self.move(None),
                        lambda: self.store.remove(self.key, self.app.identity)]:
            with self.assertRaises(LaunchError):
                attempt()
        self.assertFalse(self.parent.exists())
        self.assertFalse(self.local.exists())
        self.target.mkdir(parents=True)
        (self.target / MARKER).write_text("another portable drive")
        with self.assertRaises(LaunchError):
            self.storage.write("data", "new")
        self.parent.rename(self.root / "another")
        unplugged.rename(self.parent)
        self.assertEqual(self.storage.read("data"), '{"version":1}')

    def test_export_record_only(self):
        self.move(self.parent)
        before = self.storage.usage()
        export = self.parent / "copy.json"
        self.storage.export(export)
        self.assertEqual(export.read_bytes(), b'{"version":1}')
        self.assertEqual(self.storage.usage(), before)
        with self.assertRaises(LaunchError):
            self.storage.export(export)
        with self.assertRaises(LaunchError):
            self.storage.export(self.target / "copy")
        self.storage.clear("data")
        with self.assertRaises(LaunchError):
            self.storage.export(self.root / "missing")
        self.assertEqual(export.read_bytes(), b'{"version":1}')

    def test_scope_and_exclusive_access(self):
        with self.store.use(self.key), self.assertRaises(LaunchError):
            self.move(self.parent)
        with self.assertRaises(LaunchError):
            with self.store.manage(self.key, "stale"):
                self.fail()
        with self.assertRaises(LaunchError):
            self.move(self.store.root)
        link = self.root / "alias"
        link.symlink_to(self.parent)
        with self.assertRaises(LaunchError):
            self.move(link)
        self.move(self.parent)
        for root, package in [(self.store.root, replace(self.app, manifest=dict(self.app.manifest, id="other"))),
                              (self.store.root, replace(self.app, publisher_id="a" * 64)),
                              (self.root / "profile2", self.app)]:
            root.mkdir(exist_ok=True)
            another = Storage(root, package)
            another.move(self.parent)
            self.assertNotEqual(another.location.folder(), self.target)
            self.assertIsNone(another.read("data"))
        for op in ("move", "export", "open"):
            with self.assertRaises(LaunchError):
                handle(self.store, self.key, self.app.identity, dict(type="storage", id=1, op=op, slot="data"))
        self.assertEqual(self.storage.read("data"), '{"version":1}')

    def test_real_cross_device_move(self):
        if not os.access("/dev/shm", os.W_OK) or os.stat("/dev/shm").st_dev == self.root.stat().st_dev:
            self.skipTest("No second filesystem")
        with tempfile.TemporaryDirectory(dir="/dev/shm") as other:
            self.move(Path(other))
            self.assertEqual(self.storage.read("data"), '{"version":1}')
            self.storage.write("data", "changed")
            self.move(None)
            self.assertEqual(self.storage.read("data"), "changed")
