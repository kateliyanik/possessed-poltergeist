"""Tests for Poltergeist. Run: python3 -m unittest discover -s tests -v

Set POLTERGEIST_TEST_URL=https://your-server to also haunt a real PossessionKit server.
"""
import asyncio
import json
import os
import random
import sys
import tempfile
import threading
from datetime import datetime, timezone
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
os.environ["POLTERGEIST_DATA"] = tempfile.mkdtemp(prefix="poltergeist-test-")

import haunt  # noqa: E402
import server  # noqa: E402
import morning  # noqa: E402
import store as store_mod  # noqa: E402


class FrameTests(unittest.TestCase):
    def test_client_frames_are_masked_and_round_trip(self):
        for size in (0, 5, 125, 126, 300, 70000):
            payload = os.urandom(size)
            frame = haunt.encode_frame(0x2, payload, mask_key=b"\x01\x02\x03\x04")
            self.assertEqual(frame[0], 0x82)  # fin + binary
            self.assertTrue(frame[1] & 0x80, "the mask bit must be set")

            async def parse():
                r = asyncio.StreamReader()
                r.feed_data(frame)
                r.feed_eof()
                return await haunt.read_frame(r)

            opcode, data, fin = asyncio.run(parse())
            self.assertEqual((opcode, data, fin), (0x2, payload, True))

    def test_unmasked_server_frames_are_read(self):
        async def parse():
            r = asyncio.StreamReader()
            r.feed_data(bytes([0x81, 5]) + b"hello")
            return await haunt.read_frame(r)

        self.assertEqual(asyncio.run(parse()), (0x1, b"hello", True))


class HelperTests(unittest.TestCase):
    def test_percentile_is_within_the_data_and_ordered(self):
        rng = random.Random(1)
        for _ in range(200):
            values = [rng.uniform(0, 1000) for _ in range(rng.randint(1, 60))]
            p50, p95, p99 = (haunt.percentile(values, p) for p in (50, 95, 99))
            self.assertTrue(min(values) <= p50 <= p95 <= p99 <= max(values))
        self.assertIsNone(haunt.percentile([], 50))
        self.assertEqual(haunt.summarize([])["count"], 0)

    def test_base_urls(self):
        self.assertEqual(haunt.base_urls("https://x.example/"), ("https://x.example", "wss://x.example/ws"))
        self.assertEqual(haunt.base_urls("localhost:8787"), ("http://localhost:8787", "ws://localhost:8787/ws"))
        for bad in ("ftp://x", "", "http://", "javascript:alert(1)"):
            with self.assertRaises(ValueError, msg=bad):
                haunt.base_urls(bad)

    def test_verdict(self):
        ok = haunt.make_check("a", True, "")
        warn = haunt.make_check("b", False, "", severity="warn")
        fail = haunt.make_check("c", False, "")
        self.assertEqual(haunt.verdict_of([ok]), "pass")
        self.assertEqual(haunt.verdict_of([ok, warn]), "warn")
        self.assertEqual(haunt.verdict_of([ok, warn, fail]), "fail")
        self.assertEqual(haunt.verdict_of([]), "pass")

    def test_compare_reports_names_what_got_worse(self):
        old = {"checks": [{"name": "reconnect", "ok": True, "detail": ""}], "metrics": {"relay": {"p95": 100, "lossPct": 0}}}
        new = {"checks": [{"name": "reconnect", "ok": False, "detail": "no epoch"}], "metrics": {"relay": {"p95": 400, "lossPct": 2}}}
        notes = haunt.compare_reports(old, new)
        self.assertEqual(len(notes), 3)
        self.assertTrue(any("reconnect" in n for n in notes))
        self.assertEqual(haunt.compare_reports(old, old), [])
        self.assertEqual(haunt.compare_reports(None, new), [])
        # a small rise is not news
        small = {"checks": [], "metrics": {"relay": {"p95": 120, "lossPct": 0}}}
        self.assertEqual(haunt.compare_reports(old, small), [])


