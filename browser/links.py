"""Present only verified local apps and native confirmations on the GTK thread."""
from .window import Browser, GLib, Gtk


class Presenter:
    def __init__(self, label):
        self.label = label
        self.window = None

    def __call__(self, link, candidate, origin):
        GLib.idle_add(self.show, link, candidate, origin)

    def closed(self, _):
        self.window = None

    def show(self, link, candidate, origin):
        if any(w.get_visible() and w.get_modal() for w in Gtk.Window.list_toplevels()):
            link.finish("busy")
            return
        if self.window is None:
            self.window = Browser(link.store)
            self.window.set_title(f"Strata Browser · {self.label}")
            self.window.connect("destroy", self.closed)
            self.window.show_all()
        window = self.window
        window.present()
        if candidate is not None:
            window.home()
            window.library.review_candidate(candidate, origin=origin, done=link.finish)
        elif window.app_id == link.key and window.view is not None and not window.library.get_visible():
            link.finish("opened")
        else:
            link.finish("opened" if window.open_app(link.key) else "failed")
