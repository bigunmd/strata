import json
import time
from unittest.mock import patch

from browser.window import Browser, Gtk
from host.storage import Storage
from lab_fixture import lab_profile
from tests.browser_smoke import BrowserTestCase


class Consent(BrowserTestCase):
    def setUp(self):
        lab_profile(self)
        self.key = self.app.manifest["id"]
        self.saved = '{"version":1,"width":256,"steps":1024,"high":355,"low":135}'
        self.storage = Storage(self.store.root, self.app)
        self.storage.write("data", self.saved)
        self.window = Browser()
        self.addCleanup(self.window.destroy)
        self.window.show_all()
        self.library = self.window.library
        self.open_app()

    def open_app(self):
        self.library.open_buttons[self.key].clicked()
        self.wait_for(lambda: self.window.connected and not self.window.view.is_loading())
        self.wait_for(lambda: self.js("!busy && !requests.size && storageEnabled") == "true")

    def complete(self):
        self.wait_for(lambda: self.js("!busy && !requests.size") == "true")
        return self.js("Object.keys(results).join()")

    def test_web_partial_and_expiry(self):
        w = self.window
        self.js("$('compare').click(); 'ok'")
        self.decide()
        self.assertEqual(self.complete(), "web")
        self.assertEqual(w.jobs.sequence, 0)
        self.js("$('compare').click(); 'ok'")
        self.wait_for(lambda: w.prompt is not None)
        self.assertIn("Pressure Lab", w.prompt.get_property("text"))
        self.assertEqual(self.js("current===null"), "true")
        start = time.monotonic()
        self.wait_for(lambda: time.monotonic() - start > .25)
        self.assertEqual(self.js("current===null"), "true")
        self.decide("cpu")
        self.assertEqual(self.complete(), "web,single,multi")
        self.assertEqual(w.jobs.sequence, 2)
        self.assertFalse(w.access.tab or w.access.ticket)
        self.js("$('row-single').querySelector('button').click(); 'ok'")
        self.decide(expected=("cpu",))
        self.complete()
        self.assertEqual(w.jobs.sequence, 2)
        self.js("$('compare').click(); 'ok'")
        self.decide("gpu")
        self.assertEqual(self.complete(), "web,cuda")
        self.assertEqual(w.jobs.sequence, 3)

    def test_grant_return_and_revoke(self):
        w = self.window
        single = "$('row-single').querySelector('button').click(); 'ok'"
        self.js(single)
        self.decide("cpu", tab=True, expected=("cpu",))
        self.complete()
        self.js(single)
        self.complete()
        self.assertEqual(w.jobs.sequence, 2)
        self.js("$('high').value='380'; $('high').oninput(); 'ok'")
        previous = w.view
        tab = w.current
        w.apps.clicked()
        self.assertEqual(tab.access.tab, {"cpu"})
        self.library.revoke_buttons[self.key, "cpu"].clicked()
        self.assertFalse(tab.access.tab)
        self.open_app()
        self.assertIs(previous, w.view)
        self.assertEqual(self.js("model()[2]"), "380")
        self.js(single)
        self.decide(expected=("cpu",))
        self.complete()
        self.assertEqual(w.jobs.sequence, 2)
        self.js("$('row-cuda').querySelector('button').click(); 'ok'")
        self.decide(expected=("gpu",))
        self.complete()
        self.assertEqual(w.jobs.sequence, 2)

    def test_direct_launch_and_reinstalled_copy_have_no_authority(self):
        w = self.window
        self.js("""const receive = window.onStrataResult;
                   window.onStrataResult = msg => { if (msg.error) window.denied = msg.error; receive(msg); };
                   post({type:'run', mode:'single', input:'256 1024 355 135', cpu:true}); 'ok'""")
        self.wait_for(lambda: self.js("!!window.denied") == "true")
        self.assertEqual(w.jobs.sequence, 0)
        self.js("$('row-single').querySelector('button').click(); 'ok'")
        self.decide("cpu", tab=True, expected=("cpu",))
        self.complete()
        self.assertEqual(w.access.tab, {"cpu"})
        w.home()
        self.store.remove(self.key, self.app.identity)
        self.store.install(self.app, {})
        self.library.refresh()
        self.assertIsNone(w.access)
        self.open_app()
        self.assertFalse(w.access.tab)
        self.assertEqual(w.jobs.sequence, 1)

    def dialog(self, kind=Gtk.MessageDialog):
        def visible():
            return [w for w in Gtk.Window.list_toplevels() if isinstance(w, kind)
                    and w.get_transient_for() is self.window and w.get_visible()]
        self.wait_for(visible)
        return visible()[0]

    def choose(self, path):
        self.library.data_controls[self.key].import_button.clicked()
        dialog = self.dialog(Gtk.FileChooserDialog)
        dialog.set_filename(str(path))
        self.wait_for(lambda: dialog.get_filename() == str(path))
        dialog.response(Gtk.ResponseType.ACCEPT)
        return self.dialog()

    def test_import_review_cancel_failure_restart(self):
        w = self.window
        self.js("$('high').value='375'; $('high').oninput(); 'ok'")
        w.home()
        self.storage.move(self.root)
        self.library.refresh()
        old_view = w.previous.view
        path = self.root / "import.json"
        self.storage.export(path)
        value = dict(json.loads(path.read_text()), high=400)
        path.write_text("{}")
        self.choose(path).response(Gtk.ResponseType.CLOSE)
        self.assertEqual(self.storage.read("data"), self.saved)
        path.write_text(json.dumps(value))
        self.choose(path).response(Gtk.ResponseType.CANCEL)
        with patch("host.locations.os.replace", side_effect=OSError("Write failed")):
            self.choose(path).response(Gtk.ResponseType.ACCEPT)
        self.dialog().response(Gtk.ResponseType.CLOSE)
        self.assertEqual(self.storage.read("data"), self.saved)
        self.open_app()
        self.assertIs(old_view, w.view)
        self.assertEqual(self.js("model()[2]"), "375")
        w.home()
        confirmation = self.choose(path)
        path.write_text("{}")
        confirmation.response(Gtk.ResponseType.ACCEPT)
        self.assertEqual(json.loads(self.storage.read("data")), value)
        self.assertIsNone(w.view)
        self.assertEqual(w.jobs.sequence, 0)
        w.destroy()
        self.window = Browser()
        self.addCleanup(self.window.destroy)
        self.window.show_all()
        self.library = self.window.library
        self.open_app()
        self.assertEqual(self.js("model().join()"), "256,1024,400,135")
        self.assertFalse(self.window.access.tab)
        self.assertEqual(self.window.jobs.sequence, 0)
        self.assertEqual(self.complete(), "")
