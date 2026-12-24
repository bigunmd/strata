"""Host platform detection and stable target bits for the runtime."""
import platform

TARGET_BITS = {"linux-x86_64": 1, "windows-x86_64": 2, "macos-aarch64": 4, "macos-x86_64": 8}
TARGETS = frozenset(TARGET_BITS)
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
