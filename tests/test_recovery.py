"""Self-contained, freshly signed releases with incompatible save formats."""
import os
import shutil
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from host.packages import Store, verify
from host.recovery import Recovery
from host.storage import Storage
from host.targets import LaunchError, native_target
from scripts.links import profile
from scripts.package import build
from scripts.release_demo import FIRST, FOLDER, PUBLIC
from tests.profiles import isolated_profile


def releases(root):
    """Use the reviewed starter bytes, a temporary key and two local save grammars."""
    key = Ed25519PrivateKey.generate()
    store = profile(root / "recovery-demo", key.public_key().public_bytes_raw())
    source = root / "app"
    source.mkdir()
    packages = []
    for name in (FIRST, "latest.strata"):
        release = verify((FOLDER / name).read_bytes(), PUBLIC, native_target())
        for path, raw in release.files.items():
            target = source / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        config = source / "app.toml"
        manifest = config.read_text().split("\n", 1)[1]
        if name != FIRST:
            manifest += "\n[save]\nnumber = { min = 0, max = 9999, step = 1 }\n"
            script = source / "saved.js"
            script.write_text(script.read_text()
                              .replace('put("data", value)', 'put("data", JSON.stringify({number: Number(value)}))')
                              .replace('const value = await Strata.get("data");',
                                       'const value = String(JSON.parse(await Strata.get("data"))?.number);'))
        config.write_text(manifest)
        packages.append(build(source, source / "bin", key))
    store.install(packages[0], {})
    return store, *packages


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.root, _ = isolated_profile(self)
        self.store, self.first, self.second = releases(self.root)
        self.key = self.first.manifest["id"]
        self.storage = Storage(self.store.root, self.first)
        self.storage.write("data", "23")
        self.storage.write("cache", "disposable")
        self.old = self.store.instance(self.key)

    def upgrade(self, reset=True):
        self.store.update(self.key, self.first.identity, self.old, self.second, reset=reset)

    def restore(self):
        current = self.store.get(self.key)
        point = Recovery(self.store, current).point()
        self.store.restore(self.key, current.identity, self.store.instance(self.key), point.checksum)

    def test_round_trip_after_restart_and_move(self):
        with self.assertRaisesRegex(LaunchError, "compatibility"):
            self.upgrade(reset=False)
        self.assertEqual(self.storage.read("data"), "23")
        self.store.grants.change(self.key, self.first.identity, self.old, allow=["cpu"])
        self.upgrade()
        self.assertIsNone(self.storage.read("data"))
        self.assertIsNone(self.storage.read("cache"))
        self.storage.write("data", '{"number":42}')
        self.store.grants.change(self.key, self.second.identity, self.store.instance(self.key), allow=["cpu"])
        with self.store.manage(self.key, self.second.identity) as storage:
            storage.move(self.root)
        self.store = Store(self.store.root)
        self.restore()
        self.assertEqual(self.store.get(self.key).identity, self.first.identity)
        self.assertEqual(self.storage.read("data"), "23")
        self.assertFalse(self.store.grants.for_app(self.first, self.store.instance(self.key)))
        self.restore()
        self.assertEqual(self.storage.read("data"), '{"number":42}')
        self.assertFalse(self.store.grants.for_app(self.second, self.store.instance(self.key)))
        with self.assertRaisesRegex(LaunchError, "older"):
            self.store.update(self.key, self.second.identity, self.store.instance(self.key), self.first)

    def test_compatible_save_and_missing_vs_empty(self):
        for initial in ('{"number":23}', None, ""):
            with self.subTest(initial=initial):
                if initial is None:
                    self.storage.clear("data")
                else:
                    self.storage.write("data", initial)
                self.old = self.store.instance(self.key)
                self.upgrade(reset=initial == "")
                self.assertEqual(self.storage.read("data"), initial or None)
                self.storage.write("data", '{"number":5}')
                self.restore()
                self.assertEqual(self.storage.read("data"), initial)

    def test_busy_stale_and_corrupt(self):
        self.upgrade()
        backup = Recovery(self.store, self.second)
        with self.store.use(self.key), self.assertRaisesRegex(LaunchError, "busy"):
            self.restore()
        with self.assertRaisesRegex(LaunchError, "changed"):
            self.store.restore(self.key, self.second.identity, self.old, backup.point().checksum)
        with self.assertRaisesRegex(LaunchError, "changed"):
            self.store.restore(self.key, self.second.identity, self.store.instance(self.key), "stale")
        backup.previous.write_bytes(backup.previous.read_bytes()[:-2])
        with self.assertRaisesRegex(LaunchError, "integrity"):
            self.restore()
        self.assertEqual(self.store.get(self.key).identity, self.second.identity)
        self.store.remove(self.key, self.second.identity)
        self.assertFalse(backup.previous.exists())

    def test_other_profile_rejected(self):
        self.upgrade()
        other = profile(self.root / "other", self.store.trust.read_bytes())
        other.install(self.second, {})
        copy = Recovery(other, self.second)
        copy.folder.mkdir(parents=True)
        shutil.copyfile(Recovery(self.store, self.second).previous, copy.previous)
        with self.assertRaisesRegex(LaunchError, "profile"):
            copy.point()

    def test_offline_disk(self):
        self.storage.move(self.root)
        folder = self.storage.location.folder()
        moved = folder.with_name("disconnected")
        folder.rename(moved)
        with self.assertRaisesRegex(LaunchError, "unavailable"):
            self.upgrade()
        folder_backup = Recovery(self.store, self.first)
        self.assertFalse(folder_backup.pending.exists())
        self.assertEqual(self.store.get(self.key).identity, self.first.identity)
        moved.rename(folder)
        self.assertEqual(self.storage.read("data"), "23")

    def test_write_failure_or_interruption(self):
        replace = os.replace
        for error in (OSError("full"), KeyboardInterrupt()):
            def fail_before_replace(source, destination):
                if destination == self.store.path(self.key):
                    raise error
                return replace(source, destination)

            with patch("os.replace", side_effect=fail_before_replace), self.assertRaises(type(error)):
                self.upgrade()
            reopened = Store(self.store.root)
            app = reopened.get(self.key)
            self.assertEqual(app.identity, self.first.identity)
            self.assertEqual(Storage(reopened.root, app).read("data"), "23")
            self.assertFalse(Recovery(reopened, app).pending.exists())

    def test_failed_restore_keeps_both_versions(self):
        self.upgrade()
        self.storage.write("data", '{"number":42}')
        replace = os.replace

        def fail(source, destination):
            if destination == self.store.path(self.key):
                raise OSError("package switch failed")
            return replace(source, destination)

        with patch("os.replace", side_effect=fail), self.assertRaises(OSError):
            self.restore()
        self.assertEqual(self.store.get(self.key).identity, self.second.identity)
        self.assertEqual(self.storage.read("data"), '{"number":42}')
        self.restore()
        self.assertEqual(self.storage.read("data"), "23")

    def test_interrupted_after_package_switch(self):
        recovery = Recovery(self.store, self.first)
        replace = os.replace

        def interrupt(source, destination):
            if destination == recovery.previous:
                raise KeyboardInterrupt
            return replace(source, destination)

        with patch("os.replace", side_effect=interrupt), self.assertRaises(KeyboardInterrupt):
            self.upgrade()
        self.assertTrue(recovery.pending.exists())
        self.store = Store(self.store.root)
        current = self.store.get(self.key)
        self.assertEqual(current.identity, self.second.identity)
        self.assertFalse(recovery.pending.exists())
        self.assertIsNone(self.storage.read("data"))
        self.restore()
        self.assertEqual(self.storage.read("data"), "23")
