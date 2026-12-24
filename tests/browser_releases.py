"""Exercise the GTK review, signed update API and explicit browser handoff."""
from unittest.mock import patch

from browser.window import Browser, Gtk, WebKit2
from host import transport
from scripts.links import profile
from scripts.release_demo import BASE, FIRST, PUBLIC, FOLDER, serve
from tests.browser_smoke import BrowserTestCase
from tests.profiles import isolated_profile


class ReleaseBrowser(BrowserTestCase):
    def setUp(self):
        root, _ = isolated_profile(self)
        self.store = profile(root / "demo", PUBLIC)
        self.window = self.browser = Browser(self.store)
        self.addCleanup(self.window.destroy)
        self.window.show_all()
        self.key = "square-lab"
        self.downloads = []

    def offline(self):
        def download(url, limit):
            self.assertIn(url, (BASE + FIRST, BASE + "latest.strata"))
            self.downloads.append(url)
            return transport.Download((FOLDER / url.split("/")[-1]).read_bytes(), "TLSv1.3", transport.HYBRID)
        self.enterContext(patch.object(transport, "fetch", download))

    def dialog(self, prefix, accept=True):
        def visible():
            return next((item for item in Gtk.Window.list_toplevels()
                         if isinstance(item, Gtk.MessageDialog) and item.get_visible()
                         and item.get_property("text").startswith(prefix)), None)
        self.wait_for(visible)
        item = visible()
        details = item.get_property("secondary-text")
        item.response(Gtk.ResponseType.ACCEPT if accept else Gtk.ResponseType.CANCEL)
        return details

    def ready(self):
        self.wait_for(lambda: self.window.view is not None and self.js(
            "document.getElementById('version')?.textContent || ''").startswith("Version"))

    def install_link(self):
        self.browser.address.set_text(BASE + FIRST)
        self.browser.address.emit("activate")
        self.dialog("Install or update")
        text = self.dialog("Install Square Lab?")
        self.assertIn("TLSv1.3", text)
        self.assertIn("0.1.0", text)
        self.ready()

    def test_link_and_library(self):
        self.offline()
        self.browser.library.link_button.clicked()
        self.dialog("Install or update", False)
        self.assertFalse(self.downloads)
        self.install_link()
        self.browser.home()
        self.browser.library.update_buttons[self.key].clicked()
        self.dialog("Check for updates")
        self.assertIn("0.1.0 → 0.2.0", self.dialog("Update Square Lab?", False))
        self.assertEqual(self.store.get(self.key).manifest["version"], "0.1.0")
        self.assertEqual(len(self.browser.tabs), 1)

    def handoff(self, port=0):
        site = serve(self.browser, port)
        self.addCleanup(site.server_close)
        self.addCleanup(site.shutdown)
        self.page = self.window = Gtk.Window()
        self.page.view = WebKit2.WebView()
        self.page.add(self.page.view)
        self.addCleanup(self.page.destroy)
        self.page.show_all()
        self.page.view.load_uri(site.origin + "/square-lab")
        self.wait_for(lambda: self.js("document.querySelector('#action')?.textContent") == "Install in Strata")
        self.assertFalse(self.store.path(self.key).exists())
        self.js("document.querySelector('#action').click()")
        self.window = self.browser
        self.assertIn("TLSv1.3", self.dialog("Install Square Lab?"))
        self.ready()

    def upgrade(self):
        self.js("field.value = '23'; element('save').click()")
        self.wait_for(lambda: self.js("saved.textContent") == "Saved 23")
        self.js("element('update').click()")
        self.dialog("Check for updates", False)
        self.wait_for(lambda: self.js("element('release-status').textContent") == "Cancelled.")
        self.js("element('update').click()")
        self.dialog("Check for updates")
        self.wait_for(lambda: self.js("element('update').textContent") == "Review update")
        self.js("element('update').click()")
        self.dialog("Check for updates")
        self.assertIn("0.1.0 → 0.2.0", self.dialog("Update Square Lab?"))
        self.assertFalse(self.window.tabs)
        self.window.library.open_buttons[self.key].clicked()
        self.ready()
        self.wait_for(lambda: self.js("saved.textContent") == "Restored 23")
        self.assertEqual(self.js("web.click(); result.value"), "529")
        self.assertEqual(self.js("element('example').click(); web.click(); result.value"), "1764")
        self.js("element('update').click()")
        self.dialog("Check for updates")
        self.wait_for(lambda: self.js("element('release-status').textContent") == "Up to date.")
        self.assertFalse(self.window.access.granted)
        self.assertEqual(self.window.jobs.sequence, 0)
        self.js("cpu.click()")
        self.decide("cpu", expected=("cpu",))
        self.wait_for(lambda: self.js("result.value") == "1764")
        self.assertIn("Rattle", self.js("statusLine.textContent"))

    def test_handoff_and_update(self):
        self.offline()
        self.handoff()
        self.upgrade()
        self.assertEqual(self.downloads, [BASE + FIRST] + [BASE + "latest.strata"] * 3)

    def test_incompatible_update_and_recovery(self):
        from tests.test_recovery import releases

        work, _ = isolated_profile(self)
        self.store, first, second = releases(work)
        self.window.destroy()
        self.window = self.browser = Browser(self.store)
        self.addCleanup(self.window.destroy)
        self.window.show_all()
        library = self.window.library

        def open_version(version, saved=None):
            library.open_buttons[self.key].clicked()
            self.wait_for(lambda: self.js("document.getElementById('cpu')?.disabled") == "false")
            self.assertEqual(self.store.get(self.key).manifest["version"], version)
            if saved:
                self.wait_for(lambda: self.js("saved.textContent") == "Restored " + saved)
                self.assertEqual(self.js("field.value"), saved)

        def save(number):
            self.js(f"field.value = '{number}'; element('save').click()")
            self.wait_for(lambda: self.js("saved.textContent") == "Saved " + number)
            self.wait_for(lambda: not self.window.writes)
            self.window.home()

        open_version("0.1.0")
        save("23")
        library.releases.review(second, "Test release")
        self.assertIn("cannot read", self.dialog("Update Square Lab?", False))
        self.assertFalse(library.restore_buttons)
        self.assertEqual(self.store.get(self.key).identity, first.identity)
        library.releases.review(second, "Test release")
        self.dialog("Update Square Lab?")
        open_version("0.2.0")
        save("42")
        library.restore_buttons[self.key].clicked()
        self.dialog("Restore Square Lab?", False)
        self.assertEqual(len(self.window.tabs), 1)
        self.assertEqual(self.store.get(self.key).identity, second.identity)
        library.restore_buttons[self.key].clicked()
        self.dialog("Restore Square Lab?")
        self.assertFalse(self.window.tabs)
        open_version("0.1.0", "23")
        self.window.home()
        library.restore_buttons[self.key].clicked()
        self.dialog("Restore Square Lab?")
        open_version("0.2.0", "42")
        self.assertEqual(self.window.jobs.sequence, 0)
        self.window.home()
        library.remove_buttons[self.key].clicked()
        self.dialog("Remove Square Lab?")
        self.dialog("Delete the recovery copy", False)
        self.assertIn(self.key, library.restore_buttons)
        self.assertEqual(self.store.get(self.key).identity, second.identity)