class ConfigTests(unittest.TestCase):
    def test_valid_and_invalid_settings(self):
        cfg, why = store_mod.clean_config({"target": "https://x.example", "phones": 30, "seconds": 5, "schedule": {"enabled": False, "hour": 4}})
        self.assertEqual(why, "")
        self.assertEqual((cfg["phones"], cfg["seconds"], cfg["schedule"]), (30, 5, {"enabled": False, "hour": 4}))
        for bad in (
            {"target": "ftp://x"},
            {"target": "https://user:pw@x.example"},
            {"target": "x" * 301},
            {"target": 5},
            {"phones": 1},
            {"phones": 201},
            {"phones": True},
            {"phones": "30"},
            {"seconds": 0},
            {"schedule": {"hour": 24}},
            {"schedule": {"enabled": "yes"}},
            {"schedule": 3},
            [],
            "x",
        ):
            self.assertIsNone(store_mod.clean_config(bad)[0], bad)

    def test_fuzz_never_raises_and_accepted_values_are_in_range(self):
        rng = random.Random(7)
        pool = [None, True, 0, 1, 2, 200, 201, -5, 3.5, "", "x", "https://a.example", "http://", [], {}, {"hour": 3}, {"enabled": True}]
        for _ in range(2000):
            raw = {k: rng.choice(pool) for k in rng.sample(["target", "phones", "seconds", "schedule", "extra"], rng.randint(0, 5))}
            cfg, why = store_mod.clean_config(raw)
            if cfg is not None:
                self.assertTrue(2 <= cfg["phones"] <= 200 and 2 <= cfg["seconds"] <= 60 and 0 <= cfg["schedule"]["hour"] <= 23)
            else:
                self.assertTrue(why)


class ScheduleTests(unittest.TestCase):
    CFG = {"target": "https://x.example", "schedule": {"enabled": True, "hour": 2}}

    def at(self, hour, day=1):
        return datetime(2026, 12, day, hour, 5, tzinfo=timezone.utc)

    def test_runs_from_the_hour_once_a_day_and_catches_up_after_the_computer_was_off(self):
        self.assertFalse(store_mod.schedule_due(self.at(1), self.CFG, None), "before the hour")
        self.assertTrue(store_mod.schedule_due(self.at(2), self.CFG, None))
        self.assertTrue(store_mod.schedule_due(self.at(9), self.CFG, None), "the laptop woke at 9: catch up")
        ran_today = {"startedAt": self.at(2).isoformat()}
        self.assertFalse(store_mod.schedule_due(self.at(9), self.CFG, ran_today), "already ran today")
        ran_yesterday = {"startedAt": self.at(2, day=1).isoformat()}
        self.assertTrue(store_mod.schedule_due(self.at(9, day=2), self.CFG, ran_yesterday))

    def test_a_manual_run_counts_and_switches_are_respected(self):
        self.assertFalse(store_mod.schedule_due(self.at(12), self.CFG, {"startedAt": self.at(11).isoformat(), "trigger": "manual"}))
        off = {"target": "https://x.example", "schedule": {"enabled": False, "hour": 2}}
        self.assertFalse(store_mod.schedule_due(self.at(12), off, None))
        self.assertFalse(store_mod.schedule_due(self.at(12), {"target": "", "schedule": {"enabled": True, "hour": 2}}, None))

    def test_a_broken_report_date_does_not_block_the_schedule(self):
        for bad in ({"startedAt": "garbage"}, {"startedAt": None}, {}):
            self.assertTrue(store_mod.schedule_due(self.at(9), self.CFG, bad), bad)


class MorningTests(unittest.TestCase):
    NOW = datetime(2026, 12, 2, 5, 0, tzinfo=timezone.utc)

    def report(self, verdict="pass", hours_ago=3, failing=(), p95=50):
        checks = [{"name": n, "ok": n not in failing, "detail": "d", "severity": "fail"} for n in ("health", "reconnect", "cleanup")]
        return {"verdict": verdict, "target": "https://x.example", "phones": 20, "startedAt": (self.NOW.replace(hour=5 - hours_ago)).isoformat(), "checks": checks, "metrics": {"relay": {"p95": p95, "lossPct": 0}}}

    def test_quiet_night(self):
        text = morning.summary(self.report(), self.report(), now=self.NOW)
        self.assertIn("All quiet", text)
        self.assertIn("Nothing got worse", text)

    def test_a_failing_check_names_the_likely_cause(self):
        text = morning.summary(self.report("fail", failing=("reconnect",)), self.report(), now=self.NOW)
        self.assertIn("Haunted", text)
        self.assertIn("reconnect", text)
        self.assertIn("conn.epoch", text)
        self.assertNotIn("Nothing got worse", text)

    def test_no_report_and_an_old_report(self):
        self.assertIn("no haunting has run yet", morning.summary(None, None))
        old = self.report()
        old["startedAt"] = "2026-11-29T00:00:00+00:00"
        self.assertIn("hours old", morning.summary(old, None, now=self.NOW))

    def test_reads_the_newest_two_reports_and_skips_broken_files(self):
        root = Path(tempfile.mkdtemp())
        (root / "reports").mkdir()
        (root / "reports" / "2026-12-01.json").write_text(json.dumps({"n": 1}))
        (root / "reports" / "2026-12-02.json").write_text(json.dumps({"n": 2}))
        latest, previous = morning.load(root)
        self.assertEqual((latest["n"], previous["n"]), (2, 1))
        (root / "reports" / "2026-12-03.json").write_text("{broken")
        latest, previous = morning.load(root)
        self.assertEqual(latest["n"], 2)

    def test_run_sends_exactly_one_notification(self):
        sent = []

        class Ctx:
            def notify(self, text, **kw):
                sent.append(text)

        root = Path(tempfile.mkdtemp())
        os.environ["POLTERGEIST_DATA"] = str(root)
        try:
            morning.run(Ctx())
        finally:
            os.environ["POLTERGEIST_DATA"] = os.environ.get("POLTERGEIST_TEST_DATA", tempfile.mkdtemp())
        self.assertEqual(len(sent), 1)
        self.assertIn("no haunting has run yet", sent[0])


