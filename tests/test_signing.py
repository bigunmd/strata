"""Publisher lifecycle tests use disposable keys and the real cryptography backend."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch
import json

from host.key_policy import KeyPolicy, trusted
from host.packages import MAGIC, Store, verify
from host.recovery import Recovery
from host.signatures import SIGNATURE, V2
from host.storage import Storage
from host.targets import LaunchError, native_target
from scripts.links import profile
from scripts.package import build
from scripts.signing import Pair, Signer, issue
from tests.profiles import isolated_profile

ROOT = Path(__file__).resolve().parents[1]


def signer(home):
    return Signer(Pair.load(home / "private.key"), trusted(Store(home / "publisher")))


def dual_releases(root):
    offline = root / "offline/authority.key"
    issue(root / "one", offline)
    first = signer(root / "one")
    issue(root / "two", offline, first.trust)
    second = signer(root / "two")
    store = profile(root / "browser", first.trust)
    old, new = (build(ROOT / "sdk/starter", ROOT / "build/sdk-sample", pair)
                for pair in (first, second))
    return store, old, new


class SigningTests(unittest.TestCase):
    def setUp(self):
        self.root, _ = isolated_profile(self)
        self.store, self.old, self.new = dual_releases(self.root)
        self.key = self.old.manifest["id"]
        self.store.install(self.old, {})
        self.instance = self.store.instance(self.key)
        self.policy = KeyPolicy(self.store, self.old)
        self.storage = Storage(self.store.root, self.old)
        self.storage.write("data", "23")
        self.store.grants.change(self.key, self.old.identity, self.instance, allow=["cpu"])

    def approve(self, candidate=None):
        release = candidate or self.new
        return self.store.rotate(self.key, self.old.identity, self.instance, release,
                                 approval=release.identity)

    def test_require_both_signatures_for_authority_and_release(self):
        raw = self.old.raw
        end = len(V2) + len(self.old.cert.raw)
        for start in (end - SIGNATURE, end):
            for offset in (start, start + 64):
                for invalid in (raw[:offset] + raw[offset+1:],
                                raw[:offset] + bytes([raw[offset] ^ 1]) + raw[offset+1:]):
                    with self.subTest(offset=offset), self.assertRaises(LaunchError):
                        self.store.verify(invalid)
        with self.assertRaises(LaunchError):
            self.store.verify(raw[:-1])
        self.assertEqual(self.store.get(self.key).identity, self.old.identity)

    def test_old_client_and_policy_separation(self):
        legacy = build(ROOT / "sdk/starter", ROOT / "build/sdk-sample", Pair.new().ed)
        self.assertTrue(legacy.raw.startswith(MAGIC))
        self.assertFalse(self.new.raw.startswith(MAGIC))
        with self.assertRaisesRegex(LaunchError, "requires package v2"):
            self.store.verify(legacy.raw)
        with self.assertRaisesRegex(LaunchError, "separate publisher"):
            verify(self.new.raw, Pair.new().ed.public_key().public_bytes_raw(), native_target())
        issue(self.root / "other", self.root / "independent.key")
        with self.assertRaises(LaunchError):
            verify(self.old.raw, signer(self.root / "other").trust, native_target())
        with self.assertRaisesRegex(LaunchError, "Wrong publisher"):
            issue(self.root / "reject", self.root / "independent.key", trusted(self.store))

    def test_rotation_cannot_change_content_or_bypass_approval(self):
        with self.assertRaisesRegex(LaunchError, "approval"):
            self.store.rotate(self.key, self.old.identity, self.instance, self.new, approval=None)
        with self.assertRaisesRegex(LaunchError, "separate review"):
            self.store.update(self.key, self.old.identity, self.instance, self.new)
        with self.store.use(self.key), self.assertRaisesRegex(LaunchError, "busy"):
            self.approve()
        source = self.root / "changed"
        shutil.copytree(ROOT / "sdk/starter", source)
        (source / "app.css").write_text("body {}")
        changed = build(source, ROOT / "build/sdk-sample", signer(self.root / "two"))
        with self.assertRaisesRegex(LaunchError, "unchanged"):
            self.approve(changed)
        self.assertEqual(self.store.grants.for_app(self.old, self.instance), {"cpu"})
        self.assertEqual(self.store.get(self.key).identity, self.old.identity)

    def test_data_recovery_reinstall_and_fork(self):
        backup = Recovery(self.store, self.old)
        backup.folder.mkdir(parents=True, exist_ok=True)
        backup.previous.write_bytes(backup.encode(self.new.identity, "earlier"))
        historical = backup.previous.read_bytes()
        self.storage.move(self.root)
        installed = self.approve()
        self.assertEqual(installed.publisher_id, self.old.publisher_id)
        self.assertEqual(installed.cert.generation, 2)
        self.assertFalse(backup.previous.exists())
        self.store = Store(self.store.root)
        self.assertEqual(Storage(self.store.root, self.store.get(self.key)).read("data"), "23")
        self.assertFalse(self.store.grants.for_app(installed, self.store.instance(self.key)))
        backup.previous.write_bytes(historical)
        with self.assertRaisesRegex(LaunchError, "Retired"):
            self.store.restore(self.key, installed.identity, self.store.instance(self.key), historical[:32].hex())
        self.store.remove(self.key, installed.identity)
        with self.assertRaisesRegex(LaunchError, "Retired"):
            self.store.install(self.old, {})
        issue(self.root / "fork", self.root / "offline/authority.key", trusted(self.store))
        fork = build(ROOT / "sdk/starter", ROOT / "build/sdk-sample", signer(self.root / "fork"))
        with self.assertRaisesRegex(LaunchError, "conflicting"):
            self.store.install(fork, {}, approval=fork.identity)
        self.store.install(self.new, {})
        self.assertEqual(self.store.get(self.key).identity, self.new.identity)

    def test_failed_or_interrupted_switch(self):
        from host.key_policy import atomic_write

        def fail(path, data, **kw):
            if path == self.store.path(self.key):
                raise OSError("disk full")
            atomic_write(path, data, **kw)

        with patch("host.key_policy.atomic_write", side_effect=fail), self.assertRaises(OSError):
            self.approve()
        self.assertEqual(self.store.get(self.key).identity, self.old.identity)
        self.assertFalse(self.policy.pending.exists())
        self.assertEqual(self.store.grants.for_app(self.old, self.instance), {"cpu"})
        with patch.object(self.store, "get", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.approve()
        self.assertTrue(self.policy.pending.exists())
        self.assertEqual(Store(self.store.root).get(self.key).identity, self.new.identity)
        self.assertFalse(self.policy.pending.exists())
        with self.assertRaisesRegex(LaunchError, "Retired"):
            self.store.verify(self.old.raw)

    def test_followup_release_and_restore(self):
        self.approve()
        source = self.root / "next"
        shutil.copytree(ROOT / "sdk/starter", source)
        cfg = source / "app.toml"
        cfg.write_text(cfg.read_text().replace("0.1.0", "0.1.1"))
        later = build(source, ROOT / "build/sdk-sample", signer(self.root / "two"))
        self.store.update(self.key, self.new.identity, self.store.instance(self.key), later)
        recovery = Recovery(self.store, later)
        self.store.restore(self.key, later.identity, self.store.instance(self.key), recovery.point().checksum)
        self.assertEqual(self.store.get(self.key).identity, self.new.identity)

    def test_lost_release_key_and_cli(self):
        def run(home, *args):
            result = subprocess.run([ROOT / "sdk/strata", "--json", *args],
                                    env={**os.environ, "STRATA_SDK_HOME": str(self.root / home)},
                                    cwd=self.root, text=True, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout)
            return json.loads(result.stdout)["result"]

        self.assertEqual(run("extra", "publisher", "--authority", self.root / "extra.key")["generation"], 1)
        # Simulate unavailable release credentials, keeping only public trust and the offline authority.
        (self.root / "one/private.key").rename(self.root / "unavailable")
        (self.root / "original.strata").write_bytes(self.old.raw)
        run("one", "rotate", "--authority", self.root / "offline/authority.key", "--out", "fresh")
        info = run("fresh", "resign", "original.strata", "--from-home", "one", "--output", "new.strata")
        self.assertEqual(info["generation"], 2)
        self.assertEqual(info["publisher"], self.old.publisher_id)
        checked = run("fresh", "verify", "new.strata")
        self.assertEqual(checked["sha256"], info["sha256"])
        candidate = self.store.inspect(self.root / "new.strata")
        self.assertEqual(self.approve(candidate).identity, candidate.identity)
        self.assertEqual(self.storage.read("data"), "23")
