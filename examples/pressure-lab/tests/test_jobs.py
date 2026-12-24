from pathlib import Path
from queue import Queue
from threading import Event
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import patch

from host.jobs import Jobs, fraction
from host.launcher import launch
from host.linux_process import ProcessControl
from lab_fixture import lab_profile


class NativeJobs(TestCase):
    def setUp(self):
        lab_profile(self)
        self.queue = Queue()
        self.updates = []
        self.jobs = Jobs(lambda *args: self.queue.put(args),
                         lambda _, message: self.updates.append(message), self.store)
        self.addCleanup(self.jobs.close)
        self.key = "pressure-lab"

    def start(self, payload="256 1024 355 135"):
        return self.jobs.start(self.key, "single", payload, True, False, self.app.identity,
                               title="Pressure Lab", label="Single")

    def until(self, ready):
        deadline = monotonic() + 10
        while not ready():
            self.assertLess(monotonic(), deadline)
            callback, *args = self.queue.get(timeout=5)
            callback(*args)

    def released(self):
        with self.store.manage(self.key, self.app.identity):
            self.assertEqual(list(self.store.apps.glob("strata-*")), [])

    def test_cancel_before_spawn(self):
        entered, release = Event(), Event()

        def delayed(*args, **kwargs):
            entered.set()
            release.wait(3)
            return launch(*args, **kwargs)

        with patch("host.jobs.launch", delayed), patch.object(ProcessControl, "run") as run:
            task_id = self.start()
            self.assertTrue(entered.wait(2))
            self.assertTrue(self.jobs.cancel(task_id))
            self.assertFalse(self.jobs.cancel(task_id))
            release.set()
            self.until(lambda: self.jobs.active is None)
            run.assert_not_called()
        self.assertEqual(self.jobs.last["state"], "cancelled")
        self.assertNotIn("data", self.jobs.last)
        self.released()

    def test_stop_restart_and_late_events(self):
        task_id = self.start("1024 32768 380 120")
        job = self.jobs.last
        self.until(lambda: fraction(job))
        pid = self.jobs.control.pid
        self.assertTrue(Path(f"/proc/{pid}").exists())
        self.assertTrue(self.jobs.cancel(task_id))
        self.until(lambda: self.jobs.active is None)
        self.assertEqual(job["state"], "cancelled")
        self.assertFalse(Path(f"/proc/{pid}").exists())
        self.assertFalse(job["events"])
        self.assertNotIn("data", job)
        self.released()
        self.start()
        count = len(self.updates)
        self.assertFalse(self.jobs.cancel(task_id))
        self.jobs.progress(job, {"fraction": 0.9})
        self.jobs.finish(job, {"state": "done", "data": "late"})
        self.assertEqual(len(self.updates), count)
        self.until(lambda: self.jobs.active is None)
        self.assertEqual(self.jobs.last["state"], "done")
        self.assertEqual(self.jobs.last["id"], task_id + 1)
        self.assertIn("data", self.jobs.last)

    def test_completed_before_gtk_delivery_wins(self):
        task_id = self.start()
        deadline = monotonic() + 3
        while not self.jobs.control.finished and monotonic() < deadline:
            sleep(.005)
        self.assertTrue(self.jobs.control.finished)
        self.assertFalse(self.jobs.cancel(task_id))
        self.until(lambda: self.jobs.active is None)
        self.assertEqual(self.jobs.last["state"], "done")
        self.released()

    def test_error_and_unknown_progress(self):
        self.assertIsNone(fraction({"events": [{"threads": 2}, {"fraction": True}, {"fraction": -1},
                                               {"fraction": 2}, {"fraction": "unknown"}]}))
        self.start("invalid")
        self.until(lambda: self.jobs.active is None)
        self.assertEqual(self.jobs.last["state"], "failed")
        self.assertNotIn("data", self.jobs.last)
        self.assertTrue(self.jobs.last["error"])
        self.released()

    def test_close_during_work(self):
        self.start("1024 32768 380 120")
        self.until(lambda: self.jobs.control.pid)
        pid = self.jobs.control.pid
        self.jobs.close()
        self.assertFalse(Path(f"/proc/{pid}").exists())
        self.released()
        self.assertIsNone(self.jobs.active)
        self.assertIsNone(self.jobs.last)
