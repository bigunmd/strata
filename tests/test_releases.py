"""Real TLS 1.3 loopback and signed release fixtures. No external test traffic."""
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
import socket
import ssl
from threading import Thread
import unittest
from unittest.mock import patch

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from host import transport
from host.packages import LIMIT, compare
from host.storage import Storage
from host.targets import LaunchError
from scripts.links import profile
from scripts.release_demo import PUBLIC, BASE, FIRST, FOLDER
from tests.profiles import isolated_profile


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        data = self.server.data
        self.send_response(self.server.status)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def local_tls(case, group, status=200):
    root, _ = isolated_profile(case)
    # An RSA test certificate authenticates the endpoint independently of the negotiated group.
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "demo.example")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=2)).not_valid_after(now + timedelta(hours=1))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("demo.example")]), critical=False)
            .sign(key, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    (root / "test.crt").write_bytes(cert.public_bytes(pem))
    (root / "test.key").write_bytes(key.private_bytes(
        pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(root / "test.crt", root / "test.key")
    ctx.set_groups(group)
    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    server.data = (FOLDER / FIRST).read_bytes()
    server.status = status
    Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
    case.addCleanup(server.server_close)
    case.addCleanup(server.shutdown)
    case.enterContext(patch.dict(os.environ, SSL_CERT_FILE=str(root / "test.crt"), STRATA_REQUIRE_HYBRID="0"))
    case.enterContext(patch.object(transport, "connect",
                                  lambda host: socket.create_connection(server.server_address, timeout=5)))
    return server


class Transport(unittest.TestCase):
    url = "https://demo.example/first.strata"

    def test_hybrid_and_certificate(self):
        server = local_tls(self, transport.HYBRID)
        os.environ["STRATA_REQUIRE_HYBRID"] = "1"
        result = transport.fetch(self.url, LIMIT)
        self.assertEqual((result.tls, result.group, result.raw), ("TLSv1.3", transport.HYBRID, server.data))
        with self.assertRaisesRegex(LaunchError, "certificate"):
            transport.fetch("https://other.example/first.strata", LIMIT)

    def test_classical_and_strict(self):
        local_tls(self, "X25519")
        result = transport.fetch(self.url, LIMIT)
        self.assertIn("classical", result.security)
        os.environ["STRATA_REQUIRE_HYBRID"] = "1"
        with self.assertRaisesRegex(LaunchError, "hybrid"):
            transport.fetch(self.url, LIMIT)

    def test_reject_redirect_and_oversize(self):
        server = local_tls(self, "X25519", 302)
        with self.assertRaisesRegex(LaunchError, "302"):
            transport.fetch(self.url, LIMIT)
        server.status = 200
        with self.assertRaisesRegex(LaunchError, "bounded"):
            transport.fetch(self.url, 1)

    def test_urls_and_resolution(self):
        for url in ["http://demo.example/app.strata", "https://localhost/x.strata",
                    "https://127.0.0.1/x.strata", "https://abc@xyz.example/x.strata",
                    "https://xyz.example:443/x.strata", "https://xyz.example/../x.strata",
                    "https://xyz.example/x.strata?x", "https://xyz.example/x.strata#",
                    "https://xyz.example/x.strata\n", "file:///abc.strata", None]:
            with self.subTest(url=url), self.assertRaises(LaunchError):
                transport.endpoint(url)
        local = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]
        with patch("socket.getaddrinfo", return_value=local), self.assertRaises(LaunchError):
            transport.public_addresses("demo.example")


class Releases(unittest.TestCase):
    def setUp(self):
        root, _ = isolated_profile(self)
        self.store = profile(root / "demo", PUBLIC)
        self.old = self.store.inspect(FOLDER / FIRST)
        self.new = self.store.inspect(FOLDER / "latest.strata")
        self.key = self.old.manifest["id"]
        self.store.install(self.old, {})
        self.instance = self.store.instance(self.key)
        self.storage = Storage(self.store.root, self.old)
        self.storage.write("data", "23")
        self.store.grants.change(self.key, self.old.identity, self.instance, allow=["cpu"])

    def update(self):
        self.store.update(self.key, self.old.identity, self.instance, self.new)

    def test_upgrade(self):
        for release in (self.old, self.new):
            self.assertEqual(release.manifest["updates"], BASE + "latest.strata")
        self.assertEqual(compare(self.old, self.old), "current")
        self.update()
        current = self.store.get(self.key)
        self.assertEqual(current.identity, self.new.identity)
        self.assertEqual(Storage(self.store.root, current).read("data"), "23")
        self.assertFalse(self.store.grants.for_app(current, self.store.instance(self.key)))
        with self.assertRaisesRegex(LaunchError, "older"):
            self.store.update(self.key, current.identity, self.store.instance(self.key), self.old)

    def test_busy_failed_or_stale(self):
        with self.store.use(self.key), self.assertRaisesRegex(LaunchError, "busy"):
            self.update()
        with patch("os.replace", side_effect=OSError("disk full")), self.assertRaises(OSError):
            self.update()
        self.assertEqual(self.store.get(self.key).identity, self.old.identity)
        self.assertEqual(self.storage.read("data"), "23")
        self.assertEqual(self.store.grants.for_app(self.old, self.instance), {"cpu"})
        self.store.remove(self.key, self.old.identity)
        self.store.install(self.old, {})
        with self.assertRaisesRegex(LaunchError, "changed"):
            self.update()

    def test_reject_mismatch(self):
        from dataclasses import replace
        with self.assertRaisesRegex(LaunchError, "Signature"):
            self.store.verify(self.new.raw[:-1])
        with self.assertRaisesRegex(LaunchError, "publisher"):
            compare(self.old, replace(self.new, publisher_id="other"))
        with self.assertRaisesRegex(LaunchError, "another app"):
            compare(self.old, replace(self.new, manifest={**self.new.manifest, "id": "other"}))
        with self.assertRaisesRegex(LaunchError, "same version"):
            compare(self.old, replace(self.new, manifest=self.old.manifest))
