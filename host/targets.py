"""Supported target names and exact native variant selection."""
import platform
from pathlib import Path

TARGETS = {"linux-x86_64", "windows-x86_64", "macos-aarch64", "macos-x86_64"}
ADAPTERS = {"linux-x86_64": "strata-runtime"}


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
