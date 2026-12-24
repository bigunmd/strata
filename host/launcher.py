"""Trusted local registry and process adapter. No commands come from the UI."""
import os
import subprocess
import tempfile
import tomllib
from pathlib import Path

from .linux_process import ProcessControl
from .packages import Store
from .selection import choose
from .targets import ADAPTERS, LaunchError, native_target

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "registry.toml"
REGISTRY = tomllib.loads(INDEX.read_text(encoding="utf-8")) if INDEX.exists() else {"apps": {}}


def package(app_id):
    if app_id not in REGISTRY["apps"]:
        raise LaunchError("Unknown local app.")
    folder = ROOT / REGISTRY["apps"][app_id]
    return folder, tomllib.loads((folder / "app.toml").read_text(encoding="utf-8"))


def _stream(binary, payload, progress, control, profile, timeout):
    if profile not in ("cpu", "gpu", "bundled"):
        raise LaunchError("Unknown Linux sandbox profile.")
    if control is None:
        control = ProcessControl()
    try:
        result = control.run(binary, payload, progress=progress, timeout=timeout, profile=profile)
    except OSError as error:
        raise LaunchError("Linux sandbox unavailable. Check systemd-run and Bubblewrap.") from error
    if result.returncode == 1:
        reason = result.stderr.decode(errors="replace").strip()[:300]
        raise LaunchError(f"Sandbox or native startup failed. {reason}")
    return result


def launch(app_id, payload, allow_cpu=False, *, allow_gpu=False, mode=None, progress=None,
           identity=None, store=None, control=None, instance=None):
    try:
        if control:
            control.check()
        if app_id in REGISTRY["apps"]:
            _, manifest = package(app_id)
            return _launch(manifest, None, payload, allow_cpu, allow_gpu, mode, progress, control=control)
        store = store or Store()
        with store.use(app_id) as installed:
            if ((identity is not None and installed.identity != identity)
                    or (instance and store.instance(app_id) != instance)):
                raise LaunchError("Installed app changed. Reopen it before granting access.")
            return _launch(installed.manifest, installed, payload, allow_cpu, allow_gpu, mode, progress,
                           store.apps, control)
    except subprocess.TimeoutExpired as exc:
        raise LaunchError("Process timed out.") from exc
    except OSError as exc:
        raise LaunchError(f"Launch failed: {exc}") from exc


def _launch(manifest, installed, payload, allow_cpu, allow_gpu, mode, progress, apps=None, control=None):
    target = native_target()
    if target not in ADAPTERS:
        raise LaunchError(f"No runtime adapter for {target}.")
    directory = ROOT / "build" / target
    runtime = directory / ADAPTERS[target]
    if not runtime.is_file():
        raise LaunchError(f"Missing native build for {target}.")
    if not isinstance(payload, (bytes, bytearray)):
        raise LaunchError("Invalid launch request.")
    payload = bytes(payload)
    binary = choose(runtime, manifest, installed, target, mode, allow_cpu, allow_gpu, payload, control=control)
    if installed:
        # Use a fixed filename in a private directory, only after Rattle approval.
        with tempfile.TemporaryDirectory(prefix="strata-", dir=apps) as folder:
            executable = Path(folder) / "program"
            executable.write_bytes(installed.files[binary])
            executable.chmod(0o500)
            profile = manifest["modes"][mode]["requires"]
            return _stream(executable, payload, progress, control, profile, 120)
    return _stream(binary, payload, None, control, "bundled", 5)
