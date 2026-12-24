"""Only native GTK widgets can issue or revoke tab and single-action grants."""
from gi.repository import Gtk


def describe(access, requested=None):
    modes = requested or access.modes
    groups = {}
    for name in modes:
        groups.setdefault(access.modes[name], []).append(access.labels[name])
    return {cap: f"Native {cap.upper()}  ·  {', '.join(labels)}" for cap, labels in groups.items()}


class Prompt(Gtk.MessageDialog):
    ONCE = 1
    TAB = 2

    def __init__(self, window, modes, callback, *, legacy=False):
        comparison = len(modes) > 1 and not legacy
        title = f"Allow native execution for {window.title_text}?"
        if legacy:
            purpose = "This older app needs tab access to enable its native controls."
        elif comparison:
            purpose = "Choose native modes for this comparison. Web runs without permission."
        else:
            purpose = "Run this calculation in a separate native process."
        super().__init__(transient_for=window, modal=True, destroy_with_parent=True,
                         message_type=Gtk.MessageType.QUESTION, text=title,
                         secondary_text=purpose + "\n\nNative programs run with your user permissions "
                         "and can access your files. There is no OS sandbox.")
        self.set_title("Strata Browser · Native access")
        self.owner = window
        self.view = window.view
        self.callback = callback
        self.access = window.access
        self.options = {}
        area = self.get_message_area()
        self.add_button("Web only" if comparison else "Cancel", Gtk.ResponseType.CANCEL)
        if not legacy:
            self.add_button("Allow once", self.ONCE)
        self.add_button("Allow until tab closes", self.TAB)
        self.set_default_response(Gtk.ResponseType.CANCEL)
        for cap, line in describe(self.access, modes).items():
            option = Gtk.CheckButton(label=line)
            option.get_child().set_line_wrap(True)
            option.get_child().set_max_width_chars(60)
            option.set_active(True)
            option.connect("toggled", self.changed)
            area.add(option)
            self.options[cap] = option
        self.connect("response", self.respond)

    def changed(self, *_):
        selected = any(option.get_active() for option in self.options.values())
        for action in (self.ONCE, self.TAB):
            self.set_response_sensitive(action, selected)

    def respond(self, _, response):
        selected = set()
        if response in (self.ONCE, self.TAB):
            selected = {c for c, widget in self.options.items() if widget.get_active()}
        self.owner.prompt = None
        self.destroy()
        if self.view is self.owner.view and self.access is self.owner.access:
            self.callback(selected, response == self.TAB)
