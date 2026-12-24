"""Exercise a real, unprivileged HTTP page and the native Strata dialog."""
from unittest.mock import patch

from browser.links import Presenter
from browser.window import Gtk, WebKit2
from host.launcher import ROOT
from host.links import Link
from host.site import Site
from lab_fixture import lab_profile
from scripts.links import profile
from tests.browser_smoke import BrowserTestCase


class LinkBrowser(BrowserTestCase):
    def setUp(self):
        lab_profile(self, install=False)
        self.store = profile(self.root / "links", self.store.trust.read_bytes())
        self.presenter = Presenter("Test library")
        self.link = Link(self.store, self.app, self.presenter)
        self.site = Site(0, ROOT / "examples/pressure-lab/site", self.app, self.link, "Test library")
        self.addCleanup(self.site.server_close)
        self.site.start()
        self.addCleanup(self.site.shutdown)
        self.addCleanup(self.close_app)
        self.page = Gtk.Window()
        self.page.set_default_size(1240, 800)
        self.page.view = WebKit2.WebView()
        self.page.add(self.page.view)
        self.addCleanup(self.page.destroy)
        self.page.show_all()
        self.page.view.load_uri(self.site.origin + "/pressure-lab")
        self.await_button("Install in Strata")

    def close_app(self):
        if self.presenter.window:
            self.presenter.window.destroy()

    def await_button(self, caption):
        self.window = self.page
        self.wait_for(lambda: not self.page.view.is_loading() and
                      self.js("document.querySelector('#action:not(:disabled) span')?.textContent") == caption)

    def click(self):
        self.window = self.page
        self.js("document.getElementById('action').click(); 'ok'")

    def review(self):
        self.click()

        def visible():
            return [w for w in Gtk.Window.list_toplevels() if isinstance(w, Gtk.MessageDialog)
                    and w.get_visible() and w.get_transient_for() is self.presenter.window]

        self.wait_for(visible)
        dialog = visible()[0]
        self.assertEqual(dialog.get_property("text"), "Install Pressure Lab?")
        self.assertIn(self.site.origin, dialog.get_property("secondary-text"))
        return dialog

    def ready(self):
        self.wait_for(lambda: self.presenter.window and self.presenter.window.connected)
        self.window = self.presenter.window
        self.assertFalse(self.window.cpu.get_active() or self.window.gpu.get_active())
        self.wait_for(lambda: self.js("!!results.web && !busy") == "true")
        self.assertEqual(self.window.jobs.sequence, 0)

    def test_install_cancel_open(self):
        self.assertEqual(self.js("""(() => {
            const logo = document.querySelector('header img');
            return logo.complete && logo.naturalWidth > 0 && logo.width === 34 && logo.height === 34;
        })()"""), "true")
        self.assertEqual(self.js("document.querySelector('link[rel=icon]').getAttribute('href')"), "/favicon.ico")
        self.assertIsNone(self.presenter.window)
        self.assertFalse(self.store.apps.exists())
        self.review().response(Gtk.ResponseType.CANCEL)
        self.wait_for(lambda: "cancelled" in self.js("document.querySelector('#message').textContent"))
        self.assertFalse(self.store.apps.exists())
        self.review().response(Gtk.ResponseType.ACCEPT)
        self.ready()
        self.assertEqual(self.store.get("pressure-lab").identity, self.app.identity)
        self.window.cpu.set_active(True)
        self.wait_for(lambda: self.js("!!grants.cpu") == "true")
        self.js("$('row-single').querySelector('button').click(); 'ok'")
        self.wait_for(lambda: self.js("!!results.single?.field && !busy") == "true")
        self.close_app()
        self.await_button("Open in Strata")
        with patch.object(self.link, "download", wraps=self.link.download) as download:
            self.click()
            self.ready()
            download.assert_not_called()
        self.assertEqual(self.link.status()["state"], "opened")
