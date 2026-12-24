"""Trusted local registry and process adapter. No commands come from the UI."""
import json
import os
import platform
from threading import Thread
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = tomllib.loads((ROOT / "registry.toml").read_text(encoding="utf-8"))
TARGETS = {"linux-x86_64", "windows-x86_64", "macos-aarch64", "macos-x86_64"}
ADAPTERS = {"linux-x86_64": "strata-runtime"}
ERRORS = {
    64: "Invalid launch request.",
    65: "CPU access denied. Enable Native CPU in the toolbar.",
    66: "Request exceeds the runtime input limit.",
    74: "Runtime input error.",
}


class LaunchError(Exception):
    pass


def native_target():
    system = {"Linux": "linux", "Windows": "windows", "Darwin": "macos"}
    arch = {"amd64": "x86_64", "x86_64": "x86_64", "arm64": "aarch64", "aarch64": "aarch64"}
    key = f"{system.get(platform.system(), 'unknown')}-{arch.get(platform.machine().lower(), 'unknown')}"
    if key not in TARGETS:
        raise LaunchError(f"Unsupported target: {key}")
    return key


def select_variant(variants, target):
    if target not in TARGETS or target not in variants:
        raise LaunchError(f"No app build for {target}.")
    name = variants[target]
    if not name or Path(name).name != name or name in {".", ".."}:
        raise LaunchError("Expected a local binary name.")
    return name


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


def launch(app_id, payload, allow_cpu=False, *, allow_gpu=False, mode=None, progress=None):
    _, manifest = package(app_id)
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
    if not runtime.is_file() or not binary.is_file():
        raise LaunchError(f"Missing native build for {target}.")

    # Check the exact immutable bytes that the app will receive.
    requested, granted = (1, allow_cpu) if capability == "cpu" else (2, allow_gpu)
    header = bytes([version, requested, requested if granted else 0])
    try:
        check = subprocess.run([runtime], input=header + payload, capture_output=True, timeout=5)
        if check.returncode:
            if check.returncode == 65 and capability == "gpu":
                raise LaunchError("GPU access denied. Enable Native GPU in the toolbar.")
            raise LaunchError(ERRORS.get(check.returncode, "Runtime failed."))
        if version == 2:
            return _stream(binary, payload, progress)
        return subprocess.run([binary], input=payload, capture_output=True, timeout=5)
    except subprocess.TimeoutExpired as exc:
        raise LaunchError("Process timed out.") from exc
    except OSError as exc:
        raise LaunchError(f"Launch failed: {exc}") from exc
