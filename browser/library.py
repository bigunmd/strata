"""Native library UI. Only this trusted surface can install or remove apps."""
from pathlib import Path

from gi.repository import Gtk, Pango

from host.launcher import LaunchError, REGISTRY, ROOT, package
from host.targets import native_target
from host.access import Access
from .permissions import describe, isolation_notice
from host.storage import Storage, quota
from host.recovery import Recovery
from host.key_policy import KeyPolicy, bounded
from host.signatures import MAX_TRUST, V2
from host.packages import MAGIC, require
from .data import DataControls
from .releases import Releases


def size(n):
    if n < 1024:
        return f"{n} B"
    if n < 1024**2:
        return f"{n / 1024:,.2f} KiB"
    return f"{n / 1024**2:,.2f} MiB"


def label(text, name):
    return Gtk.Label(label=text, name=name, xalign=0, wrap=True)


def button(title, action, name="action"):
    item = Gtk.Button(label=title, name=name, valign=Gtk.Align.CENTER)
    item.connect("clicked", lambda _: action())
    return item


def indicator(title, state, tip, revoke=None):
    item = Gtk.MenuButton(name=state, valign=Gtk.Align.CENTER)
    if state == "shield":
        icon = Gtk.Image.new_from_file(str(ROOT / "build/ui/verified.svg"))
    else:
        glyph = {"locked": "changes-prevent", "granted": "object-select",
                 "once": "document-open-recent", "saved": "starred"}[state]
        item.set_label(title)
        icon = Gtk.Image.new_from_icon_name(glyph + "-symbolic", Gtk.IconSize.MENU)
    item.set_image(icon)
    item.set_always_show_image(True)
    item.set_tooltip_text(tip)
    item.get_accessible().set_name(tip)
    popup = Gtk.Popover.new(item)
    popup.set_name("strata-popover")
    panel = Gtk.Box(name="details", orientation=Gtk.Orientation.VERTICAL, spacing=10)
    text = Gtk.Label(label=tip, wrap=True, max_width_chars=38, selectable=True)
    text.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    panel.add(text)
    if revoke:
        panel.add(revoke)
    panel.show_all()
    popup.add(panel)
    item.set_popover(popup)
    return item


