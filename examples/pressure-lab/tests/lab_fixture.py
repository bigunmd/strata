from host.launcher import REGISTRY, ROOT
from scripts.package import build, publisher, read_key
from tests.profiles import isolated_profile


def lab_profile(case, install=True):
    root, store = isolated_profile(case)
    private = root / "developer" / "key"
    publisher(private, store)
    case.key = read_key(private)
    app = build(ROOT / "examples/pressure-lab", ROOT / "build", case.key)
    case.source = root / "pressure-lab.strata"
    case.source.write_bytes(app.raw)
    case.store = store
    case.app = app
    case.root = root
    if install:
        store.install(app, REGISTRY["apps"])
