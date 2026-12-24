import json
import unittest
from http.client import HTTPConnection
from unittest.mock import Mock, patch

from host.launcher import ROOT
from host.links import Link
from host.site import Site
from lab_fixture import lab_profile
from scripts.links import profile


class LinkTests(unittest.TestCase):
    def setUp(self):
        lab_profile(self, install=False)
        self.present = Mock()
        self.link = Link(self.store, self.app, self.present)
        self.site = Site(0, ROOT / "examples/pressure-lab/site", self.app, self.link, "Test")
        self.addCleanup(self.site.server_close)
        self.site.start()
        self.addCleanup(self.site.shutdown)
        status, data = self.request("GET", "/status")
        self.assertEqual(status, 200)
        self.headers = {"Origin": self.site.origin, "X-Strata-Token": json.loads(data)["token"]}

    def request(self, method, path, headers=None, body=None):
        client = HTTPConnection("127.0.0.1", self.site.server_port, timeout=5)
        try:
            client.request(method, path, body, {"Host": self.site.host, **(headers or {})})
            response = client.getresponse()
            self.assertIsNone(response.getheader("Access-Control-Allow-Origin"))
            return response.status, response.read()
        finally:
            client.close()

    def test_preview_and_request_boundaries(self):
        for path in ["/pressure-lab", "/site.css", "/site.js", "/package.strata"]:
            self.assertEqual(self.request("GET", path)[0], 200)
        for name in ("strata.svg", "favicon.ico"):
            self.assertEqual(self.request("GET", "/" + name), (200, (ROOT / "assets" / name).read_bytes()))
            self.assertEqual(self.request("GET", "/" + name, {"Origin": "null"})[0], 403)
        for path in ["/assets/strata.svg", "/favicon.ico?path=other", "/open", "/install", "/trust/local.pub"]:
            self.assertEqual(self.request("GET", path)[0], 404)
        for headers in [{"Host": "unrelated.invalid"}, {"Origin": "null"},
                        {"Origin": "https://unrelated.invalid"}, {"Sec-Fetch-Site": "cross-site"},
                        {"X-Strata-Token": "incorrect"}]:
            self.assertEqual(self.request("POST", "/install", self.headers | headers)[0], 403)
        for key in self.headers:
            self.assertEqual(self.request("POST", "/install", {key: self.headers[key]})[0], 403)
        self.assertEqual(self.request("POST", "/install", self.headers, b"extra")[0], 400)
        self.assertEqual(self.request("POST", "/install?url=other", self.headers)[0], 404)
        self.assertEqual(self.request("POST", "/open", self.headers)[0], 409)
        self.assertEqual(self.link.status(), {"action": "install", "state": "idle"})
        self.present.assert_not_called()
        self.assertFalse(self.store.apps.exists())

    def test_verify_before_review(self):
        with patch("host.packages.native_target", return_value="macos-aarch64"):
            self.assertEqual(self.request("POST", "/install", self.headers)[0], 202)
            self.assertEqual(self.link.status()["state"], "failed")
        mime, raw = self.site.assets["/package.strata"]
        self.site.assets["/package.strata"] = mime, raw[:-8]
        self.assertEqual(self.request("POST", "/install", self.headers)[0], 202)
        self.assertEqual(self.link.status()["state"], "failed")
        self.present.assert_not_called()
        self.assertFalse(self.store.apps.exists())
        self.site.assets["/package.strata"] = mime, raw
        self.assertEqual(self.request("POST", "/install", self.headers)[0], 202)
        self.assertEqual(self.request("POST", "/install", self.headers)[0], 409)
        self.present.assert_called_once_with(self.link, self.app, self.site.origin)
        self.assertFalse(self.store.apps.exists())

    def test_open_without_download_and_independent_libraries(self):
        key = self.store.trust.read_bytes()
        seeded = profile(self.root / "seeded", key, self.app)
        self.assertFalse(self.store.apps.exists())
        self.link.store = seeded
        self.assertEqual(self.link.status()["action"], "open")
        self.site.assets.pop("/package.strata")
        self.assertEqual(self.request("POST", "/install", self.headers)[0], 409)
        self.assertEqual(self.request("POST", "/open", self.headers)[0], 202)
        self.present.assert_called_once_with(self.link, None, self.site.origin)
        seeded.remove("pressure-lab", self.app.identity)
        self.assertFalse(profile(self.root / "seeded", key, self.app).path("pressure-lab").exists())
