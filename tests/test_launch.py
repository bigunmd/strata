import subprocess
import unittest
from unittest.mock import patch

from host import launcher as host
from tests.profiles import isolated_profile


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        isolated_profile(self)

    def test_protocol(self):
        binary = host.ROOT / "build/linux-x86_64/strata-runtime"
        for header, size, expected in [
            ([], 0, 64), ([1, 1], 0, 64), ([3, 1, 1], 1, 64),
            ([2, 2, 2], 1, 0), ([2, 2, 1], 1, 65), ([2, 1, 2], 1, 65),
            ([2, 1, 1], 1, 0), ([2, 2, 0], 1, 65), ([2, 3, 3], 1, 65),
            ([1, 1, 0], 1, 65), ([1, 2, 2], 1, 65), ([1, 1, 3], 1, 65),
            ([1, 1, 1], 0, 64), ([1, 1, 1], 1, 0),
            ([1, 1, 1], 1024, 0), ([1, 1, 1], 1025, 66),
        ]:
            with self.subTest(header=header, size=size):
                result = subprocess.run([binary], input=bytes(header) + b"x" * size, timeout=5)
                self.assertEqual(result.returncode, expected)

    def test_independent_apps(self):
        with patch.dict(host.REGISTRY["apps"], {"echo": "tests/echo"}):
            for app, expected in [("echo", b"4 3\n"), ("pore-volume", b"2058\n")]:
                result = host.launch(app, b"4 3\n", True)
                self.assertEqual((result.returncode, result.stdout), (0, expected))

    def test_denial_stops_before_app(self):
        with patch.object(subprocess, "run", wraps=subprocess.run) as run:
            with self.assertRaisesRegex(host.LaunchError, "CPU access denied"):
                host.launch("pore-volume", b"1 1\n")
            self.assertEqual(run.call_count, 1)

    def test_unknown_id(self):
        with patch.object(subprocess, "run") as run:
            with self.assertRaises(host.LaunchError):
                host.launch("/bin/echo", b"x", True)
            run.assert_not_called()


class PlatformTests(unittest.TestCase):
    def test_exact_selection(self):
        variants = {key: f"app-{key}" for key in host.TARGETS}
        for system, machine, target in [
            ("Linux", "x86_64", "linux-x86_64"),
            ("Windows", "AMD64", "windows-x86_64"),
            ("Darwin", "arm64", "macos-aarch64"),
            ("Darwin", "x86_64", "macos-x86_64"),
        ]:
            with patch("platform.system", return_value=system), patch("platform.machine", return_value=machine):
                self.assertEqual(host.native_target(), target)
                self.assertEqual(host.select_variant(variants, target), f"app-{target}")
                if system != "Linux":
                    with self.assertRaisesRegex(host.LaunchError, "No app build"):
                        host.select_variant({"linux-x86_64": "app"}, target)
                    with patch.object(subprocess, "run") as run:
                        with self.assertRaisesRegex(host.LaunchError, "No runtime adapter"):
                            host.launch("pore-volume", b"x", True)
                        run.assert_not_called()

    def test_missing_build(self):
        with patch("pathlib.Path.is_file", return_value=False), patch.object(subprocess, "run") as run:
            with self.assertRaisesRegex(host.LaunchError, "Missing native build"):
                host.launch("pore-volume", b"x", True)
            run.assert_not_called()
