"""Check the production Linux policy with disposable files and no external traffic."""
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import patch

from host import linux_sandbox as sandbox
from host.launcher import LaunchError, launch, _stream
from host.linux_process import Cancelled, ProcessControl
from tests.profiles import isolated_profile


class SandboxTests(TestCase):
    @classmethod
    def setUpClass(cls):
        directory = TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        root = Path(directory.name)
        cls.program = root / "test"
        cls.marker = root / "private.txt"
        cls.marker.write_text("temporary fixture")
        source = Path(__file__).with_name("sandbox_probe.c")
        subprocess.run(["cc", "-pthread", "-Wall", "-Werror", source, "-o", cls.program], check=True)

    def run_probe(self, payload, timeout=5, profile="cpu"):
        return _stream(self.program, payload, lambda _: None, self.control, profile, timeout)

    def setUp(self):
        isolated_profile(self)
        self.control = ProcessControl()

    def test_resources_and_private_files(self):
        with patch.dict(os.environ, STRATA_MARKER="temporary"):
            result = self.run_probe(os.fsencode(self.marker))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(b"isolated", result.stdout)
        self.assertEqual(self.marker.read_text(), "temporary fixture")

    def test_no_gpu_for_an_unreviewed_binary(self):
        with self.assertRaisesRegex(LaunchError, "GPU module not reviewed"):
            self.run_probe(os.fsencode(self.marker), profile="gpu")

    def test_wall_time_and_output(self):
        with self.assertRaises(subprocess.TimeoutExpired):
            self.run_probe(b"sleep", timeout=0.5)
        for command, error in ((b"stdout", "4 MiB"), (b"stderr", "1 MiB"), (b"events", "progress events")):
            with self.subTest(command=command), self.assertRaisesRegex(LaunchError, error):
                self.run_probe(command)
        self.assertIsNone(self.control.pid)

    def test_missing_scope_cannot_start_app(self):
        with patch.object(sandbox, "ISOLATE", "/missing-strata-fixture/strata-isolate"):
            with self.assertRaisesRegex(LaunchError, "sandbox unavailable"):
                launch("pore-volume", b"4 3", True)

    def test_unavailable_controls_abort_before_app(self):
        root = Path(__file__).resolve().parents[1]
        source = (root / "platform/linux-x86_64/isolate.cpp").read_text()
        fixture = self.program.with_name("bootstrap")
        for name, missing in (("/usr/bin/bwrap", "/missing-strata-fixture/bwrap"),
                              ("/usr/bin/systemd-run", "/missing-strata-fixture/systemd-run"),
                              ("seccomp_init(SCMP_ACT_ERRNO(EPERM))", "scmp_filter_ctx(nullptr)"),
                              ("memory.max", "missing-strata-cgroup")):
            with self.subTest(name=name), patch.object(sandbox, "ISOLATE", fixture):
                self.assertIn(name, source)
                subprocess.run(["c++", "-std=c++20", "-I" + str(root / ".toolchain/seccomp/usr/include"),
                                "-x", "c++", "-", "-o", fixture, "-l:libseccomp.so.2", "-lcrypto"],
                               input=source.replace(name, missing), text=True, check=True)
                with self.assertRaisesRegex(LaunchError, "Linux sandbox unavailable"):
                    self.run_probe(os.fsencode(self.marker))

    def test_stop_empties_the_actual_scope(self):
        ready = Event()
        args = sandbox.command(self.program, "cpu")
        unit = next(arg.split("=")[1] for arg in args if arg.startswith("--unit="))
        with patch.object(sandbox, "command", return_value=args), ThreadPoolExecutor(1) as pool:
            task = pool.submit(self.control.run, self.program, b"sleep", timeout=5, profile="cpu",
                               progress=lambda _: ready.set())
            self.assertTrue(ready.wait(2))
            group = subprocess.check_output(["systemctl", "--user", "show", unit,
                                             "--property=ControlGroup", "--value"], text=True).strip()
            self.assertTrue(group.endswith("/" + unit))
            folder = Path("/sys/fs/cgroup") / group.lstrip("/")
            self.assertEqual((folder / "memory.max").read_text().strip(), "536870912")
            self.assertEqual((folder / "pids.max").read_text().strip(), "32")
            self.assertIn("populated 1", (folder / "cgroup.events").read_text())
            self.control.cancel()
            with self.assertRaises(Cancelled):
                task.result(timeout=2)
        deadline = monotonic() + 2
        while folder.exists() and monotonic() < deadline:
            sleep(.02)
        self.assertFalse(folder.exists())
