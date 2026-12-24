"""Encode host facts for Rattle. Only this process holds executable references."""
import subprocess
from pathlib import Path

from .packages import BINARY, NAME
from .targets import ADAPTERS, TARGET_BITS, LaunchError

FRAME = 3
MAX_ROWS = 64
CAPABILITIES = {"cpu": 1, "gpu": 2}
ERRORS = {
    64: "Invalid launch request.",
    65: "CPU access denied.",
    66: "Request exceeds the runtime input limit.",
    67: "GPU access denied.",
    68: "Unsupported app mode.",
    69: "No app build for {target}.",
    70: "No runtime adapter for {target}.",
    71: "Missing native build for {target}.",
    72: "Unsupported target: {target}.",
    73: "Ambiguous native variant.",
    74: "Runtime I/O error.",
}


def _name(value):
    if value is None:
        return b"\0"
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise LaunchError("Invalid app mode name.")
    return bytes([len(value)]) + value.encode("ascii")


def _catalog(manifest, installed, build):
    """Bind every declared row in manifest order, without filtering by mode or OS."""
    if installed is None:
        modes = [(None, manifest)]
    else:
        modes = manifest["modes"].items()
    rows = bytearray()
    files = []
    for mode, entry in modes:
        label = _name(mode)
        for platform, binary in entry["variants"].items():
            if len(files) >= MAX_ROWS:
                raise LaunchError("Too many native variants.")
            if platform not in TARGET_BITS or not isinstance(binary, str) or not BINARY.fullmatch(binary):
                raise LaunchError("Invalid native variant.")
            if installed is None:
                ref = build / platform / binary
                present = ref.is_file() and not ref.is_symlink()
            else:
                ref = f"bin/{platform}/{binary}"
                present = ref in installed.files
            rows.extend(label)
            rows.extend((TARGET_BITS[platform], CAPABILITIES.get(entry["requires"], 0), present))
            files.append((platform, ref if present else None))
    return rows, files


def choose(runtime: Path, manifest, installed, target, mode, cpu, gpu, payload, control=None):
    if type(cpu) is not bool or type(gpu) is not bool:
        raise LaunchError("Invalid native grants.")
    requested = _name(mode)
    rows, files = _catalog(manifest, installed, runtime.parent.parent)
    adapters = sum(TARGET_BITS[key] for key in ADAPTERS)
    grants = int(cpu) | (int(gpu) << 1)
    header = bytes((FRAME, manifest["protocol"], TARGET_BITS[target], adapters, grants, len(files)))
    # One extra byte is sufficient for an oversize refusal. Never truncate an approved input.
    data = payload[:1025]
    frame = header + requested + rows + len(data).to_bytes(2, "little") + data
    if control:
        result = control.run(runtime, frame, timeout=5, admission=True)
    else:
        result = subprocess.run([runtime], input=frame, capture_output=True, timeout=5)
    if result.returncode:
        message = ERRORS.get(result.returncode, "Runtime failed.")
        raise LaunchError(message.format(target=target))
    reply = result.stdout
    if len(reply) != 2 or reply[0] != FRAME or not 1 <= reply[1] <= len(files):
        raise LaunchError("Invalid runtime selection.")
    platform, ref = files[reply[1] - 1]
    if platform != target:
        raise LaunchError("Runtime returned a foreign executable.")
    if ref is None:
        raise LaunchError("Runtime returned an unavailable executable.")
    return ref
