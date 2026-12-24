"""Exercise real folder and file choosers in a disposable library."""
from unittest.mock import patch

from browser.window import Browser, Gtk
from host.storage import Storage
from lab_fixture import lab_profile
from tests.browser_smoke import BrowserTestCase


class LibraryLocations(BrowserTestCase):
    def setUp(self):
        lab_profile(self)
        self.key = self.app.manifest["id"]
        self.storage = Storage(self.store.root, self.app)
        self.window = Browser()
        self.addCleanup(self.window.destroy)
        self.window.show_all()
        self.lib = self.window.library

    @property
    def controls(self):
        return self.lib.data_controls[self.key]

    def dialog(self, kind=Gtk.MessageDialog):
        def visible():
            return [w for w in Gtk.Window.list_toplevels() if isinstance(w, kind)
                    and w.get_transient_for() is self.window and w.get_visible()]
        self.wait_for(visible)
        return visible()[0]

    def pick(self, target):
        self.controls.change.clicked()
        chooser = self.dialog(Gtk.FileChooserDialog)
        chooser.set_filename(str(target))
        self.wait_for(lambda: chooser.get_filename() == str(target))
        chooser.response(Gtk.ResponseType.ACCEPT)
        dialog = self.dialog()
        self.assertIn(str(target), dialog.get_property("secondary-text"))
        return dialog

    def test_native_controls(self):
        self.assertFalse(self.controls.export.get_sensitive())
        self.controls.change.clicked()
        self.dialog(Gtk.FileChooserDialog).response(Gtk.ResponseType.CANCEL)
        with patch("browser.data.reveal") as reveal:
            self.controls.open.clicked()
            reveal.assert_called_once_with(self.storage.location.default)
        self.assertTrue(self.storage.location.default.is_dir())
        parent = self.root / "disk"
        parent.mkdir()
        save = '{"version":1,"width":256,"steps":4096,"high":355,"low":135}'
        self.storage.write("data", save)
        self.storage.write("cache", "preview")
        self.lib.refresh()
        self.pick(parent).response(Gtk.ResponseType.CANCEL)
        self.assertEqual(self.storage.location.folder(), self.storage.location.default)
        self.pick(parent).response(Gtk.ResponseType.ACCEPT)
        moved = self.storage.location.folder()
        self.assertEqual(moved.parent, parent)
        self.assertEqual(self.controls.path.get_text(), str(moved))
        self.controls.export.clicked()
        chooser = self.dialog(Gtk.FileChooserDialog)
        self.assertEqual(chooser.get_current_name(), "pressure-lab-save.json")
        chooser.response(Gtk.ResponseType.CANCEL)
        self.controls.export.clicked()
        chooser = self.dialog(Gtk.FileChooserDialog)
        chooser.set_current_folder(str(self.root))
        chooser.set_current_name("manual.json")
        output = self.root / "manual.json"
        self.wait_for(lambda: chooser.get_filename() == str(output))
        chooser.response(Gtk.ResponseType.ACCEPT)
        self.wait_for(output.is_file)
        self.assertEqual(output.read_text(), save)
        self.assertEqual(self.storage.read("cache"), "preview")
        self.lib.open_buttons[self.key].clicked()
        self.wait_for(lambda: self.window.connected and not self.window.view.is_loading())
        self.wait_for(lambda: self.js("!busy && model().join()==='256,4096,355,135'") == "true")
        self.js("$('high').value='360'; $('high').oninput(); $('save').click(); 'ok'")
        self.wait_for(lambda: self.js("$('saveState').textContent.startsWith('Saved (')") == "true")
        self.assertIn('"high":360', (moved / "data").read_text())
        self.window.home()
        self.controls.reset.clicked()
        self.dialog().response(Gtk.ResponseType.ACCEPT)
        self.assertIn('"high":360', (self.storage.location.default / "data").read_text())
        self.assertEqual(output.read_text(), save)

    def test_running_job_and_missing_drive(self):
        self.storage.write("data", "value")
        self.window.jobs.active = self.key
        self.lib.refresh()
        for button in (self.controls.open, self.controls.change, self.controls.export):
            self.assertFalse(button.get_sensitive())
        self.window.jobs.active = None
        self.storage.move(self.root)
        folder = self.storage.location.folder()
        missing = self.root / "missing"
        folder.rename(missing)
        self.lib.refresh()
        self.assertFalse(self.lib.remove_buttons[self.key].get_sensitive())
        self.assertEqual(self.controls.path.get_text(), str(folder))
        missing.rename(folder)
        self.lib.refresh()
        self.assertTrue(self.controls.export.get_sensitive())
