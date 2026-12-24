import os
import subprocess
import unittest
from dataclasses import replace
from unittest.mock import patch

from host.launcher import ROOT, LaunchError
from host.packages import Store
from host.storage import Storage, Usage, handle, quota
from lab_fixture import lab_profile


class StorageTests(unittest.TestCase):
    def setUp(self):
        lab_profile(self)
        self.storage = Storage(self.store.root, self.app)

    def test_size_and_failed_replacement(self):
        self.assertEqual(self.storage.usage(), Usage(len(self.app.raw), 0, 0))
        for slot, limit in (("data", 65536), ("cache", 262144)):
            self.assertEqual(quota(slot), limit)
            exact = "\u00e9" * (limit // 2)
            self.assertEqual(self.storage.write(slot, exact), limit)
            with self.assertRaisesRegex(LaunchError, "quota"):
                self.storage.write(slot, exact + "!")
            self.assertEqual(self.storage.read(slot), exact)
            with patch.object(os, "replace", side_effect=OSError("Disk full")):
                with self.assertRaises(OSError):
                    self.storage.write(slot, "bad")
            self.assertEqual(self.storage.read(slot), exact)
            self.storage.write(slot, "abc")
        self.assertEqual(self.storage.usage().total, len(self.app.raw) + 6)

    def test_actual_storage_frames(self):
        runtime = ROOT / "build/linux-x86_64/strata-runtime"
        for frame, code in [(b"\x04", 64), (bytes([4, 0, 1, 0, 0]), 64),
                            (bytes([4, 1, 0, 0, 1, 0]), 64), (bytes([4, 2, 1, 0, 4]), 75)]:
            run = subprocess.run([runtime], input=frame, capture_output=True)
            self.assertEqual((run.returncode, run.stdout), (code, b""))

    def test_profile_app_and_publisher_boundaries(self):
        self.storage.write("data", "original")
        other_app = replace(self.app, manifest=dict(self.app.manifest, id="other"))
        other_key = replace(self.app, publisher_id=self.app.publisher + "f" * 48)
        other_profile = Store(self.root / "second")
        other_profile.root.mkdir()
        for separate in (Storage(self.store.root, other_key), Storage(self.store.root, other_app),
                         Storage(other_profile.root, self.app)):
            self.assertIsNone(separate.read("data"))
            separate.write("data", "different")
        self.assertEqual(self.storage.read("data"), "original")

    def test_scope_and_names_are_host_controlled(self):
        msg = dict(type="storage", id=1, slot="data", op="put", value="original")
        for identity, message in [("stale", msg), (self.app.identity, dict(msg, path="/tmp")),
                                  (self.app.identity, dict(msg, slot="../cache")),
                                  (self.app.identity, dict(msg, op="remove"))]:
            with self.assertRaises(LaunchError):
                handle(self.store, "pressure-lab", identity, message)
        self.assertIsNone(self.storage.read("data"))
        self.assertEqual(handle(self.store, "pressure-lab", self.app.identity, msg), 8)
        link = self.store.root / "storage" / self.app.publisher_id / "pressure-lab" / "cache"
        link.symlink_to(link.with_name("data"))
        for operation in [self.storage.read, self.storage.clear]:
            with self.assertRaises(LaunchError):
                operation("cache")
        self.assertEqual(self.storage.read("data"), "original")

    def test_cache_removal_and_reinstall(self):
        for slot in ("data", "cache"):
            self.storage.write(slot, slot)
        self.store.clear_cache("pressure-lab", self.app.identity)
        self.assertEqual(self.storage.usage(), Usage(len(self.app.raw), 4, 0))
        self.storage.write("cache", "new")
        self.store.remove("pressure-lab", self.app.identity)
        self.store.install(self.app, {})
        self.assertEqual(self.storage.read("data"), "data")
        self.assertIsNone(self.storage.read("cache"))
        self.store.remove("pressure-lab", self.app.identity, delete_data=True)
        self.assertIsNone(self.storage.read("data"))
