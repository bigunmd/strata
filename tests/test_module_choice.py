"""Behavior shared by the original selector and the Rattle implementation."""
from pathlib import Path
from types import SimpleNamespace
import subprocess
import unittest
from unittest.mock import patch

from host import launcher
from tests.profiles import isolated_profile


class ModuleChoice(unittest.TestCase):
    def setUp(self):
        self.root, _ = isolated_profile(self)
        self.manifest = {
            "protocol": 2,
            "modes": {
                "parallel": {"requires": "cpu", "variants": {
                    "windows-x86_64": "other.exe", "linux-x86_64": "many"}},
                "device": {"requires": "gpu", "variants": {"linux-x86_64": "gpu"}},
                "single": {"requires": "cpu", "variants": {"linux-x86_64": "one"}},
                "mac": {"requires": "cpu", "variants": {"macos-aarch64": "mac"}},
            },
        }
        # Exercise the launch boundary with inert bytes. Never execute a fixture.
        self.package = SimpleNamespace(files={
            f"bin/{target}/{name}": name.encode()
            for mode in self.manifest["modes"].values()
            for target, name in mode["variants"].items()
        })

    def request(self, mode, cpu, gpu, size=1):
        return launcher._launch(self.manifest, self.package, b"x" * size, cpu, gpu,
                                mode, None, self.root)

    def test_approved_variant_and_payload(self):
        def inspect(binary, data, progress, control, profile, timeout):
            self.assertEqual(profile, self.manifest["modes"][name]["requires"])
            self.assertEqual(timeout, 120)
            return Path(binary).read_bytes(), data

        for name, cpu, gpu, expected in [
            ("parallel", True, False, b"many"), ("device", False, True, b"gpu"),
            ("single", True, True, b"one"), ("device", True, True, b"gpu"),
        ]:
            for size in (1, 1024):
                with self.subTest(name=name, size=size), patch.object(launcher, "_stream", inspect):
                    self.assertEqual(self.request(name, cpu, gpu, size), (expected, b"x" * size))

    def test_denied_before_app_start(self):
        for mode, cpu, gpu, size, reason in [
            (None, True, True, 1, "Unsupported app mode"),
            ("unknown", True, True, 1, "Unsupported app mode"),
            ("mac", True, True, 1, "No app build"),
            ("single", False, False, 1, "CPU access denied"),
            ("parallel", False, True, 1, "CPU access denied"),
            ("device", False, False, 1, "GPU access denied"),
            ("device", True, False, 1, "GPU access denied"),
            ("single", True, False, 0, "Invalid launch request"),
            ("device", False, True, 0, "Invalid launch request"),
            ("device", False, True, 1025, "input limit"),
            ("parallel", True, True, 1025, "input limit"),
        ]:
            with self.subTest(mode=mode, size=size), patch.object(launcher, "_stream") as start:
                with self.assertRaisesRegex(launcher.LaunchError, reason):
                    self.request(mode, cpu, gpu, size)
                start.assert_not_called()

    def test_bundled_denials(self):
        for mode, cpu, gpu, size, reason in [
            ("single", True, False, 1, "Unsupported app mode"),
            (None, False, True, 1, "CPU access denied"),
            (None, True, False, 0, "Invalid launch request"),
            (None, True, False, 1025, "input limit"),
        ]:
            with self.subTest(mode=mode, size=size), patch.object(subprocess, "run", wraps=subprocess.run) as run:
                with self.assertRaisesRegex(launcher.LaunchError, reason):
                    launcher.launch("pore-volume", b"x" * size, cpu, allow_gpu=gpu, mode=mode)
                self.assertTrue(all(call.args[0][0].name == "strata-runtime" for call in run.call_args_list))

    def test_host_sends_all_rows_and_keeps_paths_private(self):
        with patch.object(subprocess, "run", wraps=subprocess.run) as run:
            with self.assertRaisesRegex(launcher.LaunchError, "Unsupported app mode"):
                self.request("other", True, True)
        run.assert_called_once()
        frame = run.call_args.kwargs["input"]
        self.assertEqual(frame, bytes([3, 2, 1, 1, 3, 5]) + b"\x05other"
                         + b"\x08parallel\x02\x01\x01\x08parallel\x01\x01\x01"
                         + b"\x06device\x01\x02\x01\x06single\x01\x01\x01"
                         + b"\x03mac\x04\x01\x01\x01\x00x")

    def test_invalid_runtime_reply_cannot_launch(self):
        for reply in [b"", b"\x03", b"\x02\x02", b"\x03\x00", b"\x03\x06",
                      b"\x03\x02extra", b"\x03\x01"]:
            with self.subTest(reply=reply), patch.object(subprocess, "run") as run, \
                    patch.object(launcher, "_stream") as start:
                run.return_value = subprocess.CompletedProcess([], 0, stdout=reply)
                with self.assertRaises(launcher.LaunchError):
                    self.request("parallel", True, False)
                start.assert_not_called()

    def test_missing_executable_and_invalid_filename(self):
        del self.package.files["bin/linux-x86_64/one"]
        with patch.object(launcher, "_stream") as start:
            with self.assertRaisesRegex(launcher.LaunchError, "Missing native build"):
                self.request("single", True, False)
            start.assert_not_called()
        self.manifest["modes"]["single"]["variants"]["linux-x86_64"] = "../other"
        with patch.object(subprocess, "run") as run:
            with self.assertRaisesRegex(launcher.LaunchError, "Invalid native variant"):
                self.request("single", True, False)
            run.assert_not_called()