class Library(Gtk.ScrolledWindow):
    def __init__(self, window):
        super().__init__(name="library")
        self.window = window
        self.store = window.store
        self.releases = Releases(self)
        self.expanded = set()
        self.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        self.column.set_margin_start(52)
        self.column.set_margin_end(52)
        self.column.set_margin_top(30)
        self.column.set_margin_bottom(32)
        self.add(self.column)

    def refresh(self, message=None):
        for child in self.column.get_children():
            child.destroy()
        self.open_buttons, self.remove_buttons, self.new_buttons = {}, {}, {}
        self.restore_buttons = {}
        self.update_buttons = {}
        self.cache_buttons = {}
        self.data_controls = {}
        self.revoke_buttons = {}
        heading = Gtk.Box(spacing=10)
        heading.pack_start(label("New tab" if self.window.new_tab else "App library", "headline"), True, True, 0)
        self.install_button = button("Install package…", self.choose, "install")
        self.link_button = button("Install from link…", self.releases.choose)
        heading.add(self.link_button)
        heading.add(self.install_button)
        self.column.add(heading)
        if message:
            self.column.add(label(message, "message"))
        paths = sorted(self.store.apps.glob("*.strata"))
        self.column.add(label(f"INSTALLED   /   {len(paths)}", "section"))
        if not paths:
            self.column.add(label("No installed apps yet. Use Install package to add your first app.", "card"))
        for path in paths:
            try:
                app = self.store.get(path.stem)
                self.card(path.stem, app.manifest, app)
            except (LaunchError, OSError) as exc:
                self.column.add(label(f"{path.name} could not be opened. {exc}", "card"))
        bundled = [(key, package(key)[1]) for key, folder in REGISTRY["apps"].items()
                   if (ROOT / folder / "app.toml").is_file()]
        if bundled:
            self.column.add(label("BUNDLED EXAMPLES", "section"))
            for key, manifest in bundled:
                self.card(key, manifest)
        self.column.show_all()

    def card(self, key, manifest, app=None):
        title = manifest["title"]
        card = Gtk.Box(name="card", orientation=Gtk.Orientation.VERTICAL, spacing=14)
        row = Gtk.Box(spacing=14)
        card.add(row)
        badge = Gtk.Label(label="".join(word[0] for word in title.split()[:2]).upper(), name="badge")
        badge.set_size_request(52, 52)
        badge.set_valign(Gtk.Align.CENTER)
        row.add(badge)
        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5, valign=Gtk.Align.CENTER)
        heading = Gtk.Box(spacing=4)
        heading.add(label(title, "name"))
        if app:
            scope = "Approved file only" if app.local_trust else "Trusted publisher"
            tip = f"Verified: {app.signing}\n{scope}\nPublisher: {app.publisher_id}"
            if app.cert:
                tip += f"\nRelease keys: {app.cert.fingerprint}"
            if app.local_trust:
                tip += "\nRemoving this app clears approval. Other releases need a new review."
            heading.add(indicator("", "shield", tip))
            heading.add(label(manifest["version"], "version"))
        info.add(heading)
        active = self.window.jobs.active == key
        if active:
            info.add(label("Job running", "hint"))
        info.set_tooltip_text(f"strata://{key}")
        row.pack_start(info, True, True, 0)
        if app:
            remove = button("Remove", lambda: self.remove(app), "remove")
            remove.set_sensitive(not active)
            if active:
                remove.set_tooltip_text("Wait for the native job to finish before removing this app.")
            self.remove_buttons[key] = remove
            row.add(remove)
        tabs = self.window.matching(key)
        instance = self.store.instance(key) if app else None
        saved = self.store.grants.for_app(app, instance) if app else set()
        if app and any(t.instance != instance or t.identity != app.identity for t in tabs):
            self.window.forget(key)
            tabs = []
        self.window.sync_grants(key, instance, saved)
        job = self.window.jobs.for_installation(key, app.identity if app else None, instance)
        last = self.window.previous if self.window.previous in tabs else next(iter(tabs), None)
        fresh = self.new_buttons[key] = button("New tab" if tabs or job else "Open",
                                              lambda: self.window.open_app(key))
        if tabs or job:
            if job and (active or not self.window.owner_of(job)):
                resume = button("View task", lambda: self.window.return_to_job(job))
            else:
                resume = button("Return to tab", lambda: self.window.select(last))
            row.add(resume)
            self.open_buttons[key] = fresh if self.window.new_tab else resume
        else:
            self.open_buttons[key] = fresh
        if self.window.new_tab or not (tabs or job):
            fresh.set_name("install")
        row.add(fresh)
        if app:
            try:
                usage = Storage(self.store.root, app).usage()
                backup = Recovery(self.store, app).size()
                details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
                details.set_margin_top(12)
                details.add(self.capacity(app, active, usage, backup))
                if backup:
                    recovery = Gtk.Box(spacing=8)
                    recovery.pack_start(label(f"Recovery copy  ·  {size(backup)}  ·  Previous version and save",
                                              "folder-title"), True, True, 0)

                    def restore():
                        try:
                            self.releases.restore(app, instance)
                        except (LaunchError, OSError) as exc:
                            self.window.notice(str(exc))

                    item = self.restore_buttons[key] = button("Restore version…", restore, "files")
                    item.set_sensitive(not active)
                    recovery.add(item)
                    card.add(recovery)
            except (LaunchError, OSError):
                usage = None
                card.add(label("Storage unavailable. Reconnect the original drive, check the profile "
                               "and runtime, then refresh.", "hint"))
            self.data_controls[key] = DataControls(self, app, active, usage)
            if usage:
                details.add(self.data_controls[key])
                fold = Gtk.Expander(label=f"Storage and files   ·   {usage.total + backup:,} B")
                fold.add(details)
                fold.set_expanded(key in self.expanded)
                fold.connect("notify::expanded", lambda item, _:
                             (self.expanded.add if item.get_expanded() else self.expanded.discard)(key))
                card.add(fold)
            else:
                card.add(self.data_controls[key])
        grants = Gtk.Box(spacing=12)
        for cap in sorted(set(Access(manifest).modes.values())):
            temporary = sum(cap in t.access.tab for t in tabs)
            once = any(t.access.modes[m] == cap for t in tabs for m in t.access.remaining)
            state, meaning = "locked", "no access. Strata will ask before use."
            if cap in saved:
                state, meaning = "saved", "remembered for this installation across restarts."
            elif temporary:
                state = "granted"
                meaning = f"allowed in {temporary} open tab" + ("s." if temporary > 1 else ".")
            elif once:
                state, meaning = "once", "allowed for this action only."
            revoke = None
            if state != "locked":
                revoke = button(f"Revoke {cap.upper()}",
                                lambda c=cap: self.window.revoke(key, app, instance, c), "files")
                meaning += " Revoke for future runs in all tabs."
                self.revoke_buttons[key, cap] = revoke
            grants.add(indicator(cap.upper(), state, f"{cap.upper()}: {meaning}", revoke))
        if app and not app.local_trust and manifest.get("updates"):
            def check():
                try:
                    self.releases.check(app)
                except (LaunchError, OSError) as exc:
                    self.window.notice(str(exc))

            update = self.update_buttons[key] = button("Check for updates", check, "files")
            update.set_sensitive(not active)
            update.set_tooltip_text(manifest["updates"])
            grants.pack_end(update, False, False, 0)
        card.add(grants)
        self.column.add(card)

    def capacity(self, app, active, usage, backup):
        summary = Gtk.Box(name="capacity", spacing=12)
        for title, count, slot in [("Package", usage.package, None), ("Saved data", usage.data, "data"),
                                   ("Cache", usage.cache, "cache"), ("Total", usage.total + backup, None)]:
            column = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            column.add(label(title, "hint"))
            text = f"{count:,} B" if title == "Total" else size(count)
            if slot:
                text += " / " + size(quota(slot)).replace(".00 ", " ")
            column.add(label(text, "total" if title == "Total" else "measure"))
            column.set_tooltip_text(f"{count:,} bytes")
            summary.pack_start(column, True, True, 0)
        clear = button("Clear cache", lambda: self.clear_cache(app), "clear")
        clear.set_sensitive(usage.cache > 0 and not active)
        self.cache_buttons[app.manifest["id"]] = clear
        summary.add(clear)
        return summary

    def clear_cache(self, app):
        key = app.manifest["id"]

        def clear():
            self.store.clear_cache(key, app.identity)
            self.refresh("Cache cleared. Saved data was kept.")

        self.confirm(f"Clear cache for {app.manifest['title']}?",
                     "Saved data and the installed package will be kept.", "Clear cache", clear)

    def choose(self):
        dialog = Gtk.FileChooserDialog(title="Choose a local Strata package", transient_for=self.window,
                                       modal=True, action=Gtk.FileChooserAction.OPEN)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Review package", Gtk.ResponseType.ACCEPT)
        dialog.set_local_only(True)
        files = Gtk.FileFilter()
        files.set_name("Strata packages (*.strata)")
        files.add_pattern("*.strata")
        dialog.add_filter(files)
        if (ROOT / "dist").is_dir():
            dialog.set_current_folder(str(ROOT / "dist"))

        def selected(widget, response):
            filename = widget.get_filename()
            widget.destroy()
            if response == Gtk.ResponseType.ACCEPT and filename:
                self.review(Path(filename))

        dialog.connect("response", selected)
        dialog.show_all()

    def confirm(self, question, description, action, accept, done=None, option=None, *, consent=None):
        dialog = Gtk.MessageDialog(transient_for=self.window, modal=True, text=question,
                                   secondary_text=description, message_type=Gtk.MessageType.QUESTION)
        dialog.set_name("consent")
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, action, Gtk.ResponseType.ACCEPT)
        if action.startswith(("Install", "Approve", "Update")):
            dialog.get_widget_for_response(Gtk.ResponseType.ACCEPT).set_name("install")
        if option is not None:
            dialog.get_message_area().add(option)
        if consent is not None:
            dialog.set_property("message-type", Gtk.MessageType.WARNING)
            dialog.get_message_area().add(consent)
            dialog.set_response_sensitive(Gtk.ResponseType.ACCEPT, False)
            consent.connect("toggled", lambda item: dialog.set_response_sensitive(
                Gtk.ResponseType.ACCEPT, item.get_active()))
        dialog.set_destroy_with_parent(True)
        dialog.set_default_response(Gtk.ResponseType.CANCEL)

        def respond(widget, response):
            status = "cancelled"
            if response == Gtk.ResponseType.ACCEPT:
                if consent is not None and not consent.get_active():
                    return
                try:
                    status = accept()
                except (LaunchError, OSError) as exc:
                    status = "failed"
                    self.window.notice(str(exc))
            if done:
                dialog.disconnect(cancel)
                done(status)
            widget.destroy()

        if done:
            cancel = dialog.connect("destroy", lambda _: done("cancelled"))
        dialog.connect("response", respond)
        dialog.show_all()

    def review(self, path):
        try:
            raw = self.store.read_file(path)
            try:
                candidate = self.store.verify(raw)
            except LaunchError as exc:
                if not raw.startswith((MAGIC, V2)):
                    raise
                companion = path.with_name(path.name + ".pub")
                if companion.exists():
                    return self.review_external(raw, companion)
                self.confirm(str(exc),
                             "This file might be damaged or signed by another publisher. "
                             "Only continue if you have a separate public key and can verify its fingerprint.",
                             "Choose public key…", lambda: self.choose_public(raw, path.parent))
                return
            if candidate.cert and self.store.path(candidate.manifest["id"]).exists():
                self.releases.review(candidate, path.name)
            else:
                self.review_candidate(candidate)
        except (LaunchError, OSError) as exc:
            self.window.notice(str(exc))

    def choose_public(self, raw, folder):
        dialog = Gtk.FileChooserDialog(title="Choose a publisher public key", transient_for=self.window,
                                       modal=True, action=Gtk.FileChooserAction.OPEN)
        dialog.set_destroy_with_parent(True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Check signature", Gtk.ResponseType.ACCEPT)
        dialog.set_local_only(True)
        files = Gtk.FileFilter()
        files.set_name("Publisher public keys (*.pub)")
        files.add_pattern("*.pub")
        dialog.add_filter(files)
        dialog.set_current_folder(str(folder))

        def selected(widget, response):
            filename = widget.get_filename()
            widget.destroy()
            if response == Gtk.ResponseType.ACCEPT and filename:
                self.review_external(raw, Path(filename))

        dialog.connect("response", selected)
        dialog.show_all()

    def review_external(self, raw, path):
        try:
            require(path.suffix == ".pub", "Choose a public .pub file.")
            candidate = self.store.local_candidate(raw, bounded(path, MAX_TRUST))
            key = candidate.manifest["id"]
            require(key not in REGISTRY["apps"] and not self.store.path(key).exists(),
                    "This app ID is in use. A different publisher cannot replace an installed app. "
                    "Use a separate profile to keep both installations.")
            self.review_candidate(candidate)
        except (LaunchError, OSError) as exc:
            self.window.notice(str(exc))

    def review_candidate(self, candidate, *, origin=None, done=None):
        app = candidate.manifest
        rotation = candidate.cert and KeyPolicy(self.store, candidate).inspect(candidate)
        access = describe(Access(app))
        modes = "\n".join(access.values())
        source = f"From {origin}\n" if origin else ""
        if "updates" in app:
            source += f"Future updates: {app['updates']}\n"
        text = (f"Version {app['version']}   ·   {native_target()}   ·   {size(len(candidate.raw))}\n"
                f"App ID: {app['id']}   ·   Verified local publisher   ·   {candidate.publisher}\n"
                f"{source}\nOptional native calculations\n{modes}\n\n"
                "Installation grants no native access. You choose when to allow execution.\n"
                + isolation_notice("gpu" in access))

        consent = None
        if candidate.local_trust:
            require(not origin, "Local approval is unavailable for downloads.")
            fingerprint = candidate.publisher_id
            text = (f"{app['title']}  ·  {app['id']}  ·  v{app['version']}  ·  {size(len(candidate.raw))}\n"
                    f"{candidate.signing}  ·  {native_target()}\n\n"
                    "The signature matches the supplied key. Its owner is unknown. "
                    "A malicious app could misuse your data. Check this publisher fingerprint "
                    "through a separate trusted channel. Cancel if unsure.\n\n"
                    f"SHA-256\n{fingerprint[:32]}\n{fingerprint[32:]}\n\n"
                    "Only this file will be approved until removal. Other releases and apps "
                    "stay blocked. Native access starts off.\n"
                    f"{modes}\n\n" + isolation_notice("gpu" in access))
            consent = Gtk.CheckButton(label="I verified the fingerprint and trust this file")
        elif candidate.cert:
            text += f"\n\n{candidate.signing}\nRelease keys: {candidate.cert.fingerprint}"
        if rotation:
            text += "\nThis approves newer signing keys for this app and retires earlier generations."

        def install():
            if rotation or candidate.local_trust:
                self.store.install(candidate, REGISTRY["apps"], approval=candidate.identity)
            else:
                self.store.install(candidate, REGISTRY["apps"])
            self.refresh(f"{app['title']} installed. Select Open to start.")
            if origin:
                return "opened" if self.window.open_app(app["id"]) else "failed"

        action = "Install and open" if origin else "Install"
        if rotation:
            action = "Approve keys and install"
        if candidate.local_trust:
            self.confirm("Install from an unknown publisher?", text, "Install this file", install, consent=consent)
        else:
            self.confirm(f"Install {app['title']}?", text, action, install, done)

    def remove(self, app):
        key = app.manifest["id"]
        title = app.manifest["title"]

        try:
            usage = Storage(self.store.root, app).usage()
            backup = Recovery(self.store, app).size()
        except (LaunchError, OSError):
            self.window.notice("Cannot check storage. The app was not removed.")
            return

        def uninstall(delete_data=False):
            jobs = self.window.jobs
            if self.window.writes:
                raise LaunchError("A save is in progress. Try again shortly.")
            if jobs.active == key:
                raise LaunchError("Wait for this app's native job to finish.")
            self.store.remove(key, app.identity, delete_data=delete_data)
            self.window.forget(key)
            outcome = "Saved data deleted." if delete_data else "Saved data kept for reinstall."
            self.refresh(f"{title} removed. {outcome}")

        option = Gtk.CheckButton(label=f"Also delete saved data ({usage.data:,} B)")

        def review_removal():
            if option.get_active():
                self.confirm(f"Permanently delete saved data for {title}?",
                             "Removing the app and its data cannot be undone.",
                             "Delete data and remove", lambda: uninstall(True))
            elif backup:
                self.confirm(f"Delete the recovery copy for {title}?",
                             "This permanently removes the previous version and its save. "
                             "The active save stays available for reinstall.",
                             "Delete recovery copy and remove", uninstall)
            else:
                uninstall()

        details = (f"Remove the installed package ({size(usage.package)}), cache ({size(usage.cache)}) "
                   "and remembered access. All tabs for this app close and lose unsaved edits. "
                   "The original file stays in place.")
        if app.local_trust:
            details += " This also clears approval for this file."
        if backup:
            details += (f"\n\nThis also deletes the recovery copy ({size(backup)}) and its older save. "
                        "Restore or export any needed version first.")
        if usage.data:
            details += (f"\n\nKeep {usage.data:,} B of saved data to restore when you reinstall "
                        "this app from the same publisher.")
        self.confirm(f"Remove {title}?", details, "Remove", review_removal,
                     option=option if usage.data else None)
