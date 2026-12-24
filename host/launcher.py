"""Trusted local registry and process adapter. No commands come from the UI."""
import platform
import subprocess
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = tomllib.loads((ROOT / "registry.toml").read_text(encoding="utf-8"))
TARGETS = {"linux-x86_64", "windows-x86_64", "macos-aarch64", "macos-x86_64"}
ADAPTERS = {"linux-x86_64": "strata-runtime"}
ERRORS = {
    64: "Invalid launch request.",
    65: "CPU access denied. Enable CPU access to run this app.",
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


def launch(app_id, payload, allow_cpu=False):
    _, manifest = package(app_id)
    target = native_target()
    if target not in ADAPTERS:
        raise LaunchError(f"No runtime adapter for {target}.")
    directory = ROOT / "build" / target
    runtime = directory / ADAPTERS[target]
    binary = directory / select_variant(manifest["variants"], target)
    if not runtime.is_file() or not binary.is_file():
        raise LaunchError(f"Missing native build for {target}.")
    if manifest["protocol"] != 1 or manifest["requires"] != "cpu":
        raise LaunchError("Unsupported protocol or capability.")

    # Check the exact immutable bytes that the app will receive.
    header = bytes([manifest["protocol"], 1, int(allow_cpu)])
    try:
        check = subprocess.run([runtime], input=header + payload, capture_output=True, timeout=5)
        if check.returncode:
            raise LaunchError(ERRORS.get(check.returncode, "Runtime failed."))
        return subprocess.run([binary], input=payload, capture_output=True, timeout=5)
    except subprocess.TimeoutExpired as exc:
        raise LaunchError("Process timed out.") from exc
    except OSError as exc:
        raise LaunchError(f"Launch failed: {exc}") from exc
