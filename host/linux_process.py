"""Run an owned Linux process group. Only the worker signals and reaps it."""
import json
import os
import selectors
import signal
import subprocess
from threading import Event, Lock
from time import monotonic

from .targets import LaunchError

MAX_OUTPUT = 4 * 1024 * 1024
MAX_DIAGNOSTICS = 1024 * 1024
MAX_EVENTS = 128


class Cancelled(Exception):
    pass


class ProcessControl:
    def __init__(self, started=None):
        self.started = started
        self.pid = None
        self.stop = Event()
        self.lock = Lock()
        self.finished = False

    def cancel(self):
        with self.lock:
            if self.finished or self.stop.is_set():
                return False
            self.stop.set()
            return True

    def seal(self):
        # Completion wins against clicks made after the worker finished but before GTK delivery.
        with self.lock:
            self.finished = True
            return self.stop.is_set()

    def check(self):
        if self.stop.is_set():
            raise Cancelled()

    @staticmethod
    def stop_group(child):
        # The leader is still our unreaped child, so its PID cannot have been reused.
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def run(self, binary, payload, *, timeout, progress=None, admission=False, profile=None):
        self.check()
        command, env = [binary], None
        if profile is not None:
            from . import linux_sandbox
            command = linux_sandbox.command(binary, profile)
            env = {"XDG_RUNTIME_DIR": f"/run/user/{os.getuid()}", "PATH": "/usr/bin:/bin"}
        with subprocess.Popen(command, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, start_new_session=True, bufsize=0) as child:
            try:
                self.check()
                if not admission:
                    self.pid = child.pid
                    if self.started:
                        self.started()
                out, err = self.collect(child, payload, timeout, progress)
            finally:
                self.stop_group(child)
                child.wait()
                self.pid = None
            self.check()
            return subprocess.CompletedProcess(child.args, child.returncode, out, err)

    def collect(self, child, payload, timeout, progress):
        deadline = monotonic() + timeout
        output, errors, pending = bytearray(), bytearray(), bytearray()
        diagnostics = events = 0
        exited = False
        with selectors.DefaultSelector() as pipes:
            pipes.register(child.stdin, selectors.EVENT_WRITE)
            pipes.register(child.stdout, selectors.EVENT_READ)
            pipes.register(child.stderr, selectors.EVENT_READ)
            while True:
                self.check()
                if monotonic() >= deadline:
                    raise subprocess.TimeoutExpired(child.args, timeout)
                if not exited and os.waitid(os.P_PID, child.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT):
                    exited = True
                    # Do not wait for a descendant that inherited either output pipe.
                    self.stop_group(child)
                if not pipes.get_map():
                    if exited:
                        break
                    self.stop.wait(0.001)
                    continue
                # After exit, read the bytes already in the pipes without waiting for descendants.
                ready = pipes.select(0 if exited else 0.025)
                if exited and not ready:
                    break
                for key, _ in ready:
                    stream = key.fileobj
                    if stream is child.stdin:
                        try:
                            payload = payload[os.write(key.fd, payload[:4096]):]
                        except BrokenPipeError:
                            payload = b""
                        if not payload:
                            pipes.unregister(stream)
                            stream.close()
                        continue
                    chunk = os.read(key.fd, 65536)
                    if stream is child.stderr:
                        diagnostics += len(chunk)
                        if diagnostics > MAX_DIAGNOSTICS:
                            raise LaunchError("Native diagnostics exceeded 1 MiB.")
                    if not chunk:
                        pipes.unregister(stream)
                    elif stream is child.stdout:
                        if len(output) + len(chunk) > MAX_OUTPUT:
                            raise LaunchError("Native output exceeded 4 MiB.")
                        output.extend(chunk)
                    elif progress is None:
                        errors.extend(chunk)
                    else:
                        pending.extend(chunk)
                        while b"\n" in pending:
                            line, _, pending = pending.partition(b"\n")
                            try:
                                event = json.loads(line)
                                if not isinstance(event, dict):
                                    raise ValueError
                            except (ValueError, RecursionError):
                                errors.extend(line + b"\n")
                            else:
                                events += 1
                                if events > MAX_EVENTS:
                                    raise LaunchError("Too many native progress events.")
                                progress(event)
        return bytes(output), bytes(errors + pending)
