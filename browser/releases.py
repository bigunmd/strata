"""Trusted GTK reviews for HTTPS installation and signed app updates."""
from concurrent.futures import ThreadPoolExecutor

from gi.repository import GLib, Gtk

from host import transport
from host.access import Access
from host.launcher import REGISTRY
from host.packages import LIMIT, compare, require
from host.targets import LaunchError
from host.recovery import Recovery, needs_reset
from .permissions import describe, isolation_notice


class Releases:
    def __init__(self, library):
        self.library = library
        self.window = library.window
        self.store = library.store
        self.loading = None
        self.pending = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.window.connect("destroy", lambda *_: self.pool.shutdown(wait=False, cancel_futures=True))

    def choose(self, url=""):
        field = Gtk.Entry(placeholder_text="https://example.org/app.strata", max_length=1024)
        field.set_width_chars(52)
        field.set_text(url)
        self.library.confirm("Install or update from a link?",
                             "Only download trusted apps. Strata checks the local publisher key and "
                             "shows a separate confirmation before making changes.",
                             "Download for review", lambda: self.download(field.get_text().strip()),
                             option=field)

    def check(self, app, tab=None, action="review"):
        require(not app.local_trust, "Only this file was approved. Review other releases locally.")
        url = app.manifest.get("updates")
        key = app.manifest["id"]
        require(url, "This app has no signed update source.")
        require(self.pending is None or self.pending.done(), "Another download is in progress.")
        instance = self.store.instance(key)

        def finish(status, version=None, error=None):
            if status == "failed" and tab and not error:
                error = "Could not apply this release."
            if tab and tab.view and tab in self.window.tabs:
                tab.reply(tab.view, {"update": dict(status=status, version=version, error=error)})
            elif error and not tab:
                self.window.notice(error)

        def start():
            self.download(url, (app, instance), action, finish, tab)
            return "started"

        self.library.confirm(f"Check for updates to {app.manifest['title']}?",
                             f"Installed version {app.manifest['version']}\n\n"
                             f"Download a signed package for comparison from\n{url}\n\n"
                             "This shares your network address with the publisher. "
                             "No data or permissions are sent.",
                             "Check now", start, lambda status: finish(status) if status != "started" else None)

    def download(self, url, expected=None, action="review", finish=None, tab=None):
        require(self.pending is None or self.pending.done(), "Another download is in progress.")
        host, _ = transport.endpoint(url)
        require(self.store.trust.is_file(), "No publisher is trusted in this profile.")
        dialog = self.loading = Gtk.MessageDialog(
            transient_for=self.window, modal=True, destroy_with_parent=True,
            text="Checking signed release…", secondary_text=host, buttons=Gtk.ButtonsType.CANCEL)
        dialog.show_all()

        def obtain():
            download = transport.fetch(url, LIMIT)
            return self.store.verify(download.raw), download.security

        future = self.pending = self.pool.submit(obtain)

        def cancel(*_):
            if self.loading is dialog:
                self.loading = None
                future.cancel()
                if finish:
                    finish("cancelled")

        def complete():
            if self.pending is future:
                self.pending = None
            if self.loading is not dialog:
                return
            self.loading = None
            dialog.destroy()
            try:
                if tab and (tab not in self.window.tabs or tab is not self.window.current):
                    return finish("cancelled")
                app, security = future.result()
                self.review(app, f"{url}\n{security}", expected, action, finish)
            except (OSError, LaunchError) as exc:
                if finish:
                    finish("failed", error=str(exc))
                else:
                    self.window.notice(str(exc))

        dialog.connect("response", lambda widget, _: widget.destroy())
        dialog.connect("destroy", cancel)
        future.add_done_callback(lambda _: GLib.idle_add(complete))

    def review(self, candidate, source, expected=None, action="review", finish=None):
        manifest = candidate.manifest
        key, version = manifest["id"], manifest["version"]
        require(key not in REGISTRY["apps"], "Cannot replace a bundled app.")
        if expected:
            previous, instance = expected
            require(previous.manifest["id"] == key, "Update returned another application.")
            require(self.store.instance(key) == instance, "Installation changed. Check again.")
        elif self.store.path(key).exists():
            with self.store.use(key) as previous:
                instance = self.store.instance(key)
        else:
            return self.library.review_candidate(candidate, origin=source)

        status = compare(previous, candidate)
        if action == "check":
            return finish(status, version)
        if status == "current":
            if finish:
                finish(status, version)
            self.window.notice(f"{manifest['title']} {version} is up to date.\n{source}")
            return

        if previous.cert and candidate.cert.generation > previous.cert.generation:
            return self.rotate(previous, instance, candidate, source, finish)

        recovery = Recovery(self.store, previous)
        reset = needs_reset(candidate, recovery.storage.read("data"))
        if reset:
            handling = ("This version cannot read the current save under its declared rules. "
                        "Start with empty data and cache. Your old save stays in the recovery copy.")
        else:
            handling = "Saved data and cache stay in place."
        backup = ("The existing recovery copy will be replaced." if recovery.size()
                  else "The previous version and its save will be kept in this profile.")
        old = previous.manifest["version"]
        modes = describe(Access(manifest))
        requested = "\n".join(modes.values())
        channel = manifest.get("updates", "No update channel")
        details = (f"Version {old} → {version}   ·   {len(candidate.raw):,} bytes\n"
                   f"App ID: {key}   ·   Verified publisher: {candidate.publisher}\n"
                   f"{candidate.signing}\nFrom {source}\nFuture updates: {channel}\n\n{requested}\n\n"
                   "All tabs of this app will close. Save your edits first. "
                   f"Native grants reset.\n\n{handling}\n{backup}\n"
                   + isolation_notice("gpu" in modes))

        def commit():
            require(self.window.jobs.active != key and not self.window.writes,
                    "Wait for the current job or save to finish before updating.")
            self.store.update(key, previous.identity, instance, candidate, reset=reset)
            self.window.jobs.forget(key)
            self.window.tasks.render()
            self.window.home()
            self.library.refresh(f"Updated {manifest['title']} to {version}. Native access reset.")
            return "updated"

        self.library.confirm(f"Update {previous.manifest['title']}?", details,
                             "Update and start empty" if reset else "Update", commit, finish)

    def rotate(self, previous, instance, candidate, source, finish):
        key = previous.manifest["id"]
        old, new = previous.cert, candidate.cert

        def fingerprint(cert):
            value = cert.fingerprint
            return value[:32] + "\n" + value[32:]

        details = (f"{key}   ·   Publisher {candidate.publisher}\n{source}\n\n"
                   f"Verified by Ed25519 + ML-DSA-65\n"
                   f"Current keys · generation {old.generation}\n{fingerprint(old)}\n\n"
                   f"New keys · generation {new.generation}\n{fingerprint(new)}\n\n"
                   "The publisher authorized these new keys. App files, version and saved data "
                   "are unchanged. This app's tabs close and native grants reset. "
                   "Earlier signing keys will be rejected for this app, including after reinstall.")
        if Recovery(self.store, previous).size():
            details += ("\n\nApproving removes the old recovery copy and its save. "
                        "Cancel and export any needed data first.")

        def commit():
            require(self.window.jobs.active != key and not self.window.writes,
                    "Wait for the current job or save to finish before changing keys.")
            self.store.rotate(key, previous.identity, instance, candidate, approval=candidate.identity)
            self.window.jobs.forget(key)
            self.window.tasks.render()
            self.window.home()
            self.library.refresh(f"Signing keys changed to generation {new.generation}. Native access reset.")
            return "updated"

        self.library.confirm(f"Change signing keys for {previous.manifest['title']}?",
                             details, "Approve new keys", commit, finish)

    def restore(self, app, instance):
        key = app.manifest["id"]
        with self.store.use(key) as current:
            require(self.store.instance(key) == instance and current.identity == app.identity,
                    "Installation changed. Refresh the library.")
            point = Recovery(self.store, current).point()
        version = point.app.manifest["version"]
        record = "No previous save" if point.data is None else f"{len(point.data.encode()):,} saved bytes"
        details = (f"Version {app.manifest['version']} → {version}   ·   {record}\n"
                   f"Verified publisher: {app.publisher}\n\n"
                   "Restore the signed package and its saved data offline. Older versions may lack fixes. "
                   "Your current version and save will become the new recovery copy.\n\n"
                   "Save your edits first. All tabs for this app will close. "
                   "The cache will be cleared and native access will reset.")

        def commit():
            require(self.window.jobs.active != key and not self.window.writes,
                    "Wait for the current job or save to finish before restoring.")
            self.store.restore(key, app.identity, instance, point.checksum)
            self.window.jobs.forget(key)
            self.window.tasks.render()
            self.window.home()
            self.library.refresh(f"Restored {point.app.manifest['title']} {version}. Select Open to continue.")

        self.library.confirm(f"Restore {app.manifest['title']}?", details, "Restore version", commit)
