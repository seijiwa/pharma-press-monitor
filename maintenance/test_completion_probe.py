import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path

try:
    from maintenance import completion_probe as p
except ModuleNotFoundError:
    import completion_probe as p


class Probe(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2027, 1, 1, 4, 29, tzinfo=p.JST)
        self.r = dict(name=p.NAME, path=p.SOURCE, workflow_id=42, id=100, run_attempt=1,
                      event="workflow_dispatch", head_branch="main", head_repository=dict(full_name=p.REPO),
                      status="completed", conclusion="success", created_at="2026-12-31T19:21:00Z",
                      run_started_at="2026-12-31T19:22:00Z", updated_at="2026-12-31T19:28:59Z")
        self.e = dict(action="completed", repository=dict(full_name=p.REPO),
                      workflow=dict(id=42, name=p.NAME, path=p.SOURCE), workflow_run=self.r)

    def check(self, path="legacy71", attempt=1):
        return p.observe(self.e, path, self.now, 200, attempt)

    def test_three_timing_samples(self):
        for path in p.WINDOWS:
            row = self.check(path)
            self.assertEqual((row["decision"], row["parent_id"], row["queue_seconds"],
                              row["since_update_seconds"]), ("early", 100, 60, 1))
            self.assertTrue(row["probe_only"])

    def test_control(self):
        self.r["event"] = "schedule"
        self.assertEqual(self.check()["source"], "schedule")

    def test_failure(self):
        for state in ("cancelled", "failure", "timed_out"):
            self.r["conclusion"] = state
            self.assertEqual(self.check()["decision"], "source_not_successful")

    def test_duplicates_have_same_key_no_action(self):
        key = self.check()["daily_key"]
        self.r["id"] += 1
        self.assertEqual(self.check()["daily_key"], key)
        with self.assertRaises(ValueError):
            self.check(attempt=2)

    def test_rejected(self):
        for key, value in (("event", "push"), ("event", "pull_request"), ("run_attempt", 2),
                           ("head_repository", {"full_name": "another/fork"}), ("head_branch", "dev"),
                           ("name", "another"), ("path", "other.yml"), ("workflow_id", 99),
                           ("status", "queued"), ("id", 200), ("conclusion", None)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                old = self.r[key]
                try:
                    self.r[key] = value
                    self.check()
                finally:
                    self.r[key] = old

    def test_missing(self):
        del self.r["updated_at"]
        with self.assertRaises(KeyError):
            self.check()

    def test_stale(self):
        self.now += timedelta(days=1)
        with self.assertRaises(ValueError):
            self.check()

    def test_timing_only(self):
        for path, (lo, hi) in p.WINDOWS.items():
            for minute, expected in [(lo-1, "early"), (lo, "in_window"), (hi, "too_late")]:
                self.now = self.now.replace(hour=minute//60, minute=minute%60)
                self.assertEqual(self.check(path)["decision"], expected)

    def test_no_payload_echo(self):
        self.r["display_title"] = "SENSITIVE"
        self.assertNotIn("SENSITIVE", json.dumps(self.check()))

    def test_passive_workflow(self):
        path = Path(__file__).resolve().parents[1]/".github/workflows/observe-completion-46.yml"
        y = path.read_text()
        self.assertFalse(path.match("pharma46*.yml"))
        self.assertIn("contents: read", y)
        self.assertIn("persist-credentials: false", y)
        self.assertIn(p.NAME, y)
        for bad in ("secrets.", ": write", "head_sha", "upload-artifact", "download-artifact"):
            self.assertNotIn(bad, y)
