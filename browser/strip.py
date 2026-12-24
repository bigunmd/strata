"""The close button and selector share a header, including on background tabs."""
from collections import Counter

from gi.repository import Gtk, GLib, Pango

STYLE = b"""
#tabs {background: #dbe5eb; padding: 8px 12px 0;}
#brand {padding: 0 8px 7px 2px;}
#tabs button, #toolbar button, #app-menu button {background: transparent; color: #294757;
    border: none; box-shadow: none; text-shadow: none; border-radius: 9px; padding: 4px 7px;}
#tabs button:hover, #toolbar button:hover, #app-menu button:hover {background: #cbdde4;}
#tabs #header {border-radius: 11px 11px 0 0; background: #e7eff3; padding: 4px 5px 5px 4px;}
#tabs #header.active {background: white;}
#tabs #header.active #select {font-weight: bold; color: #16374b;}
#tabs #header #select {padding-left: 12px;}
#tabs #header #select:hover {background: #d4e4eb;}
#tabs #header #close {padding: 3px; min-width: 22px; min-height: 22px; border-radius: 14px;}
#tabs #header #close:hover {background: #f9dedb; color: #9b332e;}
#toolbar {background: white; padding: 8px 16px; color: #254153;}
#toolbar entry {background: #eff4f6; color: #18394c; border: none; border-radius: 20px; padding: 2px 14px;}
#strata-popover {background: white;}
#app-menu {padding: 7px;}
#app-menu image {margin-right: 8px;}
#app-menu button {padding: 10px 14px;}
#app-menu button:hover {background: #e0f1f0; color: #09685e;}
"""


def icon_button(icon, label, callback):
    button = Gtk.Button.new_from_icon_name(icon + "-symbolic", Gtk.IconSize.MENU)
    button.get_accessible().set_name(label)
    button.set_tooltip_text(label)
    button.connect("clicked", lambda _: callback())
    return button


class Header(Gtk.Box):
    def __init__(self, title, select, close):
        super().__init__(name="header")
        self.select = Gtk.Button(name="select")
        self.select.connect("clicked", lambda _: select())
        self.label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.label.set_size_request(136, -1)
        self.select.add(self.label)
        self.add(self.select)
        self.close = icon_button("window-close", "Close tab", close)
        self.close.set_name("close")
        self.add(self.close)
        self.rename(title)

    def rename(self, title):
        self.label.set_text(title)
        self.select.set_tooltip_text(title)
        self.select.get_accessible().set_name(title)
        self.close.get_accessible().set_name("Close " + title)
        self.close.set_tooltip_text("Close " + title)

    def highlight(self, selected):
        context = self.get_style_context()
        if selected:
            context.add_class("active")
        else:
            context.remove_class("active")


class Strip(Gtk.Box):
    def __init__(self, window):
        super().__init__(name="tabs", spacing=5)
        self.add(window.brand)
        self.scroll = Gtk.ScrolledWindow()
        self.scroll.set_policy(Gtk.PolicyType.EXTERNAL, Gtk.PolicyType.NEVER)
        self.offset = self.scroll.get_hadjustment()
        self.row = Gtk.Box(spacing=4)
        self.scroll.add(self.row)
        self.previous = icon_button("go-previous", "Scroll left", lambda: self.move(-212))
        self.next = icon_button("go-next", "Scroll right", lambda: self.move(212))
        self.add(self.previous)
        self.pack_start(self.scroll, True, True, 0)
        self.add(self.next)
        for button in self.previous, self.next:
            button.set_no_show_all(True)
        self.offset.connect("changed", self.overflow)
        self.new = icon_button("list-add", "New tab (Ctrl+T)", lambda: window.home(new=True))
        self.add(self.new)
        self.home = Header("App library", window.home, window.leave_library)
        self.home.highlight(True)
        self.row.add(self.home)
        self.home.show_all()
        self.home.set_no_show_all(True)

    def overflow(self, adjustment):
        visible = adjustment.get_upper() > adjustment.get_page_size() + 1
        self.previous.set_visible(visible)
        self.next.set_visible(visible)

    def move(self, delta):
        self.offset.set_value(self.offset.get_value() + delta)

    def display(self, tabs, current):
        self.home.set_visible(current is None)
        self.home.close.set_visible(bool(tabs))
        counts = Counter(t.title_text for t in tabs)
        number = Counter()
        for tab in tabs:
            title = tab.title_text
            number[title] += 1
            if counts[title] > 1:
                title = f"{number[title]}  ·  {title}"
            tab.header.rename(title)
            tab.header.highlight(tab is current)
        target = current.header if current else self.home
        GLib.idle_add(self.reveal, target, priority=GLib.PRIORITY_LOW)

    def reveal(self, target):
        if target.get_parent() is self.row:
            rect = target.get_allocation()
            self.offset.clamp_page(rect.x, rect.x + rect.width)
