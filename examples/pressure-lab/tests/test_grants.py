from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from host.launcher import LaunchError, launch
from host.packages import Store
from host.storage import handle
from lab_fixture import lab_profile


class InstallationGrants(TestCase):
    def setUp(self):
        lab_profile(self)
        self.name = self.app.manifest["id"]
        self.instance = self.store.instance(self.name)
        self.grants = self.store.grants
        self.change(allow={"cpu"})

    def change(self, **updates):
        return self.grants.change(self.name, self.app.identity, self.instance, **updates)

    def test_independent_and_atomic(self):
        self.assertEqual(self.change(allow={"gpu"}), {"cpu", "gpu"})
        self.assertEqual(self.change(revoke={"cpu"}), {"gpu"})
        with patch("host.locations.os.replace", side_effect=OSError("full")), self.assertRaises(OSError):
            self.change(allow={"cpu"})
        self.assertEqual(Store().grants.for_app(self.app, self.instance), {"gpu"})
        with self.assertRaises(LaunchError):
            self.change(allow={"disk"})
        self.grants.path(self.name).write_bytes(b"{")
        self.assertFalse(self.grants.for_app(self.app, self.instance))

    def test_older_policy_requires_fresh_approval(self):
        with patch("host.grants.POLICY", "previous-policy"):
            self.change(allow={"gpu"})
        self.assertFalse(self.grants.for_app(self.app, self.instance))

    def test_scope_and_reinstall(self):
        for other in (replace(self.app, raw=self.app.raw + b"x"),
                      replace(self.app, publisher_id="different"),
                      replace(self.app, manifest=dict(self.app.manifest, id="another"))):
            self.assertFalse(self.grants.for_app(other, self.instance))
        self.assertFalse(Store(self.root / "another").grants.for_app(self.app, self.instance))
        self.store.remove(self.name, self.app.identity)
        self.assertFalse(self.grants.path(self.name).exists())
        self.store.install(self.app, {})
        self.assertFalse(self.grants.for_app(self.app, self.store.instance(self.name)))
        with self.assertRaises(LaunchError):
            self.change(allow={"cpu"})
        with self.assertRaises(LaunchError):
            launch(self.name, b"256 1024 380 120", True, mode="single", instance=self.instance)
        with self.assertRaises(LaunchError):
            handle(self.store, self.name, self.app.identity,
                   dict(type="storage", op="get", id=1, slot="data"), self.instance)

    def test_replacement_in_place(self):
        path = self.store.path(self.name)
        replacement = path.with_suffix(".new")
        replacement.write_bytes(self.app.raw)
        replacement.replace(path)
        self.assertFalse(self.grants.for_app(self.store.get(self.name), self.store.instance(self.name)))
