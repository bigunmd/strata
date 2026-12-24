"""Approval belongs to one exact local file, never to the publisher's whole catalog."""
import unittest
from unittest.mock import patch

from host.key_policy import trusted
from host.packages import Store
from host.targets import LaunchError
from scripts.package import build
from tests.profiles import isolated_profile
from tests.test_signing import ROOT, Pair, dual_releases, signer


class LocalSources(unittest.TestCase):
    def setUp(self):
        self.root, self.store = isolated_profile(self)
        self.primary, self.one, self.two = dual_releases(self.root)
        self.public = trusted(self.primary)
        self.key = self.one.manifest["id"]
        self.app = self.store.local_candidate(self.one.raw, self.public)

    def test_exact_package_only(self):
        store = self.store
        for approval in (None, self.two.identity):
            with self.assertRaisesRegex(LaunchError, "approval"):
                store.install(self.app, {}, approval=approval)
        self.assertFalse(store.approval_path(self.key).exists())
        store.install(self.app, {}, approval=self.app.identity)
        self.assertEqual(Store(store.root).get(self.key).identity, self.app.identity)
        self.assertFalse(store.trust.exists())
        with self.assertRaises(LaunchError):
            store.verify(self.app.raw)
        with self.assertRaises(LaunchError):
            Store(self.root / "other").verify(self.app.raw)
        with self.assertRaisesRegex(LaunchError, "only this file"):
            store.update(self.key, self.app.identity, store.instance(self.key), self.two)
        with self.assertRaisesRegex(LaunchError, "only this file"):
            store.rotate(self.key, self.app.identity, store.instance(self.key), self.two,
                         approval=self.two.identity)
        store.path(self.key).write_bytes(self.two.raw)
        with self.assertRaisesRegex(LaunchError, "differ"):
            store.get(self.key)

    def test_retirement_survives_removal(self):
        store = self.store
        new = store.local_candidate(self.two.raw, signer(self.root / "two").trust)
        store.install(new, {}, approval=new.identity)
        store.remove(self.key, new.identity)
        self.assertFalse(store.approval_path(self.key).exists())
        with self.assertRaisesRegex(LaunchError, "Retired"):
            store.local_candidate(self.one.raw, self.public)
        with self.assertRaisesRegex(LaunchError, "configured publisher"):
            self.primary.local_candidate(self.one.raw, self.public)
        with self.assertRaisesRegex(LaunchError, "approval"):
            store.install(new, {})

    def test_wrong_key_damage_and_failed_install(self):
        for raw, public in [(self.one.raw[:-1], self.public), (b"unsigned", self.public),
                            (self.one.raw, Pair.new().public()), (self.one.raw, self.public[:-1])]:
            with self.assertRaises(LaunchError):
                self.store.local_candidate(raw, public)
        with patch.object(self.store, "_install", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.store.install(self.app, {}, approval=self.app.identity)
        self.assertFalse(self.store.path(self.key).exists())
        self.assertFalse(self.store.approval_path(self.key).exists())

    def test_legacy_with_different_primary_and_conflict(self):
        key = Pair.new().ed
        legacy = build(ROOT / "sdk/starter", ROOT / "build/sdk-sample", key)
        public = key.public_key().public_bytes_raw()
        old = self.primary.local_candidate(legacy.raw, public)
        self.primary.install(self.one, {})
        with self.assertRaisesRegex(LaunchError, "Already installed"):
            self.primary.install(old, {}, approval=old.identity)
        self.assertEqual(self.primary.get(self.key).identity, self.one.identity)
        self.primary.remove(self.key, self.one.identity)
        self.primary.install(old, {}, approval=old.identity)
        self.assertEqual(self.primary.get(self.key).local_trust, public)
        self.assertEqual(trusted(self.primary), self.public)
        self.assertEqual(self.primary.verify(self.one.raw), self.one)
        with self.assertRaises(LaunchError):
            self.primary.verify(legacy.raw)
