"""A single local tab. Only trusted, registered app UI gets a WebKit view."""
import json
from concurrent.futures import ThreadPoolExecutor

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("WebKit2", "4.1")
from gi.repository import Gdk, GLib, Gtk, WebKit2

from host.launcher import LaunchError, REGISTRY, launch, package


class Browser(Gtk.Window):
    def __init__(self):
        super().__init__(title="Strata Browser")
        self.set_default_size(1080, 770)
        self.set_size_request(750, 600)
        self.worker = ThreadPoolExecutor(max_workers=1)
        self.connect("destroy", self.close_worker)
        self.view = None
        self.busy = False

        style = Gtk.CssProvider()
        style.load_from_data(b"""
            #tabs {background: #dbe5eb; padding: 8px 14px 0;}
            #brand {color: #1c394b; font-weight: bold; padding: 0 14px 6px 4px;}
            #tab {background: white; color: #1c394b; border-radius: 10px 10px 0 0;
                  padding: 10px 28px; font-weight: bold;}
            #toolbar {background: white; padding: 8px 16px; color: #254153;}
            #toolbar entry {background: #eff4f6; color: #18394c; border: none;
                            border-radius: 20px; padding: 2px 14px;}
            #toolbar button {background: white; color: #254153; border: none; box-shadow: none;}
            #toolbar button:hover {background: #e8f0f4;}
            #toolbar switch:checked {background: #08796f;}
        """)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), style, 600)
        self.layout = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.add(self.layout)
        tabs = Gtk.Box(name="tabs", spacing=6)
        self.tab = Gtk.Label(name="tab")
        tabs.add(Gtk.Label(label="Strata", name="brand"))
        tabs.add(self.tab)
        self.layout.pack_start(tabs, False, False, 0)

        bar = Gtk.Box(name="toolbar", spacing=10)
        self.layout.pack_start(bar, False, False, 0)
        for icon, title, action in [
            ("go-home-symbolic", "Home", lambda _: self.open_app(REGISTRY["home"])),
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
        bar.add(Gtk.Label(label="CPU access"))
        bar.add(self.cpu)
        self.open_app(REGISTRY["home"])

    def close_worker(self, *_):
        self.view = None
        self.worker.shutdown(wait=False, cancel_futures=True)

    def navigate(self, entry):
        address = entry.get_text().strip()
        if address.startswith("strata://"):
            key = address.removeprefix("strata://").removesuffix("/")
            if key in REGISTRY["apps"]:
                self.open_app(key)
                return
        entry.set_text("strata://" + self.app_id)
        self.notice("Only registered strata:// apps can open in this tab.")

    def notice(self, message):
        dialog = Gtk.MessageDialog(transient_for=self, modal=True, message_type=Gtk.MessageType.INFO,
                                   buttons=Gtk.ButtonsType.CLOSE, text=message)
        dialog.connect("response", lambda widget, _: widget.destroy())
        dialog.show_all()

    def open_app(self, app_id):
        folder, manifest = package(app_id)
        html = (folder / "index.html").read_text(encoding="utf-8")
        if self.view is not None:
            self.view.destroy()
        self.app_id = app_id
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

    def request(self, manager, message, view):
        if view is not self.view or view.get_uri() != "about:blank":
            return
        value = message.get_js_value()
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
        view.evaluate_javascript(f"window.onStrataResult({json.dumps(data)})", -1, None, None, None)
