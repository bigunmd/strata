"""Exercise a standalone app and a disposable SDK publisher outside the checkout."""
import io
import json
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch
import zipfile

from host.linux_process import MAX_OUTPUT, MAX_DIAGNOSTICS
from host.packages import LIMIT, MAGIC, SDK_VERSION, PackageError, Store
from host.storage import quota
from scripts.package import build, publisher, read_key
from tests.profiles import isolated_profile

ROOT = Path(__file__).resolve().parents[1]


def sample(case):
    work, store = isolated_profile(case)
    env = patch.dict(os.environ, STRATA_SDK_HOME=str(work))
    env.start()
    case.addCleanup(env.stop)
    key = work / "private.key"
    publisher(key, Store(work / "publisher"))
    signing = read_key(key)
    package = build(ROOT / "sdk/starter", ROOT / "build/sdk-sample", signing)
    return work, signing, package


class SDK(unittest.TestCase):
    def setUp(self):
        self.work, self.signing, self.package = sample(self)
        self.path = self.work / "sample.strata"
        self.path.write_bytes(self.package.raw)

    def cli(self, *args, error=None):
        reply = subprocess.run([ROOT / "sdk/strata", "--json", *args], cwd=self.work,
                               capture_output=True, text=True, timeout=45)
        self.assertEqual(reply.returncode, int(bool(error)), (reply.stderr, reply.stdout))
        data = json.loads(reply.stdout)
        self.assertEqual(data["sdk"], SDK_VERSION)
        self.assertEqual(data["ok"], not error)
        if error:
            self.assertEqual(data["error"]["code"], error)
            self.assertTrue(data["error"]["message"])
            return data["error"]["message"]
        return data["result"]

    def test_contract_matches_host(self):
        contract = self.cli("contract")
        self.assertEqual(contract["sdk"], SDK_VERSION)
        limits = contract["limits"]
        self.assertEqual(limits["stdout_bytes"], MAX_OUTPUT)
        self.assertEqual(limits["stderr_bytes"], MAX_DIAGNOSTICS)
        self.assertEqual(limits["package_bytes"], LIMIT)
        for slot in ("data", "cache"):
            self.assertEqual(limits[slot + "_bytes"], quota(slot))

    def test_scaffold_and_validation(self):
        self.cli("new", "app", "--id", "../bad", error="INVALID")
        self.cli("new", "app", "--id", "my-square")
        self.cli("new", "app", error="EXISTS")
        self.assertEqual(self.cli("check", "app")["id"], "my-square")
        config = self.work / "app/app.toml"
        text = config.read_text()
        for new in ("2", "true", '"1"'):
            config.write_text(text.replace("sdk = 1", f"sdk = {new}"))
            self.cli("check", "app", error="VERSION")
        config.write_text(text)
        (self.work / "app/strata.js").write_text("")
        self.cli("check", "app", error="INVALID")

    def test_unknown_signed_version_rejected_before_install(self):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            for name, raw in self.package.files.items():
                if name == "app.toml":
                    raw = raw.replace(b"sdk = 1", b"sdk = 2")
                archive.writestr(name, raw)
        body = stream.getvalue()
        self.path.write_bytes(MAGIC + self.signing.sign(MAGIC + body) + body)
        with self.assertRaisesRegex(PackageError, "Unsupported Strata SDK version"):
            Store(self.work / "publisher").inspect(self.path)
        self.cli("verify", self.path, error="VERSION")

    def test_verified_native_cases(self):
        self.cli("publisher")
        self.assertEqual(self.cli("verify", self.path)["sha256"], self.package.identity)
        cases = ROOT / "sdk/starter/cases.json"
        self.cli("test", self.path, "--cases", cases, error="USAGE")
        result = self.cli("test", self.path, "--cases", cases, "--allow-cpu")
        self.assertEqual(result["passed"], 5)
        bad = self.work / "cases.json"
        bad.write_text("[{}]")
        self.cli("test", self.path, "--cases", bad, "--allow-cpu", error="INVALID")
        bad.write_text(cases.read_text().replace("144", "145"))
        self.cli("test", self.path, "--cases", bad, "--allow-cpu", error="TEST")
        self.path.write_bytes(self.package.raw[:-1])
        self.cli("test", self.path, "--cases", cases, "--allow-cpu", error="VERIFY")
        self.assertFalse((self.work / "profile/apps").exists())
