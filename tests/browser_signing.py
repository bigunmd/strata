"""Real desktop consent for a local, offline signing transition."""
from browser.window import Browser, Gtk
from host.storage import Storage
from tests.browser_smoke import BrowserTestCase
from tests.profiles import isolated_profile
from tests.test_signing import dual_releases


class SigningBrowser(BrowserTestCase):
    def setUp(self):
        self.root, _ = isolated_profile(self)
        self.store, self.first, self.second = dual_releases(self.root)
        self.key = self.first.manifest["id"]
        self.store.install(self.first, {})
        self.path = self.root / "replacement.strata"
        self.path.write_bytes(self.second.raw)
        Storage(self.store.root, self.first).write("data", "23")
        self.store.grants.change(self.key, self.first.identity, self.store.instance(self.key), allow=["cpu"])
        self.window = Browser(self.store)
        self.addCleanup(self.window.destroy)
        self.window.show_all()

    def dialog(self):
        return next(w for w in Gtk.Window.list_toplevels()
                    if isinstance(w, Gtk.MessageDialog) and w.get_visible())

    def test_explicit_transition(self):
        library = self.window.library
        library.open_buttons[self.key].clicked()
        self.wait_for(lambda: self.window.connected)
        self.assertIn("cpu", self.window.access.granted)
        self.window.home()
        library.review(self.path)
        dialog = self.dialog()
        self.assertIn("Change signing keys", dialog.get_property("text"))
        self.assertIn("ML-DSA-65", dialog.get_property("secondary-text"))
        dialog.response(Gtk.ResponseType.CANCEL)
        self.assertEqual(self.store.get(self.key).identity, self.first.identity)
        self.assertEqual(len(self.window.tabs), 1)
        library.review(self.path)
        self.dialog().response(Gtk.ResponseType.ACCEPT)
        self.assertEqual(self.store.get(self.key).identity, self.second.identity)
        self.assertFalse(self.window.tabs)
        self.assertEqual(self.window.jobs.sequence, 0)
        library.open_buttons[self.key].clicked()
        self.wait_for(lambda: self.js("document.getElementById('cpu')?.disabled") == "false")
        self.assertFalse(self.window.access.granted)
        self.js("Strata.get('data').then(v=>window.dataValue=v); 'sent'")
        self.wait_for(lambda: self.js("window.dataValue") == "23")
        self.js("cpu.click()")
        self.decide("cpu", expected=("cpu",))
        self.wait_for(lambda: self.js("result.value") == "144")
        self.assertIn("Rattle", self.js("statusLine.textContent"))
