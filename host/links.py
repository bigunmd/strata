"""Narrow handoff from one loopback origin to one trusted app and profile."""
from http.client import HTTPConnection, HTTPException
from threading import Lock

from .launcher import REGISTRY
from .packages import LIMIT, require
from .targets import LaunchError


class Link:
    def __init__(self, store, release, present):
        self.store = store
        self.key = release.manifest["id"]
        require(self.key not in REGISTRY["apps"], "Reserved application ID.")
        self.digest = release.identity
        self.present = present
        self.lock = Lock()
        self.state = "idle"

    def action(self):
        return "open" if self.store.path(self.key).exists() else "install"

    def status(self):
        with self.lock:
            return {"action": self.action(), "state": self.state}

    def finish(self, state):
        with self.lock:
            self.state = state

    def submit(self, action, port):
        with self.lock:
            if self.state == "pending" or action != self.action():
                return False
            self.state = "pending"

        try:
            candidate = None
            if action == "install":
                candidate = self.download(port)
                require(candidate.identity == self.digest, "Unexpected package.")
            else:
                self.store.get(self.key)
            self.present(self, candidate, f"http://localhost:{port}")
        except (OSError, HTTPException, LaunchError):
            self.finish("failed")
        return True

    def download(self, port):
        # The listener supplies its own bound port. No user URL, proxy or redirects.
        client = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            client.request("GET", "/package.strata", headers={"Host": f"localhost:{port}"})
            with client.getresponse() as response:
                require(response.status == 200 and response.length is not None
                        and response.length <= LIMIT, "Package download rejected.")
                size = response.length
                raw = response.read(LIMIT + 1)
                require(len(raw) == size, "Incomplete package download.")
                return self.store.verify(raw)
        finally:
            client.close()
