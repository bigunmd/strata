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
from host.access import Access
from .permissions import Prompt
from .tasks import Tasks, STATES, STYLE as TASK_STYLE
from host.jobs import Jobs, LIVE, fraction
from host.packages import Store
from .library import Library, STYLE
from host.launcher import LaunchError, REGISTRY, ROOT, package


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
        self.access = self.prompt = None
        self.writes = 0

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
        """ + STYLE + TASK_STYLE)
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
        self.tasks = Tasks(self)
        tabs.pack_end(self.tasks.button, False, False, 0)
        self.empty = Gtk.Button()
        self.empty.connect("clicked", lambda _: self.open_app(self.app_id))
        self.empty.set_no_show_all(True)
        self.layout.pack_start(tabs, False, False, 0)

        bar = Gtk.Box(name="toolbar", spacing=10)
        self.layout.pack_start(bar, False, False, 0)
        for icon, title, action in [
            ("go-home-symbolic", "Home", lambda _: self.home()),
            ("view-refresh-symbolic", "Reload", lambda _: self.home() if self.library.get_visible()
             else self.open_app(self.app_id)),
        ]:
            button = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
            button.set_tooltip_text(title)
            button.connect("clicked", action)
            bar.add(button)
        self.address = Gtk.Entry()
        self.address.set_icon_from_icon_name(Gtk.EntryIconPosition.PRIMARY, "computer-symbolic")
        self.address.connect("activate", self.navigate)
        bar.pack_start(self.address, True, True, 0)
        self.legacy = Gtk.Button(label="Native access…", no_show_all=True)
        self.legacy.connect("clicked", self.legacy_prompt)
        bar.add(self.legacy)
        self.layout.pack_start(self.tasks, False, False, 0)
        self.layout.pack_start(self.empty, True, True, 0)
        self.library = Library(self)
        self.library.set_no_show_all(True)
        self.layout.pack_start(self.library, True, True, 0)
        self.home()

    def discard(self):
        if self.prompt:
            self.prompt.destroy()
            self.prompt = None
        if self.view is not None:
            self.view.destroy()
            self.view = None
        self.access = None
        self.legacy.hide()
        self.connected = False

    def forget(self, key):
        if self.app_id == key:
            self.discard()
            self.app_id, self.identity = "library", None
        self.jobs.latest.pop(key, None)
        self.jobs.identities.pop(key, None)
        self.tasks.render()

    def home(self):
        if self.view is None:
            self.app_id, self.identity = "library", None
        else:
            self.view.hide()
        self.tab.set_text("App library")
        self.address.set_text("strata://library")
        self.close_tab.set_sensitive(False)
        self.legacy.hide()
        self.empty.hide()
        self.library.refresh()
        self.library.show()

    def close_worker(self, *_):
        self.discard()
        self.tasks.dispose_timer()
        self.jobs.close()
        self.worker.shutdown(wait=False, cancel_futures=True)

    def navigate(self, entry):
        address = entry.get_text().strip()
        if address.startswith("strata://"):
            key = address.removeprefix("strata://").removesuffix("/")
            if key == "library" or key in REGISTRY["apps"] or key in self.library.open_buttons:
                self.open_app(key)
                return
        entry.set_text("strata://library" if self.library.get_visible() else "strata://" + self.app_id)
        self.notice("Only registered strata:// apps can open in this tab.")

    def notice(self, message):
        dialog = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.INFO,
                                   buttons=Gtk.ButtonsType.CLOSE, text=message)
        dialog.connect("response", lambda widget, _: widget.destroy())
        dialog.show_all()

    def detach(self, *_):
        self.discard()
        self.tab.set_text("Tab closed")
        self.close_tab.set_sensitive(False)
        self.update_empty()
        self.empty.show()

    def update_empty(self):
        job = self.jobs.latest.get(self.app_id)
        status = ""
        if job:
            state = STATES[job["state"]]
            progress = fraction(job)
            if job["state"] == "running" and progress is not None:
                state += f" · {progress:.0%}"
            status = f"Native job #{job['id']} · {state}\n\n"
        self.empty.set_label(status + "Reopen " + self.title_text + "  →")

    def permissions(self):
        if self.view is not None and self.protocol == 2:
            self.reply(self.view, {"permissions": {c: c in self.access.tab for c in ("cpu", "gpu")}})
        if self.library.get_visible():
            self.library.refresh()

    def revoke(self, cap):
        self.access.revoke(cap)
        self.permissions()

    def ask(self, modes, callback, *, legacy=False):
        if self.prompt or self.library.get_visible():
            raise ValueError("Return to the app before requesting native access.")
        self.prompt = Prompt(self, modes, callback, legacy=legacy)
        self.prompt.show_all()

    def legacy_prompt(self, *_):
        def granted(selected, remember):
            if remember:
                self.access.tab.update(selected)
                self.permissions()
        self.ask(list(self.access.modes), granted, legacy=True)

    def authorize(self, view, message):
        if self.library.get_visible() or self.jobs.active:
            raise ValueError("Return to the app and wait for the current job.")
        modes, payload = message.get("modes"), message.get("input")
        access = self.access
        required = access.request(modes, payload)

        def approved(selected, remember):
            result = access.allow(modes, payload, selected, remember)
            self.permissions()
            self.reply(view, {"action": result})

        if required <= access.tab:
            approved(required, False)
        else:
            self.ask(modes, approved)

    def notify_job(self, app_id, data):
        state = data.get("state")
        self.tasks.render()
        same = app_id == self.app_id and self.jobs.identities.get(app_id) == self.identity
        if same and state == "stopping" and self.access:
            self.access.finish()
            if self.protocol == 2 and not self.access.actions:
                # Old pages queue raw mode requests, so retire their tab grants on Stop.
                self.access.tab.clear()
                self.permissions()
        if self.library.get_visible() and state and (state == "starting" or state not in LIVE):
            self.library.refresh()
        if same:
            if self.view is not None and self.connected:
                self.reply(self.view, data)
            elif self.empty.get_visible():
                self.update_empty()

    def bundled_ready(self, view, event):
        if view is self.view and event == WebKit2.LoadEvent.FINISHED:
            self.connected = True
            job = self.jobs.latest.get(self.app_id)
            if job:
                self.reply(view, job)

    def open_app(self, app_id):
        if app_id == "library":
            return self.home()
        try:
            if app_id in REGISTRY["apps"]:
                folder, manifest = package(app_id)
                html = (folder / "index.html").read_text(encoding="utf-8")
                identity = None
                instance = None
            else:
                installed = self.store.get(app_id)
                manifest = installed.manifest
                html = installed.html()
                identity = installed.identity
                instance = self.store.instance(app_id)
        except (LaunchError, OSError) as exc:
            self.notice(str(exc))
            return False
        resume = (self.library.get_visible() and self.view is not None and self.app_id == app_id
                  and self.identity == identity and self.instance == instance)
        self.library.hide()
        self.empty.hide()
        self.close_tab.set_sensitive(True)
        self.tab.set_text(manifest["title"])
        self.address.set_text("strata://" + app_id)
        if resume:
            self.view.show()
            self.legacy.set_visible(self.protocol == 2 and not self.access.actions)
            return True
        self.discard()
        self.access = Access(manifest)
        self.identity, self.instance = identity, instance
        self.app_id = app_id
        self.protocol = manifest["protocol"]
        self.title_text = manifest["title"]
        self.legacy.set_visible(self.protocol == 2 and not self.access.actions)
        manager = WebKit2.UserContentManager()
        view = WebKit2.WebView.new_with_user_content_manager(manager)
        self.view = view
        manager.connect("script-message-received::strata", self.request, view)
        manager.register_script_message_handler("strata")
        if self.protocol == 1:
            view.connect("load-changed", self.bundled_ready)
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
        writing = message.get("op") == "put"
        self.writes += int(writing)
        future = self.worker.submit(storage.handle, self.store, self.app_id, self.identity, message)
        future.add_done_callback(lambda done: GLib.idle_add(self.storage_reply, view, request_id, done, writing))

    def storage_reply(self, view, request_id, future, writing):
        self.writes -= int(writing)
        if writing and self.get_visible() and self.library.get_visible():
            self.library.refresh()
        if view is not self.view:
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
                if not self.connected and message.get("type") == "ready":
                    self.connected = True
                    self.permissions()
                    same = self.jobs.identities.get(self.app_id) == self.identity
                    self.reply(view, {"storageAPI": 1, "actionAPI": int(self.access.actions),
                                      "restore": self.jobs.latest.get(self.app_id) if same else None})
                    return
                if self.connected and message.get("type") == "storage":
                    self.storage_request(view, message)
                    return
                if not self.connected or self.prompt:
                    raise ValueError("Native access unavailable.")
                if message.get("type") == "finish":
                    if message.get("ticket") == self.access.ticket:
                        self.access.finish()
                        if self.library.get_visible():
                            self.library.refresh()
                    return
                if self.store.instance(self.app_id) != self.instance:
                    self.access.tab.clear()
                    self.access.finish()
                    raise ValueError("Package changed. Reopen the app.")
                if message.get("type") == "authorize":
                    self.authorize(view, message)
                    return
                mode, payload = message.get("mode"), message.get("input")
                if (message.get("type") != "run" or not isinstance(mode, str)
                        or not isinstance(payload, str) or len(payload.encode()) > 1024):
                    raise ValueError("Invalid request.")
                capability = self.access.consume(mode, payload, message.get("ticket"))
                self.jobs.start(self.app_id, mode, payload, capability == "cpu", capability == "gpu",
                                self.identity, title=self.title_text, label=self.access.labels[mode])
            except (ValueError, OSError) as error:
                reason = str(error) if isinstance(error, ValueError) else "Package unavailable."
                if isinstance(message, dict) and message.get("type") == "authorize":
                    self.reply(view, {"action": {"error": reason}})
                else:
                    self.reply(view, {"error": reason})
            return
        if self.jobs.active or not value.is_string():
            self.reply(view, {"error": "Invalid request or a task is still running."})
            return
        payload = value.to_string()

        def calculate(selected, remember):
            if remember:
                self.access.tab.update(selected)
            if "cpu" not in selected:
                self.reply(view, {"error": "CPU access denied."})
                return
            try:
                self.jobs.start(self.app_id, None, payload, True, False, None,
                                title=self.title_text, label="Calculation")
            except ValueError as error:
                self.reply(view, {"error": str(error)})

        if "cpu" in self.access.tab:
            calculate({"cpu"}, False)
        elif not self.prompt and not self.library.get_visible():
            self.ask(["calculate"], calculate)

    @staticmethod
    def reply(view, data):
        view.evaluate_javascript(f"window.onStrataResult?.({json.dumps(data)})", -1, None, None, None)
