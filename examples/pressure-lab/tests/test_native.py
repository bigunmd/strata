import ctypes
import subprocess
import unittest
from array import array
from unittest.mock import patch

from host.launcher import LaunchError, launch
from lab_fixture import lab_profile


def has_cuda():
    try:
        return ctypes.CDLL("libcuda.so.1").cuInit(0) == 0
    except OSError:
        return False


def reference():
    # Independent double-precision update for a small asymmetric case.
    w, h = 256, 128
    field = [250.] * (w*h)
    free = []
    for y in range(1, h-1):
        for x in range(1, w-1):
            i = y*w+x
            if (x-88)**2 + (y-64)**2 <= 64:
                field[i] = 350.
            elif (x-168)**2 + (y-64)**2 <= 64:
                field[i] = 130.
            else:
                free.append(i)
    for _ in range(16):
        previous = field
        field = previous.copy()
        for i in free:
            neighbors = previous[i-1]+previous[i+1]+previous[i-w]+previous[i+w]
            field[i] += (neighbors-4*previous[i])/8
    return field


class PressureTests(unittest.TestCase):
    def setUp(self):
        lab_profile(self)

    def test_grants_are_independent(self):
        for mode, cpu, gpu in [("single", False, True), ("multi", False, False), ("cuda", True, False)]:
            with patch.object(subprocess, "run", wraps=subprocess.run) as run:
                with self.assertRaisesRegex(LaunchError, "denied"):
                    launch("pressure-lab", b"x", cpu, allow_gpu=gpu, mode=mode)
                self.assertEqual(run.call_count, 1)
                self.assertEqual(run.call_args.args[0][0].name, "strata-runtime")

    def test_no_command_from_page(self):
        with patch.object(subprocess, "run") as run:
            with self.assertRaises(LaunchError):
                launch("pressure-lab", b"x", True, mode="/bin/echo")
            run.assert_not_called()

    def test_reject_invalid_work(self):
        for request in (b"128 32 380 120", b"256 0 380 120", b"1024 32769 380 120",
                        b"256 16 200 120", b"256 16 380 120 extra"):
            result = launch("pressure-lab", request, True, mode="single")
            self.assertEqual((result.returncode, result.stdout), (2, b""))

    def check_solver(self, mode):
        events = []
        result = launch("pressure-lab", b"256 16 350 130\n", mode != "cuda",
                        allow_gpu=mode == "cuda", mode=mode, progress=events.append)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([e["fraction"] for e in events[1:]], [i/16 for i in range(1, 17)])
        self.assertTrue(all(len(e["frame"]) == 25600 for e in events[1:]))
        field = array("f", result.stdout)
        self.assertEqual(len(field), 256*128)
        self.assertLess(max(abs(x-y) for x, y in zip(field, reference())), 0.001)
        return events[0]

    def test_cpu(self):
        self.assertEqual(self.check_solver("single")["threads"], 1)
        self.assertGreater(self.check_solver("multi")["threads"], 1)

    @unittest.skipUnless(has_cuda(), "No CUDA device")
    def test_cuda(self):
        self.assertTrue(self.check_solver("cuda")["device"])
