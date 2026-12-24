import json
import unittest
from dataclasses import replace

from host.access import Access
from host.imports import review
from host.storage import LaunchError
from lab_fixture import lab_profile


class ImportAndAccess(unittest.TestCase):
    def setUp(self):
        lab_profile(self)
        self.access = Access(self.app.manifest)
        self.modes = ["single", "multi", "cuda"]
        self.input = "256 1024 355 135\n"

    def test_import_requires_exact_bounded_fields(self):
        path = self.root / "save.json"
        good = dict(version=1, width=256, steps=1024, high=355, low=135)
        path.write_text(json.dumps(good))
        self.assertEqual(json.loads(review(path, self.app)), good)
        with self.assertRaises(LaunchError):
            review(path, replace(self.app, manifest={}))
        bad = [b"\xff", b"{", b" " * 65537, b"null", b'{"version":1,' + path.read_bytes()[1:]]
        records = [dict(good, **changes) for changes in [
            {"high": 359}, {"version": True}, {"low": 241}, {"steps": 100}, {"width": 255},
            {"version": 2}, {"low": "135"}, {"cpu": True}, {"high": 350.0}]]
        records.append({"version": 1})
        for value in bad + [json.dumps(x).encode() for x in records]:
            path.write_bytes(value)
            with self.assertRaises(LaunchError):
                review(path, self.app)

    def test_once_binds_order_input_and_consumption(self):
        action = self.access.allow(self.modes, self.input, {"cpu"}, False)
        ticket = action["ticket"]
        self.assertEqual(action["modes"], ["single", "multi"])
        self.assertFalse(self.access.tab)
        for mode, payload, key in [("multi", self.input, ticket), ("single", "changed", ticket),
                                   ("single", self.input, "other"), ("cuda", self.input, ticket)]:
            with self.assertRaises(ValueError):
                self.access.consume(mode, payload, key)
        for name in ("single", "multi"):
            self.assertEqual(self.access.consume(name, self.input, ticket), "cpu")
            with self.assertRaises(ValueError):
                self.access.consume(name, self.input, ticket)
        self.assertIsNone(self.access.ticket)

    def test_revoke_blocks_remaining_launches(self):
        action = self.access.allow(self.modes, self.input, {"cpu", "gpu"}, True)
        ticket = action["ticket"]
        self.access.consume("single", self.input, ticket)
        self.access.revoke("cpu")
        self.assertEqual(self.access.tab, {"gpu"})
        with self.assertRaises(ValueError):
            self.access.consume("multi", self.input, ticket)
        self.assertEqual(self.access.consume("cuda", self.input, ticket), "gpu")
        for names in ([], ["multi", "multi"], ["unknown"], [1], "cuda"):
            with self.assertRaises(ValueError):
                self.access.request(names, self.input)
        with self.assertRaises(ValueError):
            self.access.request(["single"], "x" * 1025)
