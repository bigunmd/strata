"""One active native process per window, with UI updates confined to the GTK thread."""
import base64
from concurrent.futures import ThreadPoolExecutor
from time import monotonic
from typing import NamedTuple

from .launcher import launch
from .linux_process import Cancelled, ProcessControl

LIVE = {"starting", "running", "stopping"}


def fraction(job):
    values = (event.get("fraction") for event in job["events"])
    return max((n for n in values if type(n) in (int, float) and 0 <= n <= 1), default=None)


class Route(NamedTuple):
    identity: str | None
    instance: tuple | None
    owner: int | None


class Jobs:
    def __init__(self, dispatch, notify, store=None):
        self.store = store
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.dispatch = dispatch
        self.notify = notify
        self.sequence = 0
        self.latest = {}
        self.routes = {}
        self.active = self.control = None
        self.closed = False

    @property
    def last(self):
        return max(self.latest.values(), key=lambda job: job["id"], default=None)

    def for_installation(self, key, identity, instance):
        route = self.routes.get(key)
        if route and route.identity == identity and route.instance == instance:
            return self.latest[key]

    def for_tab(self, key, uid):
        route = self.routes.get(key)
        if route and route.owner == uid:
            return self.latest[key]

    def attach(self, key, uid):
        self.routes[key] = self.routes[key]._replace(owner=uid)

    def forget(self, key):
        if self.active != key:
            self.latest.pop(key, None)
            self.routes.pop(key, None)

    def start(self, app_id, mode, payload, cpu, gpu, identity, *, title, label, owner=None, instance=None):
        if self.active or self.closed:
            raise ValueError("Another native job is running or the window is closing.")
        self.sequence += 1
        job = dict(id=self.sequence, app=app_id, mode=mode, input=payload, state="starting",
                   title=title, label=label, device="GPU" if gpu else "CPU",
                   events=[], started=monotonic())
        self.active = app_id
        self.latest[app_id] = job
        self.routes[app_id] = Route(identity, instance, owner)
        control = self.control = ProcessControl(lambda: self.dispatch(self.started, job))
        self.notify(app_id, dict(job, events=[]))

        def progress(event):
            self.dispatch(self.progress, job, event)

        def execute():
            try:
                result = launch(app_id, payload.encode(), cpu, allow_gpu=gpu, mode=mode,
                                progress=progress, identity=identity, store=self.store, control=control,
                                instance=instance)
                if result.returncode:
                    reason = result.stderr.decode(errors="replace").strip()
                    outcome = dict(state="failed", code=result.returncode,
                                   error=reason or f"Native process exited with {result.returncode}.")
                elif mode is None:
                    outcome = dict(state="done", code=0, output=result.stdout.decode(errors="replace"))
                else:
                    outcome = dict(state="done", data=base64.b64encode(result.stdout).decode("ascii"))
            except Cancelled:
                outcome = {}
            except Exception as error:
                outcome = dict(state="failed", error=str(error))
            if control.seal():
                outcome = dict(state="cancelled", error="Native task stopped.")
            outcome["hostMs"] = (monotonic() - job["started"]) * 1000
            return outcome

        task = self.pool.submit(execute)
        task.add_done_callback(lambda done: self.dispatch(self.finish, job, done.result()))
        return job["id"]

    def current(self, job):
        return not self.closed and self.latest.get(self.active) is job

    def started(self, job):
        if self.current(job) and job["state"] == "starting":
            job["state"] = "running"
            self.notify(job["app"], {"id": job["id"], "state": "running"})

    def progress(self, job, event):
        if self.current(job) and job["state"] == "running":
            job["events"].append(event)
            self.notify(job["app"], {"id": job["id"], "event": event})

    def cancel(self, job_id):
        job = self.latest.get(self.active)
        if not job or job["id"] != job_id or not self.control.cancel():
            return False
        job["state"] = "stopping"
        self.notify(job["app"], {"id": job_id, "state": "stopping"})
        return True

    def finish(self, job, outcome):
        if not self.current(job):
            return
        self.active = self.control = None
        job.update(outcome)
        if job["state"] != "done":
            job["events"].clear()
        self.notify(job["app"], {key: value for key, value in job.items() if key != "events"})

    def close(self):
        self.closed = True
        if self.control:
            self.control.cancel()
        self.pool.shutdown(wait=True)
        self.active = self.control = None
        self.latest.clear()
        self.routes.clear()
