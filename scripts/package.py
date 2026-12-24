"""Local developer tools. The browser never imports a private key."""
import argparse
import io
import os
import stat
import tomllib
import zipfile
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from host.packages import MAGIC, Store, contents, require, verify
from host.targets import LaunchError, native_target
from scripts.signing import Signer


def exclusive(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
        out.write(data)


def publisher(private_path, store):
    if not private_path.exists():
        require(not store.trust.exists(), "A trusted publisher already exists. Refusing to replace it.")
        exclusive(private_path, Ed25519PrivateKey.generate().private_bytes_raw())
    key = read_key(private_path)
    public = key.public_key().public_bytes_raw()
    if not store.trust.exists():
        exclusive(store.trust, public)
    require(store.trust.read_bytes() == public, "A different publisher is already trusted.")


def read_key(path):
    require(path.is_file() and not path.is_symlink() and not stat.S_IMODE(path.stat().st_mode) & 0o077,
            "Expected a private signing key with owner-only access. Run make publisher first.")
    return Ed25519PrivateKey.from_private_bytes(path.read_bytes())


def build(source, binaries, key):
    config = (source / "app.toml").read_bytes()
    manifest = tomllib.loads(config.decode())
    target = native_target()
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for name in sorted(contents(manifest, target)):
            path = binaries / name[4:] if name.startswith("bin/") else source / name
            require(path.is_file() and not path.is_symlink(), f"Missing build input: {name}")
            archive.writestr(zipfile.ZipInfo(name), config if name == "app.toml" else path.read_bytes())
    body = stream.getvalue()
    if isinstance(key, Signer):
        return verify(key.seal(body), key.trust, target)
    raw = MAGIC + key.sign(MAGIC + body) + body
    return verify(raw, key.public_key().public_bytes_raw(), target)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", nargs="?", type=Path, help="Directory containing app.toml")
    parser.add_argument("--publisher", action="store_true")
    parser.add_argument("--binaries", type=Path, default=Path("build"))
    parser.add_argument("--output", type=Path, default=Path("dist"))
    args = parser.parse_args()
    private = Path(os.environ.get("STRATA_SIGNING_KEY") or
                   Path.home() / ".local/share/strata-developer/publisher.key")
    if args.publisher:
        store = Store()
        publisher(private, store)
        print(f"Local publisher trusted at {store.trust}")
        return
    if not args.source:
        parser.error("Choose an app source directory.")
    package = build(args.source, args.binaries, read_key(private))
    app = package.manifest
    path = args.output / f"{app['id']}-{app['version']}.strata"
    if path.exists():
        require(not path.is_symlink() and path.read_bytes() == package.raw,
                f"{path} differs. Bump the app version or choose another output directory.")
    else:
        exclusive(path, package.raw)
    print(f"{path.resolve()} ({len(package.raw)} bytes, publisher {package.publisher})")


if __name__ == "__main__":
    try:
        main()
    except (LaunchError, OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc
