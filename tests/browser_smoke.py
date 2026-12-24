"""Exercise the real WebKit page, native prompts and Rattle processes."""
import time
import unittest
from unittest.mock import patch

from browser.window import Browser, GLib, Gtk, WebKit2
from tests.profiles import isolated_profile


class BrowserTestCase(unittest.TestCase):
    def wait_for(self, condition):
        deadline = time.monotonic() + 35
        context = GLib.MainContext.default()
        while not condition():
            context.iteration(False)
            if time.monotonic() >= deadline:
                self.fail("Timed out waiting for WebKit")
            if not context.pending():
                time.sleep(0.002)

    def decide(self, *allowed, tab=False, expected=("cpu", "gpu")):
        self.wait_for(lambda: self.window.prompt is not None)
        dialog = self.window.prompt
        self.assertEqual(set(dialog.options), set(expected))
        notice = dialog.get_property("secondary-text")
        self.assertIn("Linux sandbox", notice)
        self.assertIn("trusted apps only", notice)
        if "gpu" in expected:
            self.assertIn("shared host driver", notice)
            self.assertIn("without a GPU memory quota", notice)
        for cap, option in dialog.options.items():
            option.set_active(cap in allowed)
        dialog.response((dialog.TAB if tab else dialog.ONCE) if allowed else Gtk.ResponseType.CANCEL)

    def js(self, expression):
        replies = []

        def finished(view, result):
            replies.append(view.evaluate_javascript_finish(result).to_string())

        self.window.view.evaluate_javascript(expression, -1, None, None, None, finished)
        self.wait_for(lambda: replies)
        return replies[0]


class BrowserSmoke(BrowserTestCase):
    def submit(self, w, h, choice=None):
        self.js(f"cols.value='{w}'; rows.value='{h}'; preview(); button.click(); 'sent'")
        if choice is not None:
            self.decide(*choice, tab=True, expected=("cpu",))
        self.wait_for(lambda: self.js("result.dataset.state") in {"ok", "error"})
        return self.js("result.textContent")

    def test_local_app(self):
        isolated_profile(self)
        self.window = Browser()
        self.addCleanup(self.window.destroy)
        window = self.window
        self.assertEqual(window.get_title(), "Strata Browser")
        self.assertEqual(window.brand.get_accessible().get_name(), "Strata Browser")
        self.assertEqual(window.brand.get_pixbuf().get_width(), 28)
        self.assertEqual(sorted(icon.get_width() for icon in window.get_icon_list()), [16, 24, 32, 48, 64, 128, 256])
        window.open_app("pore-volume")
        loaded = []
        window.view.connect("load-changed", lambda _, state: loaded.append(state))
        window.show_all()
        self.wait_for(lambda: WebKit2.LoadEvent.FINISHED in loaded)
        self.assertEqual(window.address.get_text(), "strata://pore-volume")
        self.assertIn("denied", self.submit(4, 3, ()))
        self.assertEqual(self.submit(4, 3, ("cpu",)), "2058 L")
        self.assertIn("limit", self.submit(65, 64))
        self.assertIn("positive", self.submit(0, 1))
        with patch.object(window, "notice") as notice:
            window.address.set_text("https://example.invalid/")
            window.address.emit("activate")
            notice.assert_called_once()
            self.assertEqual(window.address.get_text(), "strata://pore-volume")
            self.assertEqual(window.view.get_uri(), "about:blank")
        window.address.emit("activate")
        self.assertFalse(window.access.tab)