class StoreTests(unittest.TestCase):
    def test_reports_are_kept_newest_first_and_pruned(self):
        s = store_mod.Store(Path(tempfile.mkdtemp()))
        for i in range(store_mod.MAX_REPORTS + 5):
            s.add_report({"startedAt": f"2026-01-01T00:{i // 60:02d}:{i % 60:02d}+00:00", "n": i})
        self.assertEqual(s.latest()["n"], store_mod.MAX_REPORTS + 4)
        got = s.reports(10)
        self.assertEqual([r["n"] for r in got], list(range(store_mod.MAX_REPORTS + 4, store_mod.MAX_REPORTS - 6, -1)))
        self.assertEqual(len(list((s.root / "reports").glob("*.json"))), store_mod.MAX_REPORTS)

    def test_a_hostile_timestamp_cannot_escape_the_folder(self):
        s = store_mod.Store(Path(tempfile.mkdtemp()))
        s.add_report({"startedAt": "../../evil"})
        self.assertEqual([p.parent for p in s.root.rglob("*.json") if p.name != "latest.json"], [s.root / "reports"])

    def test_missing_or_broken_files_give_defaults(self):
        s = store_mod.Store(Path(tempfile.mkdtemp()))
        self.assertIsNone(s.latest())
        (s.root / "config.json").write_text("{not json")
        self.assertEqual(s.config()["phones"], 50)


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.Server(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def call(self, method, path, body=None):
        data = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_health_status_and_unknown_paths(self):
        self.assertEqual(self.call("GET", "/health")[0], 200)
        self.assertEqual(self.call("GET", f"{server.BASE}/status")[1]["running"], False)
        self.assertEqual(self.call("GET", "/nope")[0], 404)
        self.assertEqual(self.call("POST", "/nope", {})[0], 404)

    def test_config_round_trip_and_validation(self):
        code, cfg = self.call("PUT", f"{server.BASE}/config", {"target": "https://x.example", "phones": 12})
        self.assertEqual((code, cfg["target"], cfg["phones"]), (200, "https://x.example", 12))
        self.assertEqual(self.call("GET", f"{server.BASE}/config")[1]["phones"], 12)
        self.assertEqual(self.call("PUT", f"{server.BASE}/config", {"phones": 9999})[0], 400)
        self.assertEqual(self.call("PUT", f"{server.BASE}/config", b"not json")[0], 400)
        self.assertEqual(self.call("PUT", f"{server.BASE}/config", b"x" * 5000)[0], 400)
        self.assertEqual(self.call("GET", f"{server.BASE}/config")[1]["phones"], 12, "a refused change must not alter anything")

    def test_haunt_needs_a_target(self):
        self.call("PUT", f"{server.BASE}/config", {"target": ""})
        self.assertEqual(self.call("POST", f"{server.BASE}/haunt", {})[0], 400)

    def test_latest_and_reports_start_empty_or_list(self):
        self.assertIn("report", self.call("GET", f"{server.BASE}/latest")[1])
        self.assertIsInstance(self.call("GET", f"{server.BASE}/reports?limit=abc")[1]["reports"], list)


@unittest.skipUnless(os.environ.get("POLTERGEIST_TEST_URL"), "set POLTERGEIST_TEST_URL to haunt a real server")
class LiveTests(unittest.TestCase):
    def test_a_real_server_passes(self):
        report = asyncio.run(haunt.haunt(os.environ["POLTERGEIST_TEST_URL"], phones=12, seconds=4))
        self.assertNotEqual(report["verdict"], "fail", haunt.render_text(report))


if __name__ == "__main__":
    unittest.main()
