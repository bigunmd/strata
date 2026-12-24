import json
from unittest.mock import patch

from browser.window import Browser, Gtk
from lab_fixture import lab_profile
from host import jobs
from tests.browser_smoke import BrowserTestCase
from test_native import has_cuda


class LabBrowser(BrowserTestCase):
    def setUp(self):
        lab_profile(self)
        self.window = Browser()
        self.addCleanup(self.window.destroy)
        self.window.show_all()
        self.window.library.open_buttons["pressure-lab"].clicked()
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


class PackageLifecycle(BrowserTestCase):
    def setUp(self):
        lab_profile(self, install=False)
        self.window = Browser()
        self.addCleanup(self.window.destroy)
        self.window.show_all()
        self.library = self.window.library
        self.assertIsNone(self.window.view)
        self.assertNotIn("pressure-lab", self.library.open_buttons)

    def dialog(self, widget_type=Gtk.MessageDialog):
        def visible():
            return [w for w in Gtk.Window.list_toplevels()
                    if isinstance(w, widget_type) and w.get_visible()
                    and w.get_transient_for() is self.window]
        self.wait_for(visible)
        return visible()[0]

    def choose(self):
        self.library.install_button.clicked()
        chooser = self.dialog(Gtk.FileChooserDialog)
        chooser.set_filename(str(self.source))
        self.wait_for(lambda: chooser.get_filename() == str(self.source))
        chooser.response(Gtk.ResponseType.ACCEPT)
        return self.dialog()

    def open_installed(self):
        self.library.open_buttons["pressure-lab"].clicked()
        win = self.window
        self.wait_for(lambda: win.connected and not win.view.is_loading())
        self.assertFalse(win.cpu.get_active() or win.gpu.get_active())
        self.wait_for(lambda: self.js("!!results.web && !busy") == "true")

    def test_in_window_install_remove_reinstall(self):
        win = self.window
        self.choose().response(Gtk.ResponseType.CANCEL)
        self.assertFalse(self.store.path("pressure-lab").exists())
        review = self.choose()
        self.assertIn("Pressure Lab", review.get_property("text"))
        review.response(Gtk.ResponseType.ACCEPT)
        self.assertIsNone(win.view)
        self.assertEqual(win.jobs.sequence, 0)
        bad = self.root / "invalid.strata"
        bad.write_bytes(self.app.raw[:-30])
        self.library.review(bad)
        error = self.dialog()
        self.assertIn("Signature mismatch", error.get_property("text"))
        error.response(Gtk.ResponseType.CLOSE)
        self.assertEqual(self.store.get("pressure-lab").identity, self.app.identity)
        self.open_installed()
        win.cpu.set_active(True)
        self.wait_for(lambda: self.js("!!grants.cpu") == "true")
        self.js("$('row-single').querySelector('button').click(); 'ok'")
        self.wait_for(lambda: win.jobs.active == "pressure-lab")
        win.apps.clicked()
        self.assertFalse(self.library.remove_buttons["pressure-lab"].get_sensitive())
        self.wait_for(lambda: not win.jobs.active)
        self.assertIn("data", win.jobs.latest["pressure-lab"])
        self.library.remove_buttons["pressure-lab"].clicked()
        self.dialog().response(Gtk.ResponseType.CANCEL)
        self.assertTrue(self.store.path("pressure-lab").exists())
        self.library.remove_buttons["pressure-lab"].clicked()
        self.dialog().response(Gtk.ResponseType.ACCEPT)
        self.assertNotIn("pressure-lab", win.jobs.latest)
        self.assertNotIn("pressure-lab", self.library.open_buttons)
        self.assertFalse(self.store.path("pressure-lab").exists())
        self.assertEqual(self.source.read_bytes(), self.app.raw)
        self.choose().response(Gtk.ResponseType.ACCEPT)
        self.open_installed()
        self.assertEqual(self.js("Object.keys(results).join()"), "web")
        self.assertEqual(win.jobs.sequence, 1)
