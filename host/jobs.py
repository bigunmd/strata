"""One live native job per browser window, independent of the WebKit view."""
import base64
from concurrent.futures import ThreadPoolExecutor
from time import monotonic

from .launcher import launch


class Jobs:
    def __init__(self, dispatch, notify, store=None):
        self.store = store
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.dispatch = dispatch
        self.notify = notify
        self.sequence = 0
        self.latest = {}
        self.identities = {}
        self.active = None

    def start(self, app_id, mode, payload, cpu, gpu, identity):
        if self.active:
            raise ValueError("Another native job is running.")
        self.sequence += 1
        job = dict(id=self.sequence, mode=mode, input=payload, state="running", events=[])
        self.active = app_id
        self.latest[app_id] = job
        self.identities[app_id] = identity
        self.notify(app_id, dict(job, events=[]))
        start = monotonic()

        def progress(event):
            self.dispatch(self.progress, app_id, job, event)

        def execute():
            result = launch(app_id, payload.encode(), cpu, allow_gpu=gpu, mode=mode, progress=progress,
                            identity=identity, store=self.store)
            if result.returncode:
                reason = result.stderr.decode(errors="replace").strip()
                return {"error": reason or f"Native process exited with {result.returncode}."}
            return {"data": base64.b64encode(result.stdout).decode("ascii")}

        task = self.pool.submit(execute)
        task.add_done_callback(lambda done: self.dispatch(self.finish, app_id, job, start, done))

    def progress(self, app_id, job, event):
        job["events"].append(event)
        self.notify(app_id, {"id": job["id"], "event": event})

    def finish(self, app_id, job, start, task):
        try:
            result = task.result()
        except Exception as error:
            result = {"error": str(error)}
        self.active = None
        job.update(result, state="done", hostMs=(monotonic() - start) * 1000)
        self.notify(app_id, {key: value for key, value in job.items() if key != "events"})

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
