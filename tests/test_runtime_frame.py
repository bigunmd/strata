"""Exercise the actual stage 0 executable independently of the host encoder."""
import subprocess
import unittest

from host.launcher import ROOT

BINARY = ROOT / "build/linux-x86_64/strata-runtime"


def name(raw):
    return bytes([len(raw)]) + raw


def frame(mode=b"cpu", rows=((b"cpu", 1, 1, 1),), *, target=1, adapters=1, grants=1,
          protocol=2, data=b"x"):
    header = bytes([3, protocol, target, adapters, grants, len(rows)])
    catalog = b"".join(name(key) + bytes([platform, access, present])
                       for key, platform, access, present in rows)
    return header + name(mode) + catalog + len(data).to_bytes(2, "little") + data


class RuntimeFrame(unittest.TestCase):
    def check(self, data, status, row=None):
        result = subprocess.run([BINARY], input=data, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, status, data[:40])
        self.assertEqual(result.stdout, b"" if row is None else bytes([3, row]))

    def test_exact_name_and_platform(self):
        rows = [(b"cpu", 2, 1, 1), (b"cpu-2", 1, 1, 1), (b"cpu", 1, 1, 1),
                (b"cpu", 8, 1, 1), (b"cpu", 4, 1, 1)]
        for target, index in [(1, 3), (2, 1), (4, 5), (8, 4)]:
            self.check(frame(rows=rows, target=target, adapters=15), 0, index)
        self.check(frame(b"cpu-2", rows), 0, 2)
        self.check(frame(b"cp", rows), 68)
        self.check(frame(b"gpu", rows), 68)
        self.check(frame(rows=rows[:2]), 69)
        self.check(frame(rows=rows, target=4), 70)
        self.check(frame(target=3), 72)
        self.check(frame(rows=rows + [rows[2]]), 73)
        self.check(frame(rows=[(b"cpu", 1, 1, 0)]), 71)

    def test_protocols_grants_and_limits(self):
        for version, mode, access in [(1, b"", 1), (2, b"one", 1), (2, b"gpu", 2)]:
            rows = [(mode, 1, access, 1)]
            for grants in range(4):
                allowed = bool(grants & access)
                expected = 0 if allowed else (65 if access == 1 else 67)
                self.check(frame(mode, rows, protocol=version, grants=grants),
                           expected, 1 if allowed else None)
            for size, status in [(0, 64), (1, 0), (1024, 0), (1025, 66)]:
                self.check(frame(mode, rows, protocol=version, grants=access, data=bytes(size)),
                           status, 1 if status == 0 else None)

    def test_bounded_catalog(self):
        rows = [(b"x" * 61 + f"{i:02}".encode(), 1, 1, 1) for i in range(65)]
        self.check(frame(rows[63][0], rows[:64]), 0, 64)
        self.check(frame(rows[0][0], rows), 64)
        self.check(frame(b"x" * 64), 64)

    def test_malformed_frames_never_return_an_id(self):
        valid = frame()
        for end in range(len(valid)):
            self.check(valid[:end], 64)
        for data in [valid + b"x", b"\x04" + valid[1:], frame(protocol=3), frame(rows=[]),
                     frame(protocol=1), frame(grants=4), frame(adapters=16), frame(b"../echo"),
                     frame(rows=[(b"", 1, 1, 1)]), frame(rows=[(b"cpu", 3, 1, 1)]),
                     frame(rows=[(b"cpu", 1, 1, 2)]), frame(rows=[(b"cpu", 1, 3, 1)]),
                     frame(rows=[(b"cpu", 1, 1, 1), (b"bad!", 1, 1, 1)])]:
            self.check(data, 64)
