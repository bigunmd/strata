"""Drive the task panel against real native processes in isolated profiles."""
from pathlib import Path
from unittest.mock import patch

from browser.window import Browser
from host.jobs import fraction
from host.storage import Storage
from lab_fixture import lab_profile
from test_native import has_cuda
from tests.browser_smoke import BrowserTestCase


class TaskBrowser(BrowserTestCase):
    def setUp(self):
        lab_profile(self)
        Storage(self.store.root, self.app).write(
            "data", '{"version":1,"width":1024,"steps":32768,"high":380,"low":120}')
        w = self.window = Browser()
        self.addCleanup(w.destroy)
        w.show_all()
        self.panel = w.tasks
        self.jobs = w.jobs
        w.library.open_buttons["pressure-lab"].clicked()
        self.ready()

    def ready(self):
        self.wait_for(lambda: self.window.connected and not self.window.view.is_loading())
        self.wait_for(lambda: self.js("!busy && storageEnabled") == "true")

    def run_single(self):
        self.js("$('row-single').querySelector('button').click(); 'ok'")
        self.decide("cpu", expected=("cpu",))
        self.wait_for(lambda: self.jobs.active and fraction(self.jobs.last))

    def stop(self):
        job = self.jobs.last
        pid = self.jobs.control.pid
        self.panel.stop.clicked()
        self.assertEqual(job["state"], "stopping")
        self.assertFalse(self.panel.stop.get_sensitive())
        self.wait_for(lambda: not self.jobs.active)
        self.assertEqual(job["state"], "cancelled")
        self.assertNotIn("data", job)
        self.assertFalse(Path(f"/proc/{pid}").exists())
        self.assertFalse(self.panel.stop.get_visible())
        self.assertIn("Stopped", self.panel.state.get_text())
        with self.store.manage("pressure-lab", self.app.identity):
            self.assertFalse(list(self.store.apps.glob("strata-*")))

    def test_detach_reopen_stop_and_restart(self):
        w = self.window
        self.panel.button.clicked()
        self.assertIn("No native tasks", self.panel.title.get_text())
        self.run_single()
        job = self.jobs.last
        before = fraction(job)
        w.current.header.close.clicked()
        self.assertIsNone(w.view)
        w.apps.clicked()
        self.wait_for(lambda: fraction(job) > before)
        self.assertEqual(self.panel.job_id, job["id"])
        self.assertIn("Pressure Lab", self.panel.title.get_text())
        self.assertEqual(self.panel.bar.get_fraction(), fraction(job))
        self.panel.back.clicked()
        self.wait_for(lambda: w.connected)
        self.wait_for(lambda: self.js("current?.id") == str(job["id"]))
        self.assertIs(self.jobs.last, job)
        self.assertEqual(self.jobs.sequence, 1)
        self.panel.button.clicked()
        self.stop()
        self.ready()
        self.assertEqual(self.js("results.single.cancelled"), "true")
        self.assertEqual(self.js("finalField===null"), "true")
        self.js("""$('width').value='256'; $('steps').value='1024'; $('steps').oninput();
                   $('row-single').querySelector('button').click(); 'ok'""")
        self.decide("cpu", expected=("cpu",))
        self.ready()
        self.assertEqual(self.jobs.sequence, 2)
        self.assertEqual(self.jobs.last["state"], "done")
        self.assertIn("Finished", self.panel.state.get_text())
        self.assertEqual(self.js("results.single.field.length"), "32768")

    def test_stop_comparison_skips_remaining_modes(self):
        w = self.window
        self.panel.button.clicked()
        self.js("""$('width').value='512'; $('steps').value='8192'; $('steps').oninput();
                   $('compare').click(); 'ok'""")
        self.decide("cpu", "gpu")
        self.wait_for(lambda: self.js("current?.mode") == "web")
        self.assertFalse(self.panel.stop.get_visible())
        self.assertIsNone(self.jobs.active)
        self.wait_for(lambda: self.jobs.active and fraction(self.jobs.last))
        self.assertTrue(w.access.ticket)
        self.stop()
        self.ready()
        self.assertFalse(w.access.ticket or w.access.tab)
        self.assertEqual(self.jobs.sequence, 1)
        self.assertEqual(self.js("Object.keys(results).join()"), "web,single")
        self.assertIn("Stopped", self.js("$('status').textContent"))
        self.js("$('row-multi').querySelector('button').click(); 'ok'")
        self.decide(expected=("cpu",))
        self.ready()
        self.assertEqual(self.jobs.sequence, 1)

    def test_window_close_stops_native_task(self):
        self.run_single()
        pid = self.jobs.control.pid
        self.window.destroy()
        self.assertFalse(Path(f"/proc/{pid}").exists())
        self.assertIsNone(self.jobs.active)
        self.store.remove("pressure-lab", self.app.identity)

    def test_sandbox_failure_keeps_web_available(self):
        self.panel.open()
        self.js("""$('width').value='256'; $('steps').value='1024'; $('steps').oninput(); 'ready'""")
        click = "$('row-single').querySelector('button').click(); 'ok'"
        with patch("host.linux_sandbox.ISOLATE", "/missing-fixture/strata-isolate"):
            self.js(click)
            self.decide("cpu", expected=("cpu",))
            self.ready()
        self.assertEqual(self.jobs.last["state"], "failed")
        self.assertIn("sandbox unavailable", self.panel.detail.get_text())
        self.assertNotIn("data", self.jobs.last)
        self.assertFalse(self.window.access.ticket)
        self.js("$('row-web').querySelector('button').click(); 'ok'")
        self.ready()
        self.assertEqual(self.js("results.web.field.length"), "32768")
        self.assertEqual(self.jobs.sequence, 1)
        self.js(click)
        self.decide("cpu", expected=("cpu",))
        self.ready()
        self.assertEqual(self.jobs.last["state"], "done")
        self.assertEqual(self.js("results.single.diff"), "0")

    def test_cuda_stop_and_restart(self):
        if not has_cuda():
            self.skipTest("CUDA unavailable")
        self.panel.button.clicked()
        click = "$('row-cuda').querySelector('button').click(); 'ok'"
        self.js(click)
        self.decide("gpu", expected=("gpu",))
        self.wait_for(lambda: self.jobs.active and fraction(self.jobs.last))
        self.assertIn("GPU", self.panel.title.get_text())
        self.stop()
        self.ready()
        self.js("$('width').value='256'; $('steps').value='1024'; $('steps').oninput(); " + click)
        self.decide("gpu", expected=("gpu",))
        self.ready()
        self.assertEqual(self.jobs.last["state"], "done")
        self.assertEqual(self.js("results.cuda.field.length"), "32768")
