"""Run two independent demo libraries without writing to the regular profile."""
import os
import signal
import socket
import sys
from contextlib import ExitStack
from pathlib import Path

from host.launcher import REGISTRY, ROOT
from host.links import Link
from host.packages import Store, require
from host.site import Site

DEMO = Path.home() / ".local/share/strata-link-demo"
CONTROL = str(DEMO / "stop.sock")


def profile(root, public_key, seed=None):
    store = Store(root)
    if not root.exists():
        root.mkdir(mode=0o700)
        store.trust.parent.mkdir(mode=0o700)
        with store.trust.open("xb") as output:
            output.write(public_key)
        if seed:
            store.install(seed, REGISTRY["apps"])
    require(store.trust.read_bytes() == public_key, "Different demo publisher. Check the demo profile.")
    return store


def stop():
    with socket.socket(socket.AF_UNIX) as client:
        try:
            client.connect(CONTROL)
            client.sendall(b"stop")
        except (FileNotFoundError, ConnectionRefusedError):
            print("Link demo is not running.")


def run(package, folder):
    from browser.links import Presenter
    from browser.window import GLib, Gtk

    source = Store()
    release = source.inspect(package)
    app = release.manifest
    require(package.name == f"{app['id']}-{app['version']}.strata", "Unexpected package ID or version.")
    key = source.trust.read_bytes()
    DEMO.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(not DEMO.is_symlink() and DEMO.stat().st_uid == os.getuid()
            and DEMO.stat().st_mode & 0o077 == 0, "Expected a private demo directory.")
    with ExitStack() as stack:
        sites = []
        for port, name, seed in [(8787, "Library A", release), (8788, "Library B", None)]:
            store = profile(DEMO / str(port), key, seed)
            link = Link(store, release, Presenter(name))
            site = stack.enter_context(Site(port, folder, release, link, name))
            sites.append(site)

        # Both HTTP ports are ours. Replace only a stale local control socket.
        control = stack.enter_context(socket.socket(socket.AF_UNIX))
        if Path(CONTROL).is_socket():
            Path(CONTROL).unlink()
        control.bind(CONTROL)
        stack.callback(Path(CONTROL).unlink, missing_ok=True)
        control.listen()

        def command(*_):
            with control.accept()[0] as client:
                client.settimeout(1)
                try:
                    if client.recv(4) == b"stop":
                        Gtk.main_quit()
                except OSError:
                    pass
            return True

        GLib.io_add_watch(control.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN, command)
        for sig in (signal.SIGINT, signal.SIGTERM):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, Gtk.main_quit)
        for site in sites:
            site.start()
            stack.callback(site.shutdown)
            print(f"{site.origin}/{site.link.key} ({site.link.action()})", flush=True)
        Gtk.main()


if __name__ == "__main__":
    if sys.argv[1:] == ["stop"]:
        stop()
    else:
        run(Path(sys.argv[1]), Path(sys.argv[2]))
