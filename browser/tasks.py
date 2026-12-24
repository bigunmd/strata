"""One modeless task window per browser, independent of tab lifetime."""
from time import monotonic

from gi.repository import GLib, Gtk, Pango

from host.jobs import LIVE, fraction

STATES = {"starting": "Starting", "running": "Running", "stopping": "Stopping",
          "done": "Finished", "failed": "Failed", "cancelled": "Stopped"}

STYLE = b"""
#manager {background: #ffffff; border-top: 1px solid #dce6ea; border-bottom: 1px solid #d4e2e6;
          padding: 16px 28px;}
#manager label {color: #466477; font-size: 14px;}
#manager #heading {font-weight: bold; color: #16374b; font-size: 16px;}
#manager #state {font-weight: bold; color: #077268;}
#manager #state.interrupted {color: #a04332;}
#manager button {background: #e8f1f4; border: none; border-radius: 8px; padding: 9px 16px;
                 text-shadow: none; box-shadow: none;}
#manager button label {color: #1b485b; font-weight: bold;}
#manager #stop {background: #b3362d;}
#manager #stop:hover {background: #932e28;}
#manager #stop label {color: white;}
#manager #stop:disabled {background: #bd9a96;}
#manager progressbar trough {background: #e5eff1; border: none; min-height: 7px; border-radius: 5px;}
#manager progressbar progress {background: #099487; border: none; min-height: 7px; border-radius: 5px;}
"""


class Tasks(Gtk.Window):
    def __init__(self, window):
        super().__init__(title="Strata · Task Manager", transient_for=window, destroy_with_parent=True)
        self.set_default_size(620, -1)
        self.set_position(Gtk.WindowPosition.CENTER_ON_PARENT)
        self.set_icon_list(window.get_icon_list())
        self.connect("delete-event", lambda *_: self.hide_on_delete())
        self.connect("hide", self.dispose_timer)
        self.owner = window
        self.button = Gtk.Button(label="Task Manager")
        self.button.connect("clicked", lambda _: self.open())
        self.timer = None
        self.job_id = None
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14, name="manager")
        self.add(body)
        heading = Gtk.Label(label="Native tasks", xalign=0, name="heading")
        body.add(heading)
        body.add(Gtk.Separator())
        row = Gtk.Box(spacing=12)
        body.add(row)
        self.title = Gtk.Label(name="heading", xalign=0, ellipsize=Pango.EllipsizeMode.END)
        row.pack_start(self.title, True, True, 0)
        self.state = Gtk.Label(name="state")
        row.add(self.state)
        self.detail = Gtk.Label(xalign=0, wrap=True, max_width_chars=65)
        body.add(self.detail)
        self.bar = Gtk.ProgressBar()
        body.add(self.bar)
        self.back = Gtk.Button(label="Return to app", valign=Gtk.Align.CENTER)
        self.back.connect("clicked", self.return_to_app)
        self.actions = Gtk.Box(spacing=12, halign=Gtk.Align.END)
        body.add(self.actions)
        self.actions.add(self.back)
        self.stop = self.stop_button(None)
        self.connect("destroy", self.dispose_timer)
        body.show_all()
        self.render()

    def stop_button(self, job_id):
        # A mouse press on one task must never turn into a click on the next one.
        button = Gtk.Button(label="Stop", name="stop", valign=Gtk.Align.CENTER)
        button.connect("clicked", lambda _: self.owner.jobs.cancel(job_id))
        self.actions.add(button)
        return button

    def dispose_timer(self, *_):
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None

    def open(self):
        self.show()
        self.render()
        self.present()

    def return_to_app(self, *_):
        job = self.owner.jobs.last
        if job and job["id"] == self.job_id and self.owner.return_to_job(job):
            self.hide()
            self.owner.present()

    def tick(self):
        self.render()
        return GLib.SOURCE_CONTINUE

    def render(self):
        job = self.owner.jobs.last
        live = job is not None and job["state"] in LIVE
        progress = fraction(job) if live else None
        self.button.set_label("Task Manager   ·   Running" if live else "Task Manager")
        if not self.get_visible() or not live:
            self.dispose_timer()
        elif self.timer is None:
            self.timer = GLib.timeout_add(150, self.tick)
        if not self.get_visible():
            return
        job_id = job["id"] if job else None
        if self.job_id != job_id:
            self.job_id = job_id
            self.stop.destroy()
            self.stop = self.stop_button(job_id)
        self.actions.set_visible(job is not None)
        self.back.set_visible(job is not None)
        self.stop.set_visible(live)
        self.bar.set_visible(live)
        if not job:
            self.title.set_text("No native tasks running")
            self.detail.set_text("Start a native calculation to see it here. Web Workers run in the tab.")
            self.state.set_text("")
            return
        owner = self.owner.owner_of(job)
        tab_title = owner.header.label.get_text() if owner else job["title"]
        self.title.set_text(f"{tab_title}  ·  Native {job['device']}  ·  #{job['id']}")
        duration = monotonic() - job["started"] if live else job["hostMs"] / 1000
        state = STATES[job["state"]]
        if progress is not None and job["state"] == "running":
            state += f"  ·  {progress:.0%}"
        self.state.set_text(f"{state}  ·  {duration:.1f} s")
        context = self.state.get_style_context()
        if job["state"] in {"cancelled", "failed"}:
            context.add_class("interrupted")
        else:
            context.remove_class("interrupted")
        profile = "Shared GPU driver" if job["device"] == "GPU" else "CPU sandbox"
        info = f"{job['label']}  ·  {profile}"
        if live:
            if job["state"] == "stopping":
                info += "  ·  Releasing resources"
            else:
                info += "  ·  Continues when the tab closes" if owner else "  ·  Tab closed, still running"
            self.stop.set_sensitive(job["state"] != "stopping")
            if progress is None:
                self.bar.pulse()
            else:
                self.bar.set_fraction(progress)
        elif job["state"] == "failed":
            info += "  ·  " + (job["error"] or "Native execution failed").splitlines()[0]
        elif job["state"] == "cancelled":
            info += "  ·  No result saved"
        else:
            info += "  ·  Last native task in this window"
        self.detail.set_text(info)
        self.detail.set_tooltip_text(info)
