"""Only native GTK widgets can issue or revoke native grants."""
from gi.repository import Gtk


def describe(access, requested=None):
    modes = requested or access.modes
    groups = {}
    for name in modes:
        groups.setdefault(access.modes[name], []).append(access.labels[name])
    return {cap: f"Native {cap.upper()}  ·  {', '.join(labels)}" for cap, labels in groups.items()}


def isolation_notice(gpu):
    text = ("Use trusted apps only. The Linux sandbox limits CPU and memory, "
            "blocks network access and hides your files.")
    if gpu:
        text += ("\nGPU access is limited to reviewed modules. They use the shared host "
                 "driver without a GPU memory quota. Choose CPU or Web to avoid device access.")
    return text


class Prompt(Gtk.MessageDialog):
    ONCE = 1
    TAB = 2
    APP = 3
    EXISTING = 4

    def __init__(self, tab, modes, callback, *, legacy=False):
        comparison = len(modes) > 1 and not legacy
        title = f"Allow native execution for {tab.title_text}?"
        if legacy:
            purpose = "This older app needs tab access to enable its native controls."
        elif comparison:
            purpose = "Choose native modes for this comparison. Web runs without permission."
        else:
            purpose = "Run this calculation in a separate native process."
        known = tab.access.granted & {tab.access.modes[m] for m in modes}
        if known:
            purpose += "\nAlready allowed: " + ", ".join(sorted(c.upper() for c in known)) + "."
        super().__init__(transient_for=tab.window, modal=True, destroy_with_parent=True,
                         message_type=Gtk.MessageType.QUESTION, text=title,
                         secondary_text=purpose + "\n\n" + isolation_notice(
                             any(tab.access.modes[mode] == "gpu" for mode in modes)))
        self.set_name("consent")
        self.set_title("Strata Browser · Native access")
        self.owner = tab
        self.view = tab.view
        self.callback = callback
        self.access = tab.access
        self.options = {}
        area = self.get_message_area()
        self.add_button("Web only" if comparison else "Cancel", Gtk.ResponseType.CANCEL)
        if comparison and known:
            self.add_button("Use existing only", self.EXISTING)
        if not legacy:
            self.add_button("Allow once", self.ONCE)
        self.add_button("Allow until tab closes", self.TAB)
        if tab.instance:
            self.add_button("Remember for this app", self.APP)
            hint = ("Remember for this app allows the selected modes in every tab, even after restart, "
                    "until you revoke access in App library or replace this installation.")
        else:
            hint = "This bundled example has no signed package. Access lasts at most until this tab closes."
        self.set_default_response(Gtk.ResponseType.CANCEL)
        for cap, line in describe(self.access, modes).items():
            if cap in known:
                continue
            option = Gtk.CheckButton(label=line)
            option.get_child().set_line_wrap(True)
            option.get_child().set_max_width_chars(60)
            option.set_active(True)
            option.connect("toggled", self.changed)
            area.add(option)
            self.options[cap] = option
        area.add(Gtk.Label(label=hint, xalign=0, wrap=True, max_width_chars=58))
        self.connect("response", self.respond)

    def changed(self, *_):
        selected = any(option.get_active() for option in self.options.values())
        for action in (self.ONCE, self.TAB, self.APP):
            self.set_response_sensitive(action, selected)

    def respond(self, _, response):
        selected = set()
        if response in (self.ONCE, self.TAB, self.APP):
            selected = {c for c, widget in self.options.items() if widget.get_active()}
        self.owner.window.prompt = None
        self.destroy()
        if self.view is self.owner.view and self.access is self.owner.access:
            self.callback(selected, response)
