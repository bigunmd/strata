"""Exercise the starter through the normal package loader and real WebKit."""
from browser.window import Browser
from host.packages import Store
from tests.browser_smoke import BrowserTestCase
from tests.test_sdk import sample


class Starter(BrowserTestCase):
    def test_square(self):
        work, _, app = sample(self)
        store = Store(work / "publisher")
        store.install(app, {})
        self.window = window = Browser(store)
        self.addCleanup(window.destroy)
        window.show_all()
        self.assertTrue(window.open_app("square-lab"))
        self.wait_for(lambda: self.js("document.getElementById('cpu')?.disabled") == "false")
        self.assertEqual(self.js("web.click(); result.value"), "144")
        self.js("cpu.click()")
        self.decide(expected=("cpu",))
        self.wait_for(lambda: "declined" in self.js("statusLine.textContent"))
        self.assertEqual(window.jobs.sequence, 0)
        self.js("Strata.run('square', '€'.repeat(342)).catch(e => window.err = e.code); 'sent'")
        self.wait_for(lambda: self.js("window.err") == "INPUT")
        self.js("Strata.put('data', '42').then(() => Strata.get('data')).then(v => window.saved = v); 'sent'")
        self.wait_for(lambda: self.js("window.saved") == "42")
        self.js("cpu.click()")
        self.decide("cpu", expected=("cpu",))
        self.wait_for(lambda: self.js("result.value") == "144")
        self.assertIn("Rattle", self.js("statusLine.textContent"))
        window.current.header.close.clicked()
        window.library.open_buttons["square-lab"].clicked()
        self.wait_for(lambda: self.js("document.getElementById('result')?.value") == "144")
        self.assertIn("Rattle", self.js("statusLine.textContent"))
        self.assertEqual(window.jobs.sequence, 1)
