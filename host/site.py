"""Serve fixed demo assets and a same-origin, body-free action endpoint."""
import json
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

BRAND = Path(__file__).resolve().parents[1] / "assets"


class Site(ThreadingHTTPServer):
    def __init__(self, port, folder, release, link, label):
        self.link = link
        self.info = dict(library=label, version=release.manifest["version"])
        self.token = secrets.token_urlsafe(32)
        self.assets = {
            "/" + link.key: ("text/html; charset=utf-8", (folder / "index.html").read_bytes()),
            "/strata.svg": ("image/svg+xml", (BRAND / "strata.svg").read_bytes()),
            "/favicon.ico": ("image/x-icon", (BRAND / "favicon.ico").read_bytes()),
            "/site.css": ("text/css", (folder / "site.css").read_bytes()),
            "/site.js": ("text/javascript", (folder / "site.js").read_bytes()),
            "/package.strata": ("application/octet-stream", release.raw),
        }
        super().__init__(("127.0.0.1", port), Handler)
        self.host = f"localhost:{self.server_port}"
        self.origin = "http://" + self.host

    def start(self):
        Thread(target=self.serve_forever, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    timeout = 8

    def log_message(self, *_):
        pass

    def reply(self, status, mime="text/plain", data=b""):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self'; "
                         f"img-src {self.server.origin}/strata.svg {self.server.origin}/favicon.ico; "
                         "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        return (self.headers.get_all("Host") == [self.server.host]
                and self.headers.get_all("Origin", [self.server.origin]) == [self.server.origin])

    def do_GET(self):
        if not self.allowed():
            return self.reply(403)
        if self.path == "/status":
            data = dict(self.server.link.status(), token=self.server.token, **self.server.info)
            return self.reply(200, "application/json", json.dumps(data).encode())
        if self.path in self.server.assets:
            return self.reply(200, *self.server.assets[self.path])
        self.reply(404)

    def do_POST(self):
        tokens = self.headers.get_all("X-Strata-Token", [])
        if (not self.allowed() or not self.headers.get("Origin")
                or len(tokens) != 1 or not tokens[0].isascii()
                or not secrets.compare_digest(tokens[0], self.server.token)
                or self.headers.get_all("Sec-Fetch-Site", ["same-origin"]) != ["same-origin"]):
            return self.reply(403)
        if self.path not in ("/open", "/install"):
            return self.reply(404)
        if "Transfer-Encoding" in self.headers or self.headers.get_all("Content-Length", ["0"]) != ["0"]:
            return self.reply(400)
        accepted = self.server.link.submit(self.path[1:], self.server.server_port)
        self.reply(202 if accepted else 409)
