import json
from unittest.mock import patch

from browser.window import Browser
from host import jobs
from tests.browser_smoke import BrowserTestCase
from test_native import has_cuda


class LabBrowser(BrowserTestCase):
    def setUp(self):
        self.window = Browser()
        self.addCleanup(self.window.destroy)
        self.window.show_all()
        self.ready()
        self.wait_for(lambda: self.js("!!results.web && !busy") == "true")
        self.assertEqual(self.js("results.web.field.length"), "73728")
        self.assertEqual(self.window.jobs.sequence, 0)

    def ready(self):
        self.wait_for(lambda: self.window.connected and not self.window.view.is_loading())

    def test_comparison(self):
        window = self.window
        self.assertEqual(self.js("$('row-cuda').querySelector('button').disabled"), "true")
        window.cpu.set_active(True)
        window.gpu.set_active(True)
        self.wait_for(lambda: self.js("grants.gpu && grants.cpu") == "true")
        self.js("$('compare').click(); 'ok'")
        self.wait_for(lambda: self.js("!busy") == "true")
        summary = self.js("""JSON.stringify(ids.map(k=>{
            const r=results[k];
            return {mode:k, ms:r.ms, gap:r.gap, diff:r.diff, error:r.error};
        }))""")
        print("Comparison:", summary)
        for row in json.loads(summary):
            if row["mode"] == "cuda" and not has_cuda():
                self.assertIn("error", row)
                continue
            self.assertNotIn("error", row)
            self.assertGreater(row["ms"], 0)
            self.assertIsNotNone(row["gap"])
            if row["mode"] != "web":
                self.assertLessEqual(row["diff"], 0.001)
        self.assertEqual(self.js("frames.length"), "17")
        self.js("$('high').value='360'; $('high').oninput(); 'changed'")
        self.assertEqual(self.js("Object.keys(results).length"), "0")

    def test_close_and_return(self):
        window = self.window
        window.cpu.set_active(True)
        self.wait_for(lambda: self.js("!!grants.cpu") == "true")
        with patch.object(jobs, "launch", wraps=jobs.launch) as launch:
            self.js("""$('width').value='1024'; $('steps').value='16384';
                       $('steps').oninput(); $('row-single').querySelector('button').click(); 'ok'""")
            self.wait_for(lambda: window.jobs.active == "pressure-lab")
            job = window.jobs.latest["pressure-lab"]
            self.wait_for(lambda: len(job["events"]) >= 2)
            window.close_tab.clicked()
            self.assertIsNone(window.view)
            self.assertEqual(job["state"], "running")
            first = len(job["events"])
            self.wait_for(lambda: len(job["events"]) > first)
            print("Closed tab:", window.empty.get_label())
            window.empty.clicked()
            self.ready()
            self.assertFalse(window.cpu.get_active())
            self.assertEqual(job["state"], "running")
            self.wait_for(lambda: self.js("current?.id") == str(job["id"]))
            self.wait_for(lambda: self.js("!!results.single?.field && !busy") == "true")
            self.assertEqual(self.js("results.single.field.length"), "524288")
            self.assertEqual(self.js("results.single.restored"), "true")
            self.assertEqual(self.js("frames.length"), "17")
            self.assertEqual(self.js("!!results.web"), "false")
            print("Reattached:", self.js("$('status').textContent"))
            window.close_tab.clicked()
            window.empty.clicked()
            self.ready()
            self.wait_for(lambda: self.js("!!results.single?.field && !busy") == "true")
            self.assertIs(window.jobs.latest["pressure-lab"], job)
            self.assertEqual(launch.call_count, 1)
