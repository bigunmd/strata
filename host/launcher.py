"""Trusted local registry and process adapter. No commands come from the UI."""
import json
import os
import subprocess
import tempfile
import tomllib
from threading import Thread
from pathlib import Path

from .packages import Store
from .targets import ADAPTERS, TARGETS, LaunchError, native_target, select_variant

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "registry.toml"
REGISTRY = tomllib.loads(INDEX.read_text(encoding="utf-8")) if INDEX.exists() else {"apps": {}}
ERRORS = {
    64: "Invalid launch request.",
    65: "CPU access denied. Enable Native CPU in the toolbar.",
    66: "Request exceeds the runtime input limit.",
    74: "Runtime input error.",
}


def package(app_id):
    if app_id not in REGISTRY["apps"]:
        raise LaunchError("Unknown local app.")
    folder = ROOT / REGISTRY["apps"][app_id]
    return folder, tomllib.loads((folder / "app.toml").read_text(encoding="utf-8"))


def _stream(binary, payload, progress):
    # Only registered local programs can produce events. Drain the progress
    # pipe in parallel so a large stdout field cannot block the simulation.
    reader, writer = os.pipe()
    errors = []

    def drain():
        with os.fdopen(reader, "rb") as stream:
            for line in stream:
                try:
                    event = json.loads(line)
                    if not isinstance(event, dict):
                        raise ValueError
                except ValueError:
                    errors.append(line)
                else:
                    if progress:
                        progress(event)

    thread = Thread(target=drain)
    thread.start()
    try:
        result = subprocess.run([binary], input=payload, stdout=subprocess.PIPE,
                                stderr=writer, timeout=120)
    finally:
        os.close(writer)
        thread.join()
    result.stderr = b"".join(errors)
    return result


def launch(app_id, payload, allow_cpu=False, *, allow_gpu=False, mode=None, progress=None,
           identity=None, store=None):
    try:
        if app_id in REGISTRY["apps"]:
            _, manifest = package(app_id)
            return _launch(manifest, None, payload, allow_cpu, allow_gpu, mode, progress)
        store = store or Store()
        with store.use(app_id) as installed:
            if identity is not None and installed.identity != identity:
                raise LaunchError("Installed app changed. Reopen it before granting access.")
            return _launch(installed.manifest, installed, payload, allow_cpu, allow_gpu, mode, progress,
                           store.apps)
    except subprocess.TimeoutExpired as exc:
        raise LaunchError("Process timed out.") from exc
    except OSError as exc:
        raise LaunchError(f"Launch failed: {exc}") from exc


def _launch(manifest, installed, payload, allow_cpu, allow_gpu, mode, progress, apps=None):
    target = native_target()
    if target not in ADAPTERS:
        raise LaunchError(f"No runtime adapter for {target}.")
    directory = ROOT / "build" / target
    runtime = directory / ADAPTERS[target]
    version = manifest["protocol"]
    if version == 1 and mode is None:
        entry = manifest
    elif version == 2 and mode in manifest["modes"]:
        entry = manifest["modes"][mode]
    else:
        raise LaunchError("Unsupported app mode.")
    capability = entry["requires"]
    if capability not in ("cpu", "gpu"):
        raise LaunchError("Unsupported capability.")
    binary = directory / select_variant(entry["variants"], target)
    if not runtime.is_file() or (installed is None and not binary.is_file()):
        raise LaunchError(f"Missing native build for {target}.")

    # Check the exact immutable bytes that the app will receive.
    requested, granted = (1, allow_cpu) if capability == "cpu" else (2, allow_gpu)
    header = bytes([version, requested, requested if granted else 0])
    check = subprocess.run([runtime], input=header + payload, capture_output=True, timeout=5)
    if check.returncode:
        if check.returncode == 65 and capability == "gpu":
            raise LaunchError("GPU access denied. Enable Native GPU in the toolbar.")
        raise LaunchError(ERRORS.get(check.returncode, "Runtime failed."))
    if installed:
        # Use a fixed filename in a private directory, only after Rattle approval.
        with tempfile.TemporaryDirectory(prefix="strata-", dir=apps) as folder:
            executable = Path(folder) / "program"
            executable.write_bytes(installed.files[f"bin/{target}/{binary.name}"])
            executable.chmod(0o500)
            return _stream(executable, payload, progress)
    return subprocess.run([binary], input=payload, capture_output=True, timeout=5)
