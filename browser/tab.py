"""A WebKit instance owns its action tickets, callbacks and temporary grants."""
import json

from gi.repository import GLib, WebKit2

from host import storage
from host.access import Access
from host.targets import LaunchError
from .permissions import Prompt


class Tab:
    def __init__(self, window, uid, key, manifest, identity, instance):
        self.window = window
        self.uid = uid
        self.app_id = key
        self.title_text = manifest["title"]
        self.identity = identity
        self.instance = instance
        self.access = Access(manifest)
        self.protocol = manifest["protocol"]
        self.updates = "updates" in manifest
        self.version = manifest.get("version")
        self.connected = False
        self.jobs = window.jobs
        self.store = window.store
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

    @property
    def job(self):
        return self.jobs.for_tab(self.app_id, self.uid)

    def close(self):
        view, self.view = self.view, None
        if self.window.prompt and self.window.prompt.owner is self:
            self.window.prompt.destroy()
            self.window.prompt = None
        self.access.finish()
        view.destroy()
        self.header.destroy()

    def permissions(self):
        if self.connected and self.protocol == 2:
            self.reply(self.view, {"permissions": {c: c in self.access.granted for c in ("cpu", "gpu")}})

    def refresh_access(self):
        if not self.instance:
            return
        with self.store.use(self.app_id) as app:
            if app.identity != self.identity or self.store.instance(self.app_id) != self.instance:
                self.access.tab.clear()
                self.access.finish()
                self.access.sync(set())
                raise LaunchError("Installation changed. Reopen the app.")
            self.access.sync(self.store.grants.for_app(app, self.instance))

    def ask(self, modes, callback, *, legacy=False):
        window = self.window
        if window.prompt or window.current is not self:
            raise ValueError("Return to the app before requesting native access.")

        def respond(selected, scope):
            try:
                if window.current is not self:
                    raise LaunchError("The requesting tab is no longer selected.")
                self.refresh_access()
                if scope == Prompt.APP and self.instance and selected:
                    saved = self.store.grants.change(self.app_id, self.identity, self.instance, allow=selected)
                    window.sync_grants(self.app_id, self.instance, saved)
                elif scope == Prompt.TAB:
                    self.access.tab.update(selected)
                if scope in (Prompt.APP, Prompt.TAB, Prompt.ONCE, Prompt.EXISTING):
                    selected |= self.access.granted
                self.permissions()
                callback(selected)
            except (LaunchError, OSError, ValueError) as error:
                callback(set())
                window.notice(str(error))

        window.prompt = Prompt(self, modes, respond, legacy=legacy)
        window.prompt.show_all()

    def legacy_prompt(self):
        self.access.suspended = False
        self.refresh_access()
        self.permissions()
        modes = list(self.access.modes)
        if set(self.access.modes.values()) <= self.access.granted:
            self.window.notice("Native access is enabled. Manage it in App library.")
        else:
            self.ask(modes, lambda _: None, legacy=True)

    def authorize(self, view, message):
        if self.window.current is not self or self.jobs.active:
            raise ValueError("Select this tab and wait for the current native task.")
        modes, payload = message.get("modes"), message.get("input")
        required = self.access.request(modes, payload)

        def approved(selected):
            result = self.access.allow(modes, payload, selected, False)
            self.reply(view, {"action": result})

        if required <= self.access.granted:
            approved(required)
        else:
            self.ask(modes, approved)

    def bundled_ready(self, view, event):
        if view is self.view and event == WebKit2.LoadEvent.FINISHED:
            self.connected = True
            if self.job:
                self.reply(view, self.job)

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
        self.window.writes += int(writing)
        future = self.window.worker.submit(storage.handle, self.store, self.app_id, self.identity,
                                           message, self.instance)
        future.add_done_callback(lambda done: GLib.idle_add(self.storage_reply, view, request_id, done, writing))

    def storage_reply(self, view, request_id, future, writing):
        self.window.writes -= int(writing)
        if writing and self.window.get_visible() and self.window.library.get_visible():
            self.window.library.refresh()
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
                    self.reply(view, {"storageAPI": 1, "actionAPI": int(self.access.actions),
                                      "updateAPI": int(self.updates), "version": self.version,
                                      "restore": self.job})
                    return
                if self.connected and message.get("type") == "updates":
                    try:
                        if (not self.updates or self.window.current is not self or self.window.prompt
                                or set(message) != {"type", "action"} or message["action"] not in ("check", "review")):
                            raise LaunchError("No update request available for this tab.")
                        self.refresh_access()
                        app = self.store.get(self.app_id)
                        if app.identity != self.identity:
                            raise LaunchError("Installation changed. Reopen this app.")
                        self.window.library.releases.check(app, self, message["action"])
                    except (OSError, LaunchError) as exc:
                        self.reply(view, {"update": {"error": str(exc)}})
                    return
                if self.connected and message.get("type") == "storage":
                    self.storage_request(view, message)
                    return
                if not self.connected or self.window.prompt:
                    raise ValueError("Native access unavailable.")
                if message.get("type") == "finish":
                    if message.get("ticket") == self.access.ticket:
                        self.access.finish()
                        if self.window.library.get_visible():
                            self.window.library.refresh()
                    return
                self.refresh_access()
                if message.get("type") == "authorize":
                    self.authorize(view, message)
                    return
                mode, payload = message.get("mode"), message.get("input")
                if (message.get("type") != "run" or not isinstance(mode, str)
                        or not isinstance(payload, str) or len(payload.encode()) > 1024):
                    raise ValueError("Invalid request.")
                capability = self.access.consume(mode, payload, message.get("ticket"))
                self.jobs.start(self.app_id, mode, payload, capability == "cpu", capability == "gpu",
                                self.identity, title=self.title_text, label=self.access.labels[mode],
                                owner=self.uid, instance=self.instance)
            except (ValueError, OSError, LaunchError) as error:
                reason = str(error) if not isinstance(error, OSError) else "Package unavailable."
                if isinstance(message, dict) and message.get("type") == "authorize":
                    self.reply(view, {"action": {"error": reason}})
                else:
                    self.reply(view, {"error": reason})
            return
        if self.jobs.active or not value.is_string():
            self.reply(view, {"error": "Invalid request or a task is still running."})
            return
        payload = value.to_string()

        def calculate(selected):
            if "cpu" not in selected:
                self.reply(view, {"error": "CPU access denied."})
                return
            try:
                self.jobs.start(self.app_id, None, payload, True, False, None,
                                title=self.title_text, label="Calculation", owner=self.uid)
            except ValueError as error:
                self.reply(view, {"error": str(error)})

        if "cpu" in self.access.tab:
            calculate({"cpu"})
        elif not self.window.prompt and self.window.current is self:
            self.ask(["calculate"], calculate)
        else:
            calculate(set())

    @staticmethod
    def reply(view, data):
        view.evaluate_javascript(f"window.onStrataResult?.({json.dumps(data)})", -1, None, None, None)
