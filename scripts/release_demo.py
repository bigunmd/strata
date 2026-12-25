"""Opt-in loopback handoff for the two published SDK releases in a dedicated profile."""
import base64
import os
from pathlib import Path

from host import transport
from host.launcher import ROOT
from host.links import Link
from host.packages import LIMIT, require
from host.site import Site
from scripts.links import profile

# Public verification key for the Square Lab demo only. No trust is fetched from the web.
PUBLIC = base64.b64decode((ROOT / "examples/square-lab/publisher.b64").read_bytes().strip(), validate=True)
BASE = "https://bigunmd.github.io/strata/apps/square-lab/"
FIRST = "square-lab-0.1.0.strata"
FOLDER = ROOT / "docs/apps/square-lab"


class RemoteLink(Link):
    def download(self, port):
        result = transport.fetch(BASE + FIRST, LIMIT)
        self.origin = BASE + FIRST + "\n" + result.security
        return self.store.verify(result.raw)


def serve(window, port=8791):
    from browser.window import GLib, Gtk

    def show(link, candidate):
        if any(w.get_visible() and w.get_modal() for w in Gtk.Window.list_toplevels()):
            link.finish("busy")
            return
        window.present()
        if candidate:
            window.home()
            window.library.review_candidate(candidate, origin=link.origin, done=link.finish)
        else:
            window.home()
            window.library.open_buttons[link.key].clicked()
            link.finish("opened" if window.app_id == link.key else "failed")

    release = window.store.inspect(FOLDER / FIRST)
    link = RemoteLink(window.store, release, lambda link, app, _: GLib.idle_add(show, link, app))
    site = Site(port, ROOT / "examples/square-lab/site", release, link, "Release demo")
    del site.assets["/package.strata"]
    site.start()
    return site


def main():
    from browser.window import Browser, Gtk
    home = Path(os.environ.get("STRATA_DEMO_ROOT") or Path.home() / ".local/share/strata-release-demo")
    home.mkdir(parents=True, exist_ok=True, mode=0o700)
    require(not home.is_symlink() and home.stat().st_uid == os.getuid()
            and home.stat().st_mode & 0o077 == 0, "Use a private demo directory.")
    store = profile(home / "square-lab", PUBLIC)
    window = Browser(store)
    window.set_title("Strata Browser · Release demo")
    window.connect("destroy", Gtk.main_quit)
    with serve(window) as site:
        print(f"Open {BASE} or {site.origin}/square-lab", flush=True)
        window.show_all()
        try:
            Gtk.main()
        finally:
            site.shutdown()


if __name__ == "__main__":
    main()
