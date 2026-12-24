"""A browser window owns live tabs, a library and one native worker."""
from concurrent.futures import ThreadPoolExecutor
from itertools import count

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, WebKit2

from host.jobs import Jobs, LIVE
from host.packages import Store
from host.launcher import LaunchError, REGISTRY, ROOT, package
from .library import Library, STYLE
from .strip import Strip, Header, icon_button, STYLE as STRIP_STYLE
from .tab import Tab
from .tasks import Tasks, STYLE as TASK_STYLE


class Browser(Gtk.Window):
    def __init__(self, store=None):
        super().__init__(title="Strata Browser")
        icon = str(ROOT / "assets/strata.svg")
        self.set_icon_list([GdkPixbuf.Pixbuf.new_from_file_at_scale(icon, n, n, True)
                            for n in (16, 24, 32, 48, 64, 128, 256)])
        self.set_default_size(1220, 900)
        self.set_size_request(750, 600)
        self.store = store or Store()
        self.jobs = Jobs(GLib.idle_add, self.notify_job, self.store)
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.connect("destroy", self.close_worker)
        self.connect("key-press-event", self.shortcut)
        self.current = self.previous = self.prompt = None
        self.tabs = []
        self.ids = count(1)
        self.writes = 0
        self.new_tab = False
        style = Gtk.CssProvider()
        style.load_from_data(STRIP_STYLE + STYLE + TASK_STYLE)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), style, 600)
        self.layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(self.layout)
        self.brand = Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(icon, 28, 28, True))
        self.brand.set_name("brand")
        self.brand.set_tooltip_text("Strata Browser")
        self.brand.get_accessible().set_name("Strata Browser")
        self.strip = Strip(self)
        self.layout.pack_start(self.strip, False, False, 0)
        bar = Gtk.Box(name="toolbar", spacing=10)
        self.layout.pack_start(bar, False, False, 0)
        bar.add(icon_button("view-refresh", "Reload", self.reload))
        self.address = Gtk.Entry()
        self.address.set_icon_from_icon_name(Gtk.EntryIconPosition.PRIMARY, "computer-symbolic")
        self.address.get_accessible().set_name("App address")
        self.address.connect("activate", self.navigate)
        bar.pack_start(self.address, True, True, 0)
        self.legacy = Gtk.Button(label="Native access…", no_show_all=True)
        self.legacy.connect("clicked", self.legacy_prompt)
        bar.add(self.legacy)
        self.menu = Gtk.MenuButton()
        self.menu.set_image(Gtk.Image.new_from_icon_name("open-menu-symbolic", Gtk.IconSize.BUTTON))
        self.menu.set_tooltip_text("Strata menu")
        self.menu.get_accessible().set_name("Strata menu")
        bar.add(self.menu)
        self.popover = Gtk.Popover.new(self.menu)
        self.popover.set_name("strata-popover")
        self.menu.set_popover(self.popover)
        items = Gtk.Box(name="app-menu", orientation=Gtk.Orientation.VERTICAL)
        self.popover.add(items)
        self.apps = Gtk.Button(label="App library")
        self.apps.connect("clicked", lambda _: self.home())
        self.tasks = Tasks(self)
        for item, symbol in [(self.apps, "view-grid"), (self.tasks.button, "view-list-bullet")]:
            item.set_image(Gtk.Image.new_from_icon_name(symbol + "-symbolic", Gtk.IconSize.MENU))
            item.set_always_show_image(True)
            item.set_alignment(0, 0.5)
            item.set_size_request(192, -1)
            item.connect("clicked", lambda _: self.popover.popdown())
            items.add(item)
        items.show_all()
        self.library = Library(self)
        self.library.set_no_show_all(True)
        self.layout.pack_start(self.library, True, True, 0)
        self.home()

    @property
    def view(self):
        return self.current.view if self.current else None

    @property
    def app_id(self):
        return self.current.app_id if self.current else "library"

    @property
    def access(self):
        return self.current.access if self.current else None

    @property
    def connected(self):
        return bool(self.current and self.current.connected)

    def matching(self, key):
        return [t for t in self.tabs if t.app_id == key]

    def shortcut(self, _, event):
        if not event.state & Gdk.ModifierType.CONTROL_MASK or self.prompt:
            return False
        key = Gdk.keyval_to_lower(event.keyval)
        if key == Gdk.KEY_t:
            self.home(new=True)
        elif key == Gdk.KEY_w:
            if self.current:
                self.close_tab(self.current)
            else:
                self.leave_library()
        elif key in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab) and self.tabs:
            step = -1 if event.state & Gdk.ModifierType.SHIFT_MASK else 1
            current = self.tabs.index(self.current) if self.current else (-1 if step == 1 else 0)
            self.select(self.tabs[(current + step) % len(self.tabs)])
        else:
            return False
        return True

    def select(self, tab):
        if tab not in self.tabs:
            return False
        if self.current:
            self.current.view.hide()
        self.library.hide()
        self.current = self.previous = tab
        self.strip.display(self.tabs, tab)
        self.legacy.set_visible(tab.protocol == 2 and not tab.access.actions)
        self.address.set_text("strata://" + tab.app_id)
        tab.view.show()
        tab.view.grab_focus()
        return True

    def home(self, new=False):
        if self.current:
            self.previous = self.current
            self.current.view.hide()
            self.current = None
        self.new_tab = new
        self.address.set_text("strata://library")
        self.legacy.hide()
        self.library.refresh()
        self.strip.display(self.tabs, None)
        self.library.show()

    def leave_library(self):
        if self.tabs:
            self.select(self.previous or self.tabs[-1])

    def close_tab(self, tab):
        index = self.tabs.index(tab)
        self.tabs.remove(tab)
        if self.previous is tab:
            self.previous = None
        tab.close()
        if self.current is tab:
            self.current = None
            if self.tabs:
                self.select(self.tabs[min(index, len(self.tabs) - 1)])
            else:
                self.home()
        elif not self.current:
            self.home(self.new_tab)
        else:
            self.strip.display(self.tabs, self.current)

    def forget(self, key):
        # Called from library management only. Close all copies of the affected app.
        for tab in self.matching(key):
            if self.previous is tab:
                self.previous = None
            self.tabs.remove(tab)
            tab.close()
        self.strip.display(self.tabs, self.current)
        self.jobs.forget(key)
        self.tasks.render()

    def close_worker(self, *_):
        for tab in self.tabs:
            tab.close()
        self.tabs.clear()
        self.current = self.previous = None
        self.tasks.dispose_timer()
        self.jobs.close()
        self.worker.shutdown(wait=False, cancel_futures=True)

    def reload(self):
        if not self.current:
            self.home(self.new_tab)
        else:
            self.open_app(self.app_id, replace=self.current, restore=self.current.job)

    def navigate(self, entry):
        address = entry.get_text().strip()
        if address.startswith("https://") and address.endswith(".strata"):
            entry.set_text("strata://" + self.app_id)
            self.library.releases.choose(address)
            return
        if address.startswith("strata://"):
            key = address.removeprefix("strata://").removesuffix("/")
            if key == "library":
                self.home()
                return
            if key in REGISTRY["apps"] or key in self.library.open_buttons:
                if key == self.app_id:
                    self.reload()
                else:
                    self.open_app(key)
                return
        entry.set_text("strata://" + self.app_id)
        self.notice("Use a registered strata:// app or an HTTPS link ending in .strata.")

    def notice(self, message):
        dialog = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.INFO,
                                   buttons=Gtk.ButtonsType.CLOSE, text=message)
        dialog.connect("response", lambda widget, _: widget.destroy())
        dialog.show_all()

    def legacy_prompt(self, *_):
        try:
            self.current.legacy_prompt()
        except (OSError, LaunchError, ValueError) as error:
            self.notice(str(error))

    def sync_grants(self, key, instance, saved):
        for tab in self.matching(key):
            if tab.instance == instance:
                tab.access.sync(saved)
                tab.permissions()

    def revoke(self, key, app, instance, cap):
        try:
            if app:
                self.store.grants.change(key, app.identity, instance, revoke={cap})
        except (OSError, LaunchError) as error:
            self.notice(f"Could not revoke saved access. {error}")
            return
        for tab in self.matching(key):
            tab.access.revoke(cap)
            tab.permissions()
        self.library.refresh()

    def owner_of(self, job):
        return next((t for t in self.matching(job["app"]) if t.job is job), None)

    def return_to_job(self, job):
        owner = self.owner_of(job)
        if owner:
            return self.select(owner)
        return self.open_app(job["app"], restore=job)

    def notify_job(self, app_id, data):
        state = data.get("state")
        self.tasks.render()
        owner = self.owner_of(self.jobs.latest[app_id])
        if owner and state == "stopping":
            owner.access.finish()
            if owner.protocol == 2 and not owner.access.actions:
                owner.access.tab.clear()
                owner.access.suspended = True
                owner.permissions()
        if self.library.get_visible() and state and (state == "starting" or state not in LIVE):
            self.library.refresh()
        if owner and owner.connected and owner.view:
            owner.reply(owner.view, data)

    def open_app(self, app_id, *, replace=None, restore=None):
        try:
            if app_id in REGISTRY["apps"]:
                folder, manifest = package(app_id)
                html = (folder / "index.html").read_text(encoding="utf-8")
                identity = instance = None
                saved = set()
            else:
                with self.store.use(app_id) as installed:
                    manifest = installed.manifest.copy()
                    if installed.local_trust:
                        manifest.pop('updates', None)
                    html = installed.html()
                    identity = installed.identity
                    instance = self.store.instance(app_id)
                    saved = self.store.grants.for_app(installed, instance)
            if restore and self.jobs.for_installation(app_id, identity, instance) is not restore:
                raise LaunchError("The original installation is no longer available.")
        except (LaunchError, OSError) as exc:
            self.notice(str(exc))
            return False
        tab = Tab(self, next(self.ids), app_id, manifest, identity, instance)
        tab.access.sync(saved)
        if restore:
            self.jobs.attach(app_id, tab.uid)
        index = len(self.tabs)
        if replace:
            index = self.tabs.index(replace)
            self.tabs.remove(replace)
            self.current = None
            replace.close()
        self.tabs.insert(index, tab)
        tab.header = Header(tab.title_text, lambda: self.select(tab), lambda: self.close_tab(tab))
        self.strip.row.add(tab.header)
        self.strip.row.reorder_child(tab.header, index)
        tab.header.show_all()
        tab.view.set_no_show_all(True)
        self.layout.pack_start(tab.view, True, True, 0)
        self.select(tab)
        tab.view.load_html(html, None)
        return True
