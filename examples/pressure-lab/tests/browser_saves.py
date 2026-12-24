"""Save in a separate Strata process and exercise restore and removal through GTK."""
import os
import subprocess
import sys
from pathlib import Path

from browser.window import Browser, Gtk
from host.launcher import ROOT
from host.storage import Storage
from lab_fixture import lab_profile
from tests.browser_smoke import BrowserTestCase


class ScenarioBrowser(BrowserTestCase):
    def open_lab(self):
        self.window.library.open_buttons["pressure-lab"].clicked()
        self.wait_for(lambda: self.window.connected and not self.window.view.is_loading())
        self.assertFalse(self.window.access.tab)

    def dialog(self):
        def visible():
            return [w for w in Gtk.Window.list_toplevels()
                    if isinstance(w, Gtk.MessageDialog) and w.get_visible()
                    and w.get_transient_for() is self.window]
        self.wait_for(visible)
        return visible()[0]

    def save_session(self):
        self.window = Browser()
        self.window.show_all()
        self.open_lab()
        self.wait_for(lambda: self.js("!!results.web && !busy") == "true")
        self.js("$('row-single').querySelector('button').click(); 'ok'")
        self.decide("cpu", tab=True, expected=("cpu",))
        self.wait_for(lambda: self.js("!!results.single?.field && !busy") == "true")
        self.js("""$('width').value='256'; $('steps').value='4096';
                   $('high').value='355'; $('low').value='135'; $('low').oninput();
                   $('row-web').querySelector('button').click(); 'ok'""")
        self.wait_for(lambda: self.js("!!results.web && !busy && !requests.size") == "true")
        self.js("$('save').click(); 'ok'")
        self.wait_for(lambda: self.js("$('saveState').textContent.startsWith('Saved (')") == "true")
        self.window.destroy()

    def restored(self):
        self.open_lab()
        self.wait_for(lambda: self.js("!busy && $('saveState').textContent==='Saved scenario loaded'") == "true")
        self.assertEqual(self.js("model().join()"), "256,4096,355,135")
        self.assertEqual(self.js("Object.keys(results).length"), "0")
        self.assertEqual(self.window.jobs.sequence, 0)

    def test_save_restart_clear_reinstall(self):
        lab_profile(self)
        storage = Storage(self.store.root, self.app)
        # Both processes resolve the same per-app destination independently.
        storage.move(self.root)
        imports = os.pathsep.join([str(ROOT), str(Path(__file__).resolve().parent)])
        subprocess.run([sys.executable, "-W", "ignore::DeprecationWarning:gi.events", "-c",
                        "from browser_saves import ScenarioBrowser; ScenarioBrowser().save_session()"],
                       env=dict(os.environ, PYTHONPATH=imports), check=True, timeout=55)
        initial = storage.usage()
        self.assertGreater(initial.cache, 0)
        self.assertGreater(initial.data, 0)
        self.window = Browser()
        self.addCleanup(self.window.destroy)
        self.window.show_all()
        library = self.window.library
        self.restored()
        self.assertEqual(self.js("$('status').textContent"), "Cached preview")
        self.js("$('width').value='512'; $('width').oninput(); $('load').click(); 'ok'")
        self.wait_for(lambda: self.js("!busy && model()[0]===256") == "true")
        self.window.home()
        library.cache_buttons["pressure-lab"].clicked()
        self.dialog().response(Gtk.ResponseType.ACCEPT)
        self.assertEqual(storage.usage().total, initial.total - initial.cache)
        self.assertFalse(library.cache_buttons["pressure-lab"].get_sensitive())
        library.remove_buttons["pressure-lab"].clicked()
        dialog = self.dialog()
        self.assertFalse(self.option(dialog).get_active())
        dialog.response(Gtk.ResponseType.ACCEPT)
        self.assertEqual(storage.usage().data, initial.data)
        library.review(self.source)
        self.dialog().response(Gtk.ResponseType.ACCEPT)
        self.restored()
        self.assertEqual(self.js("$('status').textContent"), "Ready to run")
        self.window.home()
        for response in (Gtk.ResponseType.CANCEL, Gtk.ResponseType.ACCEPT):
            library.remove_buttons["pressure-lab"].clicked()
            dialog = self.dialog()
            self.option(dialog).set_active(True)
            dialog.response(Gtk.ResponseType.ACCEPT)
            self.assertEqual(storage.usage().data, initial.data)
            self.dialog().response(response)
            if response == Gtk.ResponseType.CANCEL:
                self.assertEqual(storage.usage().data, initial.data)
        self.assertIsNone(storage.read("data"))

    def option(self, dialog):
        return next(w for w in dialog.get_message_area().get_children() if isinstance(w, Gtk.CheckButton))

    def test_invalid_save_keeps_current_inputs(self):
        lab_profile(self)
        storage = Storage(self.store.root, self.app)
        storage.write("data", '{"version":1,"width":256,"steps":1024,"high":399,"low":115}')
        self.window = Browser()
        self.addCleanup(self.window.destroy)
        self.window.show_all()
        self.open_lab()
        self.wait_for(lambda: self.js("$('saveState').classList.contains('error')") == "true")
        self.assertEqual(self.js("model().join()"), "384,8192,380,120")
        self.assertEqual(self.window.jobs.sequence, 0)

    def test_bad_preview_and_rejected_write_preserve_save(self):
        lab_profile(self)
        storage = Storage(self.store.root, self.app)
        saved = '{"version":1,"width":256,"steps":4096,"high":355,"low":135}'
        storage.write("data", saved)
        storage.write("cache", "{")
        self.window = Browser()
        self.addCleanup(self.window.destroy)
        self.window.show_all()
        self.restored()
        self.assertIn("Preview unavailable", self.js("$('status').textContent"))
        self.js("""record('data', 'a'.repeat(65537)).catch(error => note(error.message, true)); 'ok'""")
        self.wait_for(lambda: self.js("$('saveState').textContent.includes('quota')") == "true")
        self.assertEqual(storage.read("data"), saved)
