"""SDK-only private key handling. Keep the offline authority outside the signer home."""
from dataclasses import dataclass
from pathlib import Path
import stat

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PrivateKey

from host.packages import Store, require
from host.signatures import CERT, MAX_KEYS, V2, certificate, split_trust


@dataclass(frozen=True, repr=False)
class Pair:
    ed: Ed25519PrivateKey
    ml: MLDSA65PrivateKey

    @classmethod
    def new(cls):
        return cls(Ed25519PrivateKey.generate(), MLDSA65PrivateKey.generate())

    @classmethod
    def load(cls, path):
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                and not info.st_mode & 0o077 and info.st_size == 64,
                "Expected an owner-only dual private key.")
        raw = path.read_bytes()
        return cls(Ed25519PrivateKey.from_private_bytes(raw[:32]), MLDSA65PrivateKey.from_seed_bytes(raw[32:]))

    def private(self):
        return self.ed.private_bytes_raw() + self.ml.private_bytes_raw()

    def public(self):
        return self.ed.public_key().public_bytes_raw() + self.ml.public_key().public_bytes_raw()

    def sign(self, message):
        return self.ed.sign(message) + self.ml.sign(message)


@dataclass(frozen=True)
class Signer:
    pair: Pair
    trust: bytes

    def seal(self, body):
        _, cert = split_trust(self.trust)
        require(self.pair.public() == cert.keys[-1], "Publisher signing keys do not match this generation.")
        prefix = V2 + cert.raw
        return prefix + self.pair.sign(prefix + body) + body


def issue(home: Path, authority_file: Path, previous=None):
    """Issue a new SDK home without needing the outgoing release private keys."""
    from .package import exclusive

    require(not home.exists(), "Use a fresh SDK directory. No signing key will be replaced.")
    require(not authority_file.is_relative_to(home), "Keep the authority outside the release home.")
    if previous is None:
        authority = Pair.new()
        keys = ()
        exclusive(authority_file, authority.private())
    else:
        authority = Pair.load(authority_file)
        public, current = split_trust(previous)
        require(authority.public() == public, "Wrong publisher authority.")
        keys = current.keys
    require(len(keys) < MAX_KEYS, "Publisher generation limit reached.")
    pair = Pair.new()
    message = CERT + bytes([len(keys)+1]) + b"".join((*keys, pair.public()))
    cert = certificate(authority.public(), message + authority.sign(message))
    home.mkdir(mode=0o700, parents=True)
    exclusive(home / "private.key", pair.private())
    exclusive(Store(home / "publisher").trust, authority.public() + cert.raw)
    return cert
