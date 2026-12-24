"""Direct HTTPS package transport for the native host. Never follows redirects."""
from dataclasses import dataclass
from http.client import HTTPException, HTTPResponse
import ipaddress
import os
import re
import socket
import ssl
from time import monotonic
from urllib.parse import urlsplit

from .targets import LaunchError

HYBRID = "X25519MLKEM768"
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
PATH = re.compile(r"/[A-Za-z0-9._/-]+\.strata")


def endpoint(url):
    if isinstance(url, str) and url.isascii() and url.isprintable() and len(url) <= 1024:
        try:
            parts = urlsplit(url)
        except ValueError:
            parts = None
        if parts and url == "https://" + parts.netloc + parts.path:
            host = parts.netloc
            if (len(host) <= 253 and "." in host and host.split(".")[-1].isalpha()
                    and all(LABEL.fullmatch(s) for s in host.split("."))
                    and PATH.fullmatch(parts.path)
                    and all(p not in ("", ".", "..") for p in parts.path[1:].split("/"))):
                return host, parts.path
    raise LaunchError("Use a public https://host/path/app.strata URL without credentials, port or query.")


def public_addresses(host):
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    for _, _, _, _, address in addresses:
        ip = ipaddress.ip_address(address[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved or getattr(ip, "ipv4_mapped", None):
            raise LaunchError("Release hosts must resolve to public addresses.")
    return addresses


def connect(host):
    # Reuse validated socket addresses directly. TLS still authenticates the DNS name.
    for family, kind, proto, _, address in public_addresses(host)[:4]:
        sock = socket.socket(family, kind, proto)
        sock.settimeout(5)
        try:
            sock.connect(address)
            return sock
        except OSError:
            sock.close()
    raise LaunchError("Could not connect to the release host.")


def client_context(strict):
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.set_groups(HYBRID if strict else f"*{HYBRID}:*X25519:P-256:P-384")
    return ctx


@dataclass(frozen=True)
class Download:
    raw: bytes
    tls: str
    group: str

    @property
    def security(self):
        kind = "hybrid post-quantum" if self.group == HYBRID else "classical"
        return f"{self.tls} · {self.group} · {kind} key exchange"


def fetch(url, limit):
    host, path = endpoint(url)
    strict = os.environ.get("STRATA_REQUIRE_HYBRID") == "1"
    try:
        ctx = client_context(strict)
        with connect(host) as tcp, ctx.wrap_socket(tcp, server_hostname=host) as stream:
            group = stream.group()
            if strict and group != HYBRID:
                raise LaunchError("The server did not negotiate hybrid key exchange.")
            request = (f"GET {path} HTTP/1.1\r\nHost: {host}\r\nUser-Agent: Strata/1\r\n"
                       "Accept-Encoding: identity\r\nConnection: close\r\n\r\n")
            stream.sendall(request.encode("ascii"))
            with HTTPResponse(stream) as response:
                response.begin()
                sizes = response.headers.get_all("Content-Length", [])
                if (response.status != 200 or len(sizes) != 1 or not sizes[0].isdigit()
                        or "Transfer-Encoding" in response.headers or "Content-Encoding" in response.headers
                        or not 0 < int(sizes[0]) <= limit):
                    raise LaunchError(f"Expected a bounded package download without redirects (HTTP {response.status}).")
                size = int(sizes[0])
                raw = bytearray()
                deadline = monotonic() + 30
                while len(raw) < size:
                    if monotonic() >= deadline:
                        raise LaunchError("Package download timed out.")
                    chunk = response.read1(min(65536, size - len(raw)))
                    if not chunk:
                        raise LaunchError("Incomplete package download.")
                    raw.extend(chunk)
                return Download(bytes(raw), stream.version(), group)
    except ssl.SSLCertVerificationError as exc:
        raise LaunchError("The release host certificate could not be verified.") from exc
    except ssl.SSLError as exc:
        policy = " with hybrid X25519MLKEM768" if strict else ""
        raise LaunchError(f"TLS 1.3{policy} could not be established.") from exc
    except (OSError, ValueError, HTTPException) as exc:
        raise LaunchError("Could not retrieve the signed release. Check the connection.") from exc
