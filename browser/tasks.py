"""Native task details stay available above the app, the library and a closed tab."""
from time import monotonic

from gi.repository import GLib, Gtk, Pango

from host.jobs import LIVE, fraction

STATES = {"starting": "Starting", "running": "Running", "stopping": "Stopping",
          "done": "Finished", "failed": "Failed", "cancelled": "Stopped"}

STYLE = b"""
#tabs #tasks {background: transparent; color: #214559; font-weight: bold; border: none;
              box-shadow: none; text-shadow: none; border-radius: 10px; padding: 6px 14px;}
#tabs #tasks:hover, #tabs #tasks:checked {background: white;}
#tabs #tasks.live {background: #096f67; color: white;}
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


class Tasks(Gtk.Box):
    def __init__(self, window):
        super().__init__(name="manager", spacing=20, no_show_all=True)
        self.owner = window
        self.button = Gtk.ToggleButton(label="Tasks", name="tasks")
        self.button.set_tooltip_text("Native tasks in this window")
        self.button.connect("toggled", self.toggle)
        self.timer = None
        self.job_id = None

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.pack_start(body, True, True, 0)
        row = Gtk.Box(spacing=12)
        body.add(row)
        self.title = Gtk.Label(name="heading", xalign=0, ellipsize=Pango.EllipsizeMode.END)
        row.pack_start(self.title, True, True, 0)
        self.state = Gtk.Label(name="state")
        row.add(self.state)
        self.detail = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        body.add(self.detail)
        self.bar = Gtk.ProgressBar()
        body.add(self.bar)
        self.back = Gtk.Button(label="Return to app", valign=Gtk.Align.CENTER)
        self.back.connect("clicked", self.return_to_app)
        self.add(self.back)
        self.stop = self.stop_button(None)
        self.connect("destroy", self.dispose_timer)
        body.show_all()
        self.render()

    def stop_button(self, job_id):
        # A mouse press on one task must never turn into a click on the next one.
        button = Gtk.Button(label="Stop", name="stop", valign=Gtk.Align.CENTER)
        button.connect("clicked", lambda _: self.owner.jobs.cancel(job_id))
        self.add(button)
        return button

    def dispose_timer(self, *_):
        if self.timer is not None:
            GLib.source_remove(self.timer)
            self.timer = None

    def toggle(self, button):
        self.set_visible(button.get_active())
        self.render()

    def return_to_app(self, *_):
        job = self.owner.jobs.last
        if not job or job["id"] != self.job_id:
            return
        if self.owner.view is None or self.owner.app_id != job["app"] or self.owner.library.get_visible():
            if not self.owner.open_app(job["app"]):
                return
        self.button.set_active(False)

    def tick(self):
        self.render()
        return GLib.SOURCE_CONTINUE

    def render(self):
        job = self.owner.jobs.last
        live = job is not None and job["state"] in LIVE
        progress = fraction(job) if live else None
        caption = "Tasks"
        if live:
            percent = (f"{progress:.0%}" if progress is not None and job["state"] == "running"
                       else STATES[job["state"]])
            caption += "  ·  " + percent
            self.button.get_style_context().add_class("live")
        else:
            self.button.get_style_context().remove_class("live")
        self.button.set_label(caption)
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
        self.back.set_visible(job is not None)
        self.stop.set_visible(live)
        self.bar.set_visible(live)
        if not job:
            self.title.set_text("No native tasks running")
            self.detail.set_text("Start a native calculation to see it here. Web Workers run in the tab.")
            self.state.set_text("")
            return
        self.title.set_text(f"{job['title']}  ·  Native {job['device']}  ·  #{job['id']}")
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
        info = job["label"]
        if live:
            info += "  ·  Releasing resources" if job["state"] == "stopping" else "  ·  Continues when the tab closes"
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
