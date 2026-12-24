"""Local-only consent in the real Strata library and Pressure Lab WebView."""
from browser.window import Browser, Gtk
from host.key_policy import trusted
from host.launcher import ROOT
from scripts.package import build
from tests.browser_smoke import BrowserTestCase
from tests.profiles import isolated_profile
from tests.test_signing import dual_releases, signer


class SourceConsent(BrowserTestCase):
    def setUp(self):
        self.root, self.store = isolated_profile(self)
        publisher, _, _ = dual_releases(self.root)
        self.public = self.root / "lab.strata.pub"
        self.public.write_bytes(trusted(publisher))
        self.path = self.root / "lab.strata"
        self.app = build(ROOT / "examples/pressure-lab", ROOT / "build", signer(self.root / "one"))
        self.path.write_bytes(self.app.raw)
        self.window = Browser(self.store)
        self.window.show_all()
        self.addCleanup(self.window.destroy)

    def dialog(self, kind=Gtk.MessageDialog):
        def current():
            return [w for w in Gtk.Window.list_toplevels() if isinstance(w, kind)
                    and w.get_visible() and w.get_transient_for() is self.window]
        self.wait_for(current)
        return current()[0]

    def test_local_consent(self):
        library = self.window.library
        library.review(self.path)
        prompt = self.dialog()
        self.assertIn("unknown publisher", prompt.get_property("text"))
        self.assertIn(self.app.publisher_id[:32], prompt.get_property("secondary-text"))
        self.assertFalse(prompt.get_widget_for_response(Gtk.ResponseType.ACCEPT).get_sensitive())
        prompt.response(Gtk.ResponseType.ACCEPT)
        self.assertFalse(self.store.path("pressure-lab").exists())
        prompt.response(Gtk.ResponseType.CANCEL)
        self.assertFalse(self.store.approval_path("pressure-lab").exists())

        manual = self.root / "publisher.pub"
        self.public.rename(manual)
        library.review(self.path)
        self.dialog().response(Gtk.ResponseType.ACCEPT)
        chooser = self.dialog(Gtk.FileChooserDialog)
        chooser.set_filename(str(manual))
        self.wait_for(lambda: chooser.get_filename() == str(manual))
        chooser.response(Gtk.ResponseType.ACCEPT)
        dialog = self.dialog()
        consent = next(c for c in dialog.get_message_area().get_children() if isinstance(c, Gtk.CheckButton))
        self.assertFalse(consent.get_active())
        consent.set_active(True)
        self.assertTrue(dialog.get_widget_for_response(Gtk.ResponseType.ACCEPT).get_sensitive())
        self.path.unlink()
        manual.unlink()
        dialog.response(Gtk.ResponseType.ACCEPT)
        self.assertEqual(self.window.jobs.sequence, 0)
        library.open_buttons["pressure-lab"].clicked()
        self.wait_for(lambda: self.window.connected and not self.window.view.is_loading())
        self.wait_for(lambda: self.js("!!results.web && !busy") == "true")
        self.assertFalse(self.window.access.granted)
        self.js("$('row-single').querySelector('button').click(); 'ok'")
        self.decide("cpu", expected=("cpu",))
        self.wait_for(lambda: self.js("!!results.single?.field && !busy") == "true")
        self.assertEqual(self.window.jobs.sequence, 1)
        self.assertFalse(self.store.trust.exists())
