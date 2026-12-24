"""Exercise independent WebKit views and app-specific grants in native GTK."""
import json
from pathlib import Path

from browser.window import Browser, Gdk, Gtk
from host.jobs import fraction
from host.storage import Storage
from lab_fixture import lab_profile
from tests.browser_smoke import BrowserTestCase

LAB = "pressure-lab"
CPU = "$('row-single').querySelector('button').click(); 'ok'"
COMPARE = "$('compare').click(); 'ok'"


class Tabs(BrowserTestCase):
    def setUp(self):
        lab_profile(self)
        self.storage = Storage(self.store.root, self.app)
        self.storage.write("data", '{"version":1,"width":256,"steps":1024,"high":355,"low":125}')
        self.start()

    def start(self):
        self.window = Browser()
        self.addCleanup(self.window.destroy)
        self.window.show_all()

    def ready(self):
        self.wait_for(lambda: self.window.connected and not self.window.view.is_loading())
        self.wait_for(lambda: self.js("storageEnabled && !requests.size && !busy") == "true")

    def new(self, high=None):
        w = self.window
        w.strip.new.clicked()
        w.library.open_buttons[LAB].clicked()
        self.ready()
        self.assertEqual(self.js("model()[2]"), "355")
        if high:
            self.js(f"$('high').value='{high}'; $('high').oninput(); 'ok'")
        return w.current

    def keypress(self, key):
        event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        event.keyval = key
        event.state = Gdk.ModifierType.CONTROL_MASK
        self.assertTrue(self.window.emit("key-press-event", event))

    def test_three_copies_and_background_close(self):
        w = self.window
        a, b, c = [self.new(x) for x in (330, 365, 380)]
        self.assertEqual(len({a.view, b.view, c.view}), 3)
        original = a.view
        a.header.select.clicked()
        self.js(CPU)
        self.decide("cpu", tab=True, expected=("cpu",))
        self.ready()
        self.assertEqual(a.access.tab, {"cpu"})
        self.keypress(Gdk.KEY_Tab)
        self.assertIs(w.current, b)
        self.assertEqual(self.js("model()[2]"), "365")
        self.assertEqual(self.js("Object.keys(results).length"), "0")
        self.js(CPU)
        self.decide(expected=("cpu",))
        self.ready()
        self.assertFalse(b.access.granted or c.access.granted)
        c.header.close.clicked()
        self.assertEqual(w.tabs, [a, b])
        self.assertIs(w.current, b)
        self.keypress(Gdk.KEY_t)
        w.library.open_buttons["pore-volume"].clicked()
        self.wait_for(lambda: w.connected)
        self.assertEqual(len(w.tabs), 3)
        self.js("button.click(); 'sent'")
        self.decide(expected=("cpu",))
        w.current.header.close.clicked()
        self.assertIs(w.current, b)
        self.keypress(Gdk.KEY_w)
        self.assertIs(w.view, original)
        self.assertEqual(self.js("model()[2]"), "330")
        self.assertEqual(self.js("results.single.field.length"), "32768")
        a.header.close.clicked()
        self.assertFalse(w.tabs)
        self.assertTrue(w.library.get_visible())

    def test_owner_closes_in_background(self):
        w = self.window
        other, owner = self.new(365), self.new(375)
        self.js("$('width').value='1024'; $('steps').value='32768'; $('steps').oninput(); " + CPU)
        self.decide("cpu", tab=True, expected=("cpu",))
        self.wait_for(lambda: w.jobs.active and fraction(w.jobs.last))
        job = w.jobs.last
        other.header.select.clicked()
        self.js(CPU)
        self.ready()
        self.assertIn("current native task", self.js("$('status').textContent"))
        w.menu.set_active(True)
        w.tasks.button.clicked()
        self.wait_for(w.tasks.get_visible)
        w.tasks.close()
        self.wait_for(lambda: not w.tasks.get_visible())
        self.assertIs(w.jobs.last, job)
        self.assertTrue(w.jobs.active)
        owner.header.close.clicked()
        self.assertIs(w.current, other)
        w.tasks.button.clicked()
        w.tasks.back.clicked()
        self.wait_for(lambda: w.connected)
        self.wait_for(lambda: self.js("current?.id") == str(job["id"]))
        self.assertIsNot(w.current, other)
        self.assertFalse(w.access.granted)
        self.assertEqual(self.js("model()[2]"), "375")
        self.assertEqual(w.jobs.sequence, 1)
        recovered = w.current
        other.header.select.clicked()
        w.tasks.open()
        w.tasks.stop.clicked()
        self.wait_for(lambda: not w.jobs.active)
        self.assertEqual(self.js("model()[2]"), "365")
        self.assertEqual(self.js("Object.keys(results).length"), "0")
        w.tasks.back.clicked()
        self.assertIs(w.current, recovered)
        self.ready()
        self.assertEqual(self.js("results.single.cancelled"), "true")

    def test_remember_missing_only_restart_and_revoke(self):
        w = self.window
        a, b = self.new(), self.new()
        self.js(CPU)
        self.wait_for(lambda: w.prompt)
        self.assertEqual(set(w.prompt.options), {"cpu"})
        w.prompt.response(w.prompt.APP)
        self.ready()
        self.assertEqual(a.access.granted, {"cpu"})
        a.header.select.clicked()
        self.js(CPU)
        self.ready()
        self.assertEqual(w.jobs.sequence, 2)
        self.js(COMPARE)
        self.decide(expected=("gpu",))
        self.ready()
        self.assertEqual(w.jobs.sequence, 2)
        self.js(COMPARE)
        self.wait_for(lambda: w.prompt)
        self.assertEqual(set(w.prompt.options), {"gpu"})
        w.prompt.response(w.prompt.APP)
        self.ready()
        self.assertEqual(b.access.granted, {"cpu", "gpu"})
        w.destroy()
        self.start()
        w = self.window
        a, b = self.new(), self.new()
        self.assertEqual(w.jobs.sequence, 0)
        self.assertEqual(b.access.granted, {"cpu", "gpu"})
        self.js(CPU)
        self.ready()
        self.assertEqual(w.jobs.sequence, 1)
        w.apps.clicked()
        w.library.revoke_buttons[LAB, "cpu"].clicked()
        for tab in a, b:
            self.assertEqual(tab.access.granted, {"gpu"})
        self.assertEqual(self.store.grants.for_app(self.app, b.instance), {"gpu"})
        a.header.select.clicked()
        self.js(CPU)
        self.decide(expected=("cpu",))
        self.ready()
        w.home()
        w.library.remove_buttons[LAB].clicked()
        self.confirm()
        self.assertFalse(w.tabs)
        self.store.install(self.app, {})
        self.assertFalse(self.new().access.granted)

    def confirm(self):
        dialog = next(d for d in Gtk.Window.list_toplevels() if isinstance(d, Gtk.MessageDialog)
                      and d.get_transient_for() is self.window and d.get_visible())
        dialog.response(Gtk.ResponseType.ACCEPT)

    def test_import_closes_only_matching_copies(self):
        w = self.window
        a, b = self.new(370), self.new(395)
        w.open_app("pore-volume")
        pore = w.current
        w.home()
        source = Path(self.root) / "scenario.json"
        source.write_text(json.dumps(dict(version=1, width=256, steps=1024, high=390, low=120)))
        w.library.data_controls[LAB].review_import(source)
        self.confirm()
        self.assertEqual(w.tabs, [pore])
        self.assertIsNone(a.view)
        self.assertIsNone(b.view)
        w.library.open_buttons[LAB].clicked()
        self.ready()
        self.assertEqual(self.js("model()[2]"), "390")

    def test_overflow_keeps_active_close_visible(self):
        w = self.window
        w.resize(890, 760)
        for i in range(6):
            w.open_app("pore-volume")
            w.current.title_text = "A very long example application title for a narrow tab strip"
        w.select(w.tabs[-1])
        self.wait_for(lambda: w.strip.next.get_visible() and w.strip.offset.get_value() > 0)
        offset = w.strip.offset
        self.wait_for(lambda: offset.get_value() + offset.get_page_size() >= offset.get_upper() - 1)
        self.assertLess(w.tabs[-1].header.get_allocated_width(), 250)
        self.assertTrue(w.tabs[-1].header.close.get_mapped())
        w.tabs[0].header.select.clicked()
        self.wait_for(lambda: offset.get_value() < 1)
        self.assertIn("very long", w.current.header.select.get_tooltip_text())
        self.assertEqual(len(w.tabs), 6)
