from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Queue
from subprocess import TimeoutExpired
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest import TestCase

from host.linux_process import Cancelled, ProcessControl


class LinuxProcessTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.helper = Path(directory.name) / "helper"
        self.helper.write_text("""#!/bin/sh
sleep 20 &
echo "{\\"child\\":$!}" >&2
wait
""")
        self.helper.chmod(0o700)

    def test_process_group_is_scoped(self):
        events = Queue()
        first, second = ProcessControl(), ProcessControl()
        with ThreadPoolExecutor(2) as pool:
            a = pool.submit(first.run, self.helper, b"", timeout=3, progress=events.put)
            descendant = events.get(timeout=2)["child"]
            b = pool.submit(second.run, self.helper, b"", timeout=3, progress=events.put)
            other = events.get(timeout=2)["child"]
            first.cancel()
            with self.assertRaises(Cancelled):
                a.result(timeout=2)
            self.assertTrue(Path(f"/proc/{other}").is_dir())
            second.cancel()
            with self.assertRaises(Cancelled):
                b.result(timeout=2)
        for pid in (descendant, other):
            deadline = monotonic() + 1
            while Path(f"/proc/{pid}").exists() and monotonic() < deadline:
                sleep(.02)
            self.assertFalse(Path(f"/proc/{pid}").exists())

    def test_timeout_releases_child(self):
        control = ProcessControl()
        with self.assertRaises(TimeoutExpired):
            control.run(self.helper, b"", timeout=.10)
        self.assertIsNone(control.pid)
