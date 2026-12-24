"""Strata SDK v1 developer CLI. No project-supplied build scripts or shell commands."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib

SDK = Path(__file__).resolve().parent
ROOT = SDK.parent
sys.path.insert(0, str(ROOT))
from host.launcher import REGISTRY, launch
from host.key_policy import trusted
from host.signatures import unpack, split_trust
from scripts.signing import Pair, Signer, issue
from host.packages import INCLUDE, NAME, SDK_VERSION, Store, contents, require
from host.targets import LaunchError, native_target
from scripts.package import build, exclusive, publisher, read_key

CONTRACT = json.loads((SDK / "v1/contract.json").read_text())


class Error(Exception):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Error("USAGE", message)


def arguments():
    parser = Parser(prog="strata", description="Build and try a trusted local Rattle app.")
    parser.add_argument("--json", action="store_true", help="Emit one result object on stdout")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("contract", help="Print the machine-readable SDK contract")
    create = commands.add_parser("new", help="Create a project in a new directory")
    create.add_argument("source", type=Path)
    create.add_argument("--id", default="square-lab")
    init = commands.add_parser("publisher", help="Initialize a separate local SDK publisher")
    init.add_argument("--authority", type=Path, help="Create a new offline authority file and a v2 publisher")
    rotate = commands.add_parser("rotate", help="Certify fresh release keys in a new SDK home")
    rotate.add_argument("--authority", type=Path, required=True)
    rotate.add_argument("--out", type=Path, required=True)
    resign = commands.add_parser("resign", help="Sign unchanged files with the next release keys")
    resign.add_argument("package", type=Path)
    resign.add_argument("--from-home", type=Path, required=True)
    resign.add_argument("--output", type=Path, required=True)
    for name in ("check", "build"):
        commands.add_parser(name).add_argument("source", type=Path)
    for name in ("verify", "test", "preview"):
        command = commands.add_parser(name)
        command.add_argument("package", type=Path)
        if name == "test":
            command.add_argument("--cases", required=True, type=Path)
            command.add_argument("--allow-cpu", required=True, action="store_true")
    return parser.parse_args()


def require_v1(app):
    if type(app.get("sdk")) is not int or app["sdk"] != SDK_VERSION:
        raise Error("VERSION", f"Unsupported or missing sdk. Expected {SDK_VERSION}.")
    if any(type(app.get(k)) is not int or app[k] != v for k, v in (("actions", 1), ("protocol", 2))):
        raise Error("VERSION", "SDK v1 requires protocol = 2 and actions = 1.")


def checked(source):
    app = tomllib.loads((source / "app.toml").read_text())
    require_v1(app)
    require(native_target() == CONTRACT["target"], "The SDK builder needs Linux x86-64.")
    files = contents(app, native_target())
    require(app["id"] not in REGISTRY["apps"], "This ID belongs to a bundled app.")
    require(len(app["modes"]) == 1, "The v1 Rattle builder accepts one CPU mode.")
    mode = next(iter(app["modes"].values()))
    require(mode["requires"] == "cpu" and set(mode["variants"]) == {native_target()},
            "The v1 Rattle builder targets Linux x86-64 CPU only.")
    require("strata.js" in app["resources"], "Declare the SDK bridge strata.js.")
    for name in files | {"src/main.rt"}:
        if name.startswith("bin/"):
            continue
        path = source / name
        require(path.is_file() and not path.is_symlink(), f"Missing regular file: {name}")
    require(not (source / "src").is_symlink(), "Expected a local src directory.")
    bridge = (source / "strata.js").read_bytes()
    original = "b05cd45969a4b87f99ac135ce60a4919eab7884ae169eab6b48a198293d652b8"
    require(bridge == (SDK / "starter/strata.js").read_bytes()
            or ("updates" not in app and hashlib.sha256(bridge).hexdigest() == original),
            "Bridge mismatch. Copy the matching sdk/starter/strata.js.")
    includes = INCLUDE.findall((source / "index.html").read_text())
    require(sorted(includes) == sorted(app["resources"]), "Include every declared CSS or JS resource exactly once.")
    return app


def compile_package(source, app, key):
    binary = next(iter(app["modes"].values()))["variants"][native_target()]
    (ROOT / "build").mkdir(exist_ok=True)
    with TemporaryDirectory(dir=ROOT / "build", prefix="sdk-") as tmp:
        work = Path(tmp)
        for file in (source / "src").rglob("*.rt"):
            require(file.is_file() and not file.is_symlink() and file.resolve().is_relative_to(source / "src"),
                    "Use local regular Rattle sources.")
            dest = work / file.relative_to(source)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, dest)
        result = subprocess.run(["bash", "scripts/build.sh", str(work.relative_to(ROOT)), binary, str(work)],
                                cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if result.returncode:
            raise Error("BUILD", result.stdout.decode(errors="replace")[-2400:])
        package = build(source, work, key)
    require(package.manifest == app, "Manifest changed during build.")
    path = source / "dist" / f"{app['id']}-{app['version']}.strata"
    require(not path.parent.is_symlink(), "Expected a local dist directory.")
    if path.exists():
        if package.cert and path.is_file() and not path.is_symlink():
            # ML-DSA signing is randomized. Reuse an already verified identical release.
            from host.packages import verify, LIMIT
            with path.open("rb") as stream:
                previous = verify(stream.read(LIMIT+1), key.trust, native_target())
            if previous.files == package.files and previous.cert.keys == package.cert.keys:
                return path
        if path.is_symlink() or path.read_bytes() != package.raw:
            raise Error("EXISTS", "Different artifact already exists. Increment version in app.toml.")
    else:
        exclusive(path, package.raw)
    return path


def test_cases(store, app, path):
    cases = json.loads(path.read_text())
    require(isinstance(cases, list) and 1 <= len(cases) <= CONTRACT["cases"]["max"],
            "Expected a list of 1–64 cases.")
    for i, case in enumerate(cases, 1):
        require(isinstance(case, dict) and set(case) == {"mode", "input", "stdout", "exit"}
                and all(isinstance(case[k], str) for k in ("input", "stdout", "mode"))
                and type(case["exit"]) is int and case["mode"] in app.manifest["modes"]
                and 1 <= len(case["input"].encode()) <= CONTRACT["limits"]["input_utf8_bytes"],
                f"Invalid case {i}.")
    key = app.manifest["id"]
    for i, case in enumerate(cases, 1):
        result = launch(key, case["input"].encode(), True, mode=case["mode"], identity=app.identity,
                        instance=store.instance(key), store=store)
        if result.returncode != case["exit"] or result.stdout != case["stdout"].encode():
            raise Error("TEST", f"Case {i} failed. Exit {result.returncode}, stdout {len(result.stdout)} bytes.")
    return {"passed": len(cases)}


def execute(args):
    cmd = args.command
    if cmd == "contract":
        return CONTRACT
    if cmd == "new":
        require(NAME.fullmatch(args.id) and args.id not in {"library", *REGISTRY["apps"]}, "Invalid app ID.")
        if args.source.exists():
            raise Error("EXISTS", "Choose a new directory. Existing projects are never overwritten.")
        shutil.copytree(SDK / "starter", args.source, ignore=shutil.ignore_patterns("dist", "__pycache__"))
        config = args.source / "app.toml"
        config.write_text(config.read_text().replace('id = "square-lab"', f'id = "{args.id}"'))
        return {"source": str(args.source.resolve()), "id": args.id}
    home = Path(os.environ.get("STRATA_SDK_HOME") or Path.home()/".local/share/strata-sdk/v1").resolve()
    developer = Store(home / "publisher")
    private = home / "private.key"
    if cmd == "rotate" or (cmd == "publisher" and args.authority):
        target = args.out.resolve() if cmd == "rotate" else home
        authority = args.authority.absolute()
        require(not authority.is_symlink() and not authority.resolve().is_relative_to(ROOT)
                and not target.is_relative_to(ROOT) and not authority.resolve().is_relative_to(target)
                and not authority.resolve().is_relative_to(home),
                "Keep the authority separate from the SDK homes and checkout.")
        if cmd == "rotate":
            require(not target.is_relative_to(home), "Choose a separate new SDK home.")
        cert = issue(target, authority, trusted(developer) if cmd == "rotate" else None)
        return {"format": 2, "generation": cert.generation, "signer": cert.fingerprint,
                "home": str(target), "trust": str(Store(target / "publisher").trust)}
    if cmd == "publisher":
        require(not home.is_relative_to(ROOT), "Choose an SDK home outside the checkout.")
        publisher(private, developer)
        return {"publisher": "ready", "scope": "SDK only"}
    if cmd in ("build", "check"):
        source = args.source.resolve()
        app = checked(source)
        if cmd == "check":
            return {"id": app["id"], "version": app["version"], "target": native_target()}
        if not private.is_file() or not developer.trust.is_file():
            raise Error("TRUST", "Initialize a dedicated SDK publisher with strata publisher.")
        require(not home.is_relative_to(source), "Keep publisher files outside the app.")
        trust = trusted(developer)
        if len(trust) == 32:
            key = read_key(private)
            require(key.public_key().public_bytes_raw() == trust,
                    "SDK publisher mismatch. Check STRATA_SDK_HOME.")
        else:
            key = Signer(Pair.load(private), trust)
        path = compile_package(source, app, key)
    elif cmd == "resign":
        old = Store(args.from_home.resolve() / "publisher")
        original = old.inspect(args.package)
        require_v1(original.manifest)
        trust = trusted(developer)
        root, current = split_trust(trust)
        require(original.cert and original.publisher_id == hashlib.sha256(root).hexdigest(),
                "Choose the same dual publisher.")
        current.follows(original.cert)
        require(current.generation > original.cert.generation, "Choose a newer SDK home.")
        body, _, _ = unpack(original.raw, trusted(old))
        raw = Signer(Pair.load(private), trust).seal(body)
        replacement = developer.verify(raw)
        require(replacement.files == original.files, "Content changed during key rotation.")
        path = args.output
        require(path.suffix == ".strata", "Choose a .strata output file.")
        exclusive(path, raw)
    else:
        path = args.package
    if not developer.trust.is_file():
        raise Error("TRUST", "The SDK publisher is not initialized.")
    try:
        app = developer.inspect(path)
    except LaunchError as err:
        raise Error("VERSION" if "Unsupported Strata SDK" in str(err) else "VERIFY", str(err)) from err
    require_v1(app.manifest)
    info = {"id": app.manifest["id"], "version": app.manifest["version"], "package": str(path.resolve()),
            "sha256": app.identity, "publisher": app.publisher_id}
    info.update(format=2 if app.cert else 1, generation=app.cert.generation if app.cert else 0,
                signer=app.cert.fingerprint if app.cert else app.publisher_id)
    if cmd in ("verify", "build", "resign"):
        return info
    # Verification never grants native access. Test and preview use a temporary library.
    with TemporaryDirectory(prefix="strata-sdk-") as tmp:
        store = Store(Path(tmp))
        exclusive(store.trust, trusted(developer))
        store.install(app, REGISTRY["apps"])
        if cmd == "test":
            return {**info, **test_cases(store, app, args.cases)}
        from browser.window import Browser, Gtk
        if not Gtk.init_check()[0]:
            raise Error("IO", "Preview requires a graphical Linux display.")
        window = Browser(store)
        window.set_title("Strata Browser · SDK preview")
        window.connect("destroy", Gtk.main_quit)
        window.show_all()
        require(window.open_app(info["id"]), "Could not open preview.")
        Gtk.main()
    return info


def main():
    machine = "--json" in sys.argv[1:]
    try:
        result = execute(arguments())
        reply = {"ok": True, "sdk": SDK_VERSION, "result": result}
    except (Error, LaunchError, OSError, ValueError, TypeError, KeyError) as err:
        code = "IO" if isinstance(err, OSError) else "INVALID"
        reply = {"ok": False, "sdk": SDK_VERSION, "error": {"code": getattr(err, "code", code), "message": str(err)}}
    if machine:
        print(json.dumps(reply, ensure_ascii=False))
    elif reply["ok"]:
        print(json.dumps(result, indent=2))
    else:
        print(f"{reply['error']['code']}: {reply['error']['message']}", file=sys.stderr)
    return 0 if reply["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
