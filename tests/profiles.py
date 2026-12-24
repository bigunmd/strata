"""No test uses the interactive user's app store or signing key."""
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from host.packages import Store


def isolated_profile(case):
    temp = tempfile.TemporaryDirectory()
    case.addCleanup(temp.cleanup)
    root = Path(temp.name)
    env = patch.dict(os.environ, {
        "STRATA_PROFILE": str(root / "profile"),
        "STRATA_SIGNING_KEY": str(root / "developer" / "key"),
        "XDG_DATA_HOME": str(root / "data"),
        "XDG_CACHE_HOME": str(root / "cache"),
        "XDG_CONFIG_HOME": str(root / "config"),
    })
    env.start()
    case.addCleanup(env.stop)
    return root, Store()
