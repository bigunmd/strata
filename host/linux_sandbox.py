"""Entrypoint for the shared native Linux bootstrap."""
from pathlib import Path
from uuid import uuid4

ISOLATE = Path(__file__).resolve().parents[1] / "build/linux-x86_64/strata-isolate"


def command(binary, profile):
    return [str(ISOLATE), f"--unit=strata-{uuid4().hex}.scope", profile, str(binary)]


if __name__ == "__main__":
    # Browser windows already open before the migration call this script inside their scope.
    import os
    import sys

    os.execv(ISOLATE, [ISOLATE, "--enter", *sys.argv[1:]])
