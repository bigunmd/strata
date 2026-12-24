"""Native library controls. App pages cannot supply destinations or call these actions."""
import json
import os
import shutil
import subprocess
from contextlib import contextmanager
from pathlib import Path

from gi.repository import Gio, GLib, Gtk, Pango

from host.imports import review
from host.storage import LaunchError, Storage


def reveal(folder):
    if os.environ.get("WSL_DISTRO_NAME") and shutil.which("explorer.exe") and shutil.which("wslpath"):
        path = subprocess.run(["wslpath", "-w", str(folder)], capture_output=True, text=True, timeout=5)
        if not path.returncode and path.stdout.strip():
            # Explorer delegates to the desktop process. Exit 1 is normal on Windows.
            subprocess.Popen(["explorer.exe", path.stdout.rstrip("\n")], start_new_session=True)
            return
    if Gio.AppInfo.get_default_for_type("inode/directory", False):
        Gio.AppInfo.launch_default_for_uri(folder.as_uri(), None)
        return
    raise LaunchError("No file manager available. Copy the folder path from the app card.")


class DataControls(Gtk.Box):
    def __init__(self, library, app, active, usage):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=9)
        self.library = library
        self.app = app
        self.key = app.manifest["id"]
        self.source = None
        self.location = Storage(library.store.root, app).location
        try:
            self.source = self.location.current()
            path = str(self.source[0])
        except (LaunchError, OSError):
            path = "Location record unavailable"
        title = "Custom folder" if self.source and self.source[1] else "Data folder"
        path_row = Gtk.Box(spacing=12)
        path_row.add(Gtk.Label(label=title, name="folder-title", valign=Gtk.Align.START))
        self.path = Gtk.Label(label=path, name="folder-path", xalign=0, selectable=True,
                              wrap=True, wrap_mode=Pango.WrapMode.CHAR, max_width_chars=80)
        path_row.pack_start(self.path, True, True, 0)
        self.add(path_row)
        actions = Gtk.Box(spacing=8)
        self.add(actions)

        def action(title, callback, enabled=True):
            item = Gtk.Button(label=title, name="files")
            item.connect("clicked", lambda _: self.invoke(callback))
            item.set_sensitive(enabled)
            actions.add(item)
            return item

        if usage is None or self.source is None:
            action("Refresh", library.refresh)
            library.remove_buttons[self.key].set_sensitive(False)
            return
        self.open = action("Open data folder", self.open_folder, not active)
        self.change = action("Change location…", self.pick_parent, not active)
        self.export = action("Export save…", self.pick_export, not active and usage.data > 0)
        if "save" in app.manifest:
            self.import_button = action("Import save…", self.pick_import, not active)
        if self.source[1]:
            self.reset = action("Use default", lambda: self.review_move(None), not active)
        if active:
            actions.set_tooltip_text("Wait for the native job to finish.")
        elif not usage.data:
            self.export.set_tooltip_text("Save data in the app first.")

    def invoke(self, action):
        try:
            action()
        except (LaunchError, OSError, subprocess.SubprocessError, GLib.Error) as error:
            self.library.window.notice(str(error))

    @contextmanager
    def manage(self):
        if self.library.window.writes:
            raise LaunchError("Saving in progress. Try again shortly.")
        if self.library.window.jobs.active == self.key:
            raise LaunchError("Wait for the native job to finish.")
        with self.library.store.manage(self.key, self.app.identity) as storage:
            if storage.location.current() != self.source:
                raise LaunchError("Location changed. Refresh the library.")
            yield storage

    def open_folder(self):
        with self.manage() as storage:
            folder = storage.location.folder(create=True)
        reveal(folder)

    def choose(self, title, accept, callback, filename=None, *, opening=False):
        action = Gtk.FileChooserAction.SAVE if filename else Gtk.FileChooserAction.SELECT_FOLDER
        if opening:
            action = Gtk.FileChooserAction.OPEN
        dialog = Gtk.FileChooserDialog(title=title, transient_for=self.library.window, modal=True,
                                       destroy_with_parent=True, action=action, local_only=True)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, accept, Gtk.ResponseType.ACCEPT)
        if filename:
            dialog.set_current_name(filename)
        dialog.set_current_folder(str(Path.home()))

        def selected(widget, response):
            name = widget.get_filename()
            widget.destroy()
            if response == Gtk.ResponseType.ACCEPT and name:
                self.invoke(lambda: callback(Path(name)))

        dialog.connect("response", selected)
        dialog.show_all()

    def pick_parent(self):
        self.choose("Choose a parent folder for app data and cache", "Review move", self.review_move)

    def review_move(self, parent):
        target = self.location.destination(parent)
        if target == self.source[0]:
            raise LaunchError("This is already the active location.")
        self.library.confirm(
            f"Move saved data and cache for {self.app.manifest['title']}?",
            f"From\n{self.source[0]}\n\nTo\n{target}\n\n"
            "Strata verifies both records before switching folders. Keep the drive connected. "
            "The package, publisher keys and permissions stay in this profile.",
            "Move data", lambda: self.move(parent))

    def move(self, parent):
        with self.manage() as storage:
            message = storage.move(parent)
        self.library.refresh(message)

    def pick_export(self):
        with self.manage() as storage:
            data = storage.read("data")
        if data is None:
            raise LaunchError("No saved data yet.")
        try:
            json.loads(data)
            suffix = "json"
        except (ValueError, RecursionError):
            suffix = "txt"
        self.choose("Export a copy of saved data only", "Export save", self.export_to,
                    f"{self.key}-save.{suffix}")

    def export_to(self, path):
        with self.manage() as storage:
            storage.export(path)
        self.library.refresh(f"Exported saved data to {path}. The original stays in place.")

    def pick_import(self):
        self.choose("Choose an exported JSON save", "Review save", self.review_import, opening=True)

    def review_import(self, path):
        with self.manage() as storage:
            value = review(path, storage.package)
            previous = storage.read("data")
        title = self.app.manifest["title"]
        action = "Replace" if previous is not None else "Import"

        def commit():
            with self.manage() as destination:
                if destination.read("data") != previous:
                    raise LaunchError("Save changed during review. Choose the file again.")
                destination.write("data", value)
            self.library.window.forget(self.key)
            self.library.refresh(f"Imported a save for {title}. Open the app to load it.")

        fields = "   ·   ".join(f"{k.capitalize()} {v:,}" for k, v in json.loads(value).items())
        self.library.confirm(f"{action} saved data for {title}?",
                             f"File: {path.name}\n{fields}\n\n"
                             "This closes every tab of this app and discards unsaved edits and results. "
                             "No native access is granted. The selected file stays unchanged.",
                             f"{action} save", commit)
