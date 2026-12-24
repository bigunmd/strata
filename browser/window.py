"""A single local tab. Only trusted, registered app UI gets a WebKit view."""
import json
from concurrent.futures import ThreadPoolExecutor

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, WebKit2

from host import storage
from host.jobs import Jobs
from host.packages import Store
from .library import Library, STYLE
from host.launcher import LaunchError, REGISTRY, ROOT, launch, package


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
        self.connected = False
        self.view = None
        self.busy = False

        style = Gtk.CssProvider()
        style.load_from_data(b"""
            #tabs {background: #dbe5eb; padding: 8px 14px 0;}
            #brand {padding: 0 10px 7px 2px;}
            #tab {background: white; color: #1c394b; border-radius: 10px 10px 0 0;
                  padding: 10px 28px; font-weight: bold;}
            #toolbar {background: white; padding: 8px 16px; color: #254153;}
            #toolbar entry {background: #eff4f6; color: #18394c; border: none;
                            border-radius: 20px; padding: 2px 14px;}
            #toolbar button {background: white; color: #254153; border: none; box-shadow: none;}
            #toolbar button:hover {background: #e8f0f4;}
            #toolbar switch:checked {background: #08796f;}
        """ + STYLE)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), style, 600)
        self.layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(self.layout)
        tabs = Gtk.Box(name="tabs", spacing=6)
        self.tab = Gtk.Label(name="tab")
        self.brand = Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_scale(icon, 28, 28, True))
        self.brand.set_name("brand")
        self.brand.set_tooltip_text("Strata Browser")
        self.brand.get_accessible().set_name("Strata Browser")
        tabs.add(self.brand)
        tabs.add(self.tab)
        self.close_tab = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        self.close_tab.set_relief(Gtk.ReliefStyle.NONE)
        self.close_tab.set_tooltip_text("Close tab and keep native job")
        self.close_tab.connect("clicked", self.detach)
        tabs.add(self.close_tab)
        self.apps = Gtk.Button(label="App library", relief=Gtk.ReliefStyle.NONE)
        self.apps.connect("clicked", lambda _: self.home())
        tabs.pack_end(self.apps, False, False, 0)
        self.empty = Gtk.Button()
        self.empty.connect("clicked", lambda _: self.open_app(self.app_id))
        self.empty.set_no_show_all(True)
        self.layout.pack_start(tabs, False, False, 0)

        bar = Gtk.Box(name="toolbar", spacing=10)
        self.layout.pack_start(bar, False, False, 0)
        for icon, title, action in [
            ("go-home-symbolic", "Home", lambda _: self.home()),
            ("view-refresh-symbolic", "Reload", lambda _: self.open_app(self.app_id)),
        ]:
            button = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
            button.set_tooltip_text(title)
            button.connect("clicked", action)
            bar.add(button)
        self.address = Gtk.Entry()
        self.address.set_icon_from_icon_name(Gtk.EntryIconPosition.PRIMARY, "computer-symbolic")
        self.address.connect("activate", self.navigate)
        bar.pack_start(self.address, True, True, 0)
        self.cpu = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.cpu.set_tooltip_text("Allow CPU execution for this local tab")
        bar.add(Gtk.Label(label="Native CPU"))
        bar.add(self.cpu)
        self.gpu = Gtk.Switch(valign=Gtk.Align.CENTER)
        self.gpu.set_tooltip_text("Allow GPU execution for this local tab")
        bar.add(Gtk.Label(label="Native GPU"))
        bar.add(self.gpu)
        for switch in (self.cpu, self.gpu):
            switch.connect("notify::active", self.permissions)
        self.layout.pack_start(self.empty, True, True, 0)
        self.library = Library(self)
        self.library.set_no_show_all(True)
        self.layout.pack_start(self.library, True, True, 0)
        self.home()

    def home(self):
        if self.view is not None:
            self.view.destroy()
            self.view = None
        self.app_id = "library"
        self.identity = None
        self.connected = False
        self.tab.set_text("App library")
        self.address.set_text("strata://library")
        self.close_tab.set_sensitive(False)
        self.empty.hide()
        for switch in (self.cpu, self.gpu):
            switch.set_active(False)
            switch.set_sensitive(False)
        self.library.refresh()
        self.library.show()

    def close_worker(self, *_):
        self.view = None
        self.jobs.close()
        self.worker.shutdown(wait=False, cancel_futures=True)

    def navigate(self, entry):
        address = entry.get_text().strip()
        if address.startswith("strata://"):
            key = address.removeprefix("strata://").removesuffix("/")
            if key == "library" or key in REGISTRY["apps"] or key in self.library.open_buttons:
                self.open_app(key)
                return
        entry.set_text("strata://" + self.app_id)
        self.notice("Only registered strata:// apps can open in this tab.")

    def notice(self, message):
        dialog = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.INFO,
                                   buttons=Gtk.ButtonsType.CLOSE, text=message)
        dialog.connect("response", lambda widget, _: widget.destroy())
        dialog.show_all()

    def detach(self, *_):
        if self.view is not None:
            self.view.destroy()
            self.view = None
        self.cpu.set_active(False)
        self.gpu.set_active(False)
        self.cpu.set_sensitive(False)
        self.gpu.set_sensitive(False)
        self.tab.set_text("Tab closed")
        self.close_tab.set_sensitive(False)
        self.update_empty()
        self.empty.show()

    def update_empty(self):
        job = self.jobs.latest.get(self.app_id)
        status = ""
        if job:
            done = job["state"] == "done"
            fraction = max((e.get("fraction", 0) for e in job["events"]), default=0)
            state = "Finished" if done else f"Running · {fraction:.0%}"
            status = f"Native job #{job['id']} · {state}\n\n"
        self.empty.set_label(status + "Reopen " + self.title_text + "  →")

    def permissions(self, *_):
        if self.view is not None and self.protocol == 2:
            self.reply(self.view, {"permissions": {"cpu": self.cpu.get_active(), "gpu": self.gpu.get_active()}})

    def notify_job(self, app_id, data):
        if self.app_id == "library" and data.get("state") == "done":
            self.library.refresh()
        if app_id == self.app_id and self.jobs.identities.get(app_id) == self.identity:
            if self.view is not None and self.connected:
                self.reply(self.view, data)
            elif self.empty.get_visible():
                self.update_empty()

    def open_app(self, app_id):
        if app_id == "library":
            return self.home()
        try:
            if app_id in REGISTRY["apps"]:
                folder, manifest = package(app_id)
                html = (folder / "index.html").read_text(encoding="utf-8")
                identity = None
                capabilities = {manifest["requires"]}
            else:
                installed = self.store.get(app_id)
                manifest = installed.manifest
                html = installed.html()
                identity = installed.identity
                capabilities = {entry["requires"] for entry in manifest["modes"].values()}
        except (LaunchError, OSError) as exc:
            self.notice(str(exc))
            return False
        self.library.hide()
        self.identity = identity
        if self.view is not None:
            self.view.destroy()
            self.view = None
        self.empty.hide()
        self.connected = False
        self.app_id = app_id
        self.protocol = manifest["protocol"]
        self.title_text = manifest["title"]
        self.close_tab.set_sensitive(True)
        self.cpu.set_sensitive("cpu" in capabilities)
        self.gpu.set_sensitive("gpu" in capabilities)
        self.gpu.set_active(False)
        self.tab.set_text(manifest["title"])
        self.cpu.set_active(False)
        self.address.set_text("strata://" + app_id)
        manager = WebKit2.UserContentManager()
        view = WebKit2.WebView.new_with_user_content_manager(manager)
        self.view = view
        manager.connect("script-message-received::strata", self.request, view)
        manager.register_script_message_handler("strata")
        view.connect("decide-policy", self.policy)
        view.connect("permission-request", self.deny_permission)
        view.connect("context-menu", lambda *_: True)
        self.layout.pack_start(view, True, True, 0)
        view.show()
        view.load_html(html, None)
        return True

    @staticmethod
    def policy(view, decision, kind):
        if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
            if decision.get_navigation_action().get_request().get_uri() == "about:blank":
                return False
        elif kind == WebKit2.PolicyDecisionType.RESPONSE:
            if decision.get_request().get_uri() == "about:blank":
                return False
        decision.ignore()
        return True

    @staticmethod
    def deny_permission(view, request):
        request.deny()
        return True

    def storage_request(self, view, message):
        request_id = message.get("id")
        if type(request_id) is not int or not 0 < request_id < 2**31:
            raise ValueError("Invalid storage request ID.")
        future = self.worker.submit(storage.handle, self.store, self.app_id, self.identity, message)
        future.add_done_callback(lambda done: GLib.idle_add(self.storage_reply, view, request_id, done))

    def storage_reply(self, view, request_id, future):
        if view is not self.view:
            if self.get_visible() and self.app_id == "library" and not future.cancelled():
                self.library.refresh()
            return
        reply = {"id": request_id}
        try:
            reply["value"] = future.result()
        except LaunchError as error:
            reply["error"] = str(error)
        except (OSError, UnicodeError):
            reply["error"] = "Could not read or write local storage."
        self.reply(view, {"storage": reply})

    def request(self, manager, message, view):
        if view is not self.view or view.get_uri() != "about:blank":
            return
        value = message.get_js_value()
        if self.protocol == 2:
            try:
                message = json.loads(value.to_string())
                if not isinstance(message, dict):
                    raise ValueError("Invalid message.")
                if message.get("type") == "ready":
                    self.connected = True
                    self.permissions()
                    same = self.jobs.identities.get(self.app_id) == self.identity
                    self.reply(view, {"storageAPI": 1,
                                      "restore": self.jobs.latest.get(self.app_id) if same else None})
                    return
                if self.connected and message.get("type") == "storage":
                    self.storage_request(view, message)
                    return
                mode, payload = message.get("mode"), message.get("input")
                if (message.get("type") != "run" or not isinstance(mode, str)
                        or not isinstance(payload, str) or len(payload.encode()) > 1024):
                    raise ValueError("Invalid request.")
                self.jobs.start(self.app_id, mode, payload, self.cpu.get_active(),
                                self.gpu.get_active(), self.identity)
            except ValueError as error:
                self.reply(view, {"error": str(error)})
            return
        if self.busy or not value.is_string():
            self.reply(view, {"error": "Invalid request or a task is still running."})
            return
        # The page supplies data only. The native toolbar controls the CPU grant.
        self.busy = True
        job = self.worker.submit(launch, self.app_id, value.to_string().encode(), self.cpu.get_active())
        job.add_done_callback(lambda done: GLib.idle_add(self.finish, view, done))

    def finish(self, view, job):
        self.busy = False
        if view is not self.view:
            return
        try:
            result = job.result()
            data = {"code": result.returncode, "output": result.stdout.decode(errors="replace")}
        except LaunchError as error:
            data = {"error": str(error)}
        self.reply(view, data)

    @staticmethod
    def reply(view, data):
        view.evaluate_javascript(f"window.onStrataResult?.({json.dumps(data)})", -1, None, None, None)
