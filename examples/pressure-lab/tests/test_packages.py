import io
import os
import shutil
import subprocess
import sys
import unittest
import zipfile
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from host.launcher import REGISTRY, ROOT, launch
from host.packages import MAGIC, LIMIT, PackageError
from lab_fixture import lab_profile


class PackageTests(unittest.TestCase):
    def setUp(self):
        lab_profile(self)

    def signed(self, files, key=None):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            for name, data in files.items():
                archive.writestr(name, data)
        body = buf.getvalue()
        return MAGIC + (key or self.key).sign(MAGIC + body) + body

    def test_integrity_and_publisher(self):
        bad = self.app.raw[:-1] + bytes([self.app.raw[-1] ^ 1])
        for raw in (b"", b"not a package", self.app.raw[:-150], bad,
                    self.signed(self.app.files, Ed25519PrivateKey.generate())):
            with self.assertRaises(PackageError):
                self.store.verify(raw)
        self.assertEqual(self.store.get("pressure-lab").identity, self.app.identity)
        with patch("host.packages.native_target", return_value="windows-x86_64"):
            with self.assertRaisesRegex(PackageError, "adapter"):
                self.store.verify(self.app.raw)

    def test_bad_signed_contents(self):
        files = self.app.files
        manifest = files["app.toml"]
        bad = [
            dict(files, **{"../outside": b"bad"}),
            {k: v for k, v in files.items() if k != "worker.js"},
            dict(files, **{"bin/linux-x86_64/pressure-one": b"invalid executable"}),
        ]
        for old, new in [(b"linux-x86_64", b"macos-aarch64"), (b"pressure-one", b"../wrong"),
                         (b'protocol = 2', b'protocol = 99'), (b'"cpu"', b'"other"'),
                         (self.app.manifest["version"].encode(), b"latest"), (b'"pressure-lab"', b'"../bad"')]:
            bad.append(dict(files, **{"app.toml": manifest.replace(old, new)}))
        for data in bad:
            with self.assertRaises(PackageError):
                self.store.verify(self.signed(data))
        self.assertFalse((self.root / "outside").exists())

    def test_no_overwrite_and_no_partial_install(self):
        before = self.store.path("pressure-lab").read_bytes()
        with self.assertRaisesRegex(PackageError, "Already installed"):
            self.store.install(self.app, {})
        with self.assertRaisesRegex(PackageError, "bundled"):
            self.store.install(self.app, {"pressure-lab"})
        with self.assertRaisesRegex(PackageError, "changed"):
            self.store.remove("pressure-lab", "stale")
        self.assertEqual(self.store.path("pressure-lab").read_bytes(), before)
        self.assertEqual(len(list(self.store.apps.iterdir())), 1)
        self.store.remove("pressure-lab", self.app.identity)
        with patch("host.packages.os.link", side_effect=OSError("disk error")):
            with self.assertRaises(OSError):
                self.store.install(self.app, {})
        self.assertFalse(list(self.store.apps.iterdir()))

    def test_symlink_and_oversize(self):
        link = self.root / "link.strata"
        link.symlink_to(self.source)
        with self.assertRaises(PackageError):
            self.store.inspect(link)
        with self.source.open("r+b") as out:
            out.truncate(LIMIT + 1)
        with self.assertRaises(PackageError):
            self.store.inspect(self.source)

    def test_busy_and_modified_install(self):
        with self.store.use("pressure-lab"):
            with self.assertRaisesRegex(PackageError, "busy"):
                self.store.remove("pressure-lab", self.app.identity)
        self.store.path("pressure-lab").write_bytes(self.app.raw[:-1])
        with patch("subprocess.run") as run:
            with self.assertRaises(PackageError):
                launch("pressure-lab", b"x", True, mode="single")
            run.assert_not_called()

    def test_installed_app_without_sources_or_original_package(self):
        self.source.unlink()
        release = self.root / "standalone"
        shutil.copytree(ROOT / "host", release / "host", ignore=shutil.ignore_patterns("__pycache__"))
        binaries = release / "build" / "linux-x86_64"
        binaries.mkdir(parents=True)
        for name in ("strata-runtime", "strata-isolate"):
            shutil.copy2(ROOT / "build/linux-x86_64" / name, binaries)
        code = """
from host.launcher import REGISTRY, launch
from host.packages import Store
assert not REGISTRY['apps']
page = Store().get('pressure-lab').html()
assert 'new Worker(' in page and '<!-- include' not in page
result = launch('pressure-lab', b'256 16 350 130', True, mode='single')
assert result.returncode == 0 and len(result.stdout) == 256*128*4
"""
        subprocess.run([sys.executable, "-c", code], cwd=release,
                       env={k:v for k,v in os.environ.items() if k != "PYTHONPATH"},
                       check=True, timeout=15)
        self.assertEqual({p.name for p in binaries.iterdir()}, {"strata-runtime", "strata-isolate"})
