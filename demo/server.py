"""Optional loopback demo only. Native Strata owns review, storage and launch."""
import os
import signal
import socket
import subprocess
import sys
from contextlib import ExitStack
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread

from .site import Site

HOME = Path.home() / ".local/share"
ROOT = Path(os.environ.get("STRATA_DEMO_ROOT") or HOME / "strata-native-links")
CONTROL = ROOT / "stop.sock"
BASE = "https://bigunmd.github.io/strata/apps/square-lab/"
FIRST = "square-lab-0.1.0.strata"


class Link:
    def __init__(self, stack, port, remote, done):
        self.key = "square-lab" if remote else "pressure-lab"
        package = Path("docs/apps/square-lab") / FIRST if remote else Path("dist/pressure-lab-1.3.0.strata")
        trust = Path("build/ui/demo.pub") if remote else Path(
            os.environ.get("STRATA_PROFILE") or HOME / "strata") / "trust/local.pub"
        self.raw = package.read_bytes()
        self.lock = Lock()
        self.state = "pending"
        self.action = "install"
        self.remote = remote
        self.transfer = Path(stack.enter_context(TemporaryDirectory())) / "download.strata"
        profile = ROOT / str(port)
        profile.mkdir(mode=0o700, exist_ok=True)
        env = {k: v for k, v in os.environ.items() if not k.startswith("STRATA_")}
        env.update(STRATA_NATIVE_KEY=str(trust), STRATA_NATIVE_FIRST=str(package),
                   STRATA_NATIVE_PROFILE=str(profile), STRATA_DEMO_TRANSFER=str(self.transfer))
        if remote:
            env["STRATA_DEMO_URL"] = BASE + FIRST
        elif port == 8787 and not (profile / "native.sqlite").exists():
            env["STRATA_SEED_DEMO"] = "1"
        self.child = subprocess.Popen(["build/linux-x86_64/strata-gtk"], env=env,
                                      stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        stack.callback(self.stop)
        Thread(target=self.read, args=(done,), daemon=True).start()

    def read(self, done):
        for line in self.child.stdout:
            fields = line.decode("ascii").split()
            if len(fields) == 2 and fields[0] in ("open", "install"):
                with self.lock:
                    self.action, self.state = fields
        done.set()

    def stop(self):
        if self.child.poll() is None:
            self.child.stdin.close()
            try:
                self.child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.child.terminate()
                self.child.wait()

    def status(self):
        with self.lock:
            return dict(action=self.action, state=self.state)

    def submit(self, action, port):
        with self.lock:
            if self.state == "pending" or action != self.action:
                return False
            self.state = "pending"
            try:
                if action == "install" and not self.remote:
                    conn = HTTPConnection("127.0.0.1", port, timeout=5)
                    try:
                        conn.request("GET", "/package.strata", headers={"Host": f"localhost:{port}"})
                        with conn.getresponse() as response:
                            data = response.read(len(self.raw) + 1)
                            if response.status != 200 or data != self.raw:
                                raise ValueError("Unexpected demo release.")
                            self.transfer.write_bytes(data)
                    finally:
                        conn.close()
                self.child.stdin.write(b"I" if action == "install" else b"O")
                self.child.stdin.flush()
            except (OSError, ValueError):
                self.state = "failed"
            return True


def run(remote):
    done = Event()
    ROOT.mkdir(parents=True, mode=0o700, exist_ok=True)
    if ROOT.is_symlink() or ROOT.stat().st_uid != os.getuid() or ROOT.stat().st_mode & 0o077:
        raise SystemExit("Choose a private demo root.")
    with ExitStack() as stack:
        for port in ([8791] if remote else [8787, 8788]):
            link = Link(stack, port, remote, done)
            label = "Release demo" if remote else ("Library A" if port == 8787 else "Library B")
            site = stack.enter_context(Site(port, Path("examples") / link.key / "site",
                                            "0.1.0" if remote else "1.3.0", link, label))
            if remote:
                del site.assets["/package.strata"]
            site.start()
            stack.callback(site.shutdown)
            print(f"{site.origin}/{link.key}", flush=True)
        if not remote:
            control = stack.enter_context(socket.socket(socket.AF_UNIX))
            if CONTROL.is_socket():
                CONTROL.unlink()
            control.bind(str(CONTROL))
            stack.callback(CONTROL.unlink, missing_ok=True)
            control.listen()
            control.settimeout(0.5)
        for sig in (signal.SIGINT, signal.SIGTERM):
            signal.signal(sig, lambda *_: done.set())
        while not done.wait(0.2):
            if remote:
                continue
            try:
                with control.accept()[0] as client:
                    client.settimeout(1)
                    if client.recv(4) == b"stop":
                        done.set()
            except TimeoutError:
                pass


if __name__ == "__main__":
    if sys.argv[1:] == ["stop"]:
        with socket.socket(socket.AF_UNIX) as client:
            client.connect(str(CONTROL))
            client.sendall(b"stop")
    else:
        run(sys.argv[1:] == ["release"])
