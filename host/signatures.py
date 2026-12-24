"""Package v2 verification. Both signatures are mandatory at both levels."""
from dataclasses import dataclass
from hashlib import sha256

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA65PublicKey

from .targets import LaunchError

V2 = b"STRATA\x00\x02"
CERT = b"STRKEYS2"
PUBLIC = 32 + 1952
SIGNATURE = 64 + 3309
MAX_KEYS = 32
MAX_CERT = len(CERT) + 1 + MAX_KEYS * PUBLIC + SIGNATURE
MAX_TRUST = PUBLIC + MAX_CERT


def check(ok, message):
    if not ok:
        raise LaunchError(message)


def verify_pair(public, signature, message):
    check(len(public) == PUBLIC and len(signature) == SIGNATURE, "Expected both publisher signatures.")
    try:
        Ed25519PublicKey.from_public_bytes(public[:32]).verify(signature[:64], message)
        MLDSA65PublicKey.from_public_bytes(public[32:]).verify(signature[64:], message)
    except (InvalidSignature, ValueError, UnsupportedAlgorithm) as exc:
        raise LaunchError("Ed25519 + ML-DSA-65 verification failed.") from exc


@dataclass(frozen=True)
class Certificate:
    raw: bytes
    keys: tuple[bytes, ...]

    @property
    def generation(self):
        return len(self.keys)

    @property
    def fingerprint(self):
        return sha256(self.keys[-1]).hexdigest()

    def follows(self, floor):
        check(self.keys[:floor.generation] == floor.keys,
              "Retired signing key or conflicting publisher history.")


def certificate(authority, raw):
    check(raw.startswith(CERT) and len(raw) > len(CERT), "Missing release certificate.")
    count = raw[len(CERT)]
    check(1 <= count <= MAX_KEYS and len(raw) == len(CERT) + 1 + count * PUBLIC + SIGNATURE,
          "Invalid release certificate length.")
    message = raw[:-SIGNATURE]
    verify_pair(authority, raw[-SIGNATURE:], message)
    keys = tuple(message[i:i+PUBLIC] for i in range(len(CERT)+1, len(message), PUBLIC))
    all_keys = (authority, *keys)
    check(len({k[:32] for k in all_keys}) == len(all_keys)
          and len({k[32:] for k in all_keys}) == len(all_keys),
          "Each generation requires two fresh release keys.")
    return Certificate(raw, keys)


def split_trust(trust):
    check(PUBLIC < len(trust) <= MAX_TRUST, "Expected a dual publisher trust file.")
    authority = trust[:PUBLIC]
    return authority, certificate(authority, trust[PUBLIC:])


def unpack(raw, trust):
    authority, floor = split_trust(trust)
    check(raw.startswith(V2) and len(raw) > len(V2) + len(CERT),
          "This publisher requires package v2 with Ed25519 + ML-DSA-65.")
    size = len(CERT) + 1 + raw[len(V2) + len(CERT)] * PUBLIC + SIGNATURE
    end = len(V2) + size
    cert = certificate(authority, raw[len(V2):end])
    cert.follows(floor)
    body = raw[end + SIGNATURE:]
    check(body, "Missing signed archive.")
    verify_pair(cert.keys[-1], raw[end:end + SIGNATURE], raw[:end] + body)
    return body, sha256(authority).hexdigest(), cert
