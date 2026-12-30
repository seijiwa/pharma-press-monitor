import contextlib
import io
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from maintenance import operation_health as h

START = h.stamp("2026-12-30T04:45:00+09:00")
END = START.replace(hour=5, minute=30)
DAY = "2026-12-30"


def fixture46():
    return dict(start_jst=START.isoformat(), completed_jst=END.isoformat(),
                audit_date_jst=DAY, run_id="12", run_attempt="1",
                source_scope="pharma46-independent", is_live_direct_http=True,
                qa_errors=[], expected_tickers=h.ORDER.copy(),
                summary=dict(total=46, direct_attempts=46, qa_errors=0,
                             period_verified=0, unconfirmed=46),
                entries=[dict(ticker=k, company_name=k, status="未確認",
                              attempt_start_jst=START.isoformat(), attempt_end_jst=END.isoformat(),
                              index_attempts=[dict(official_listing_url="https://example.org/",
                                                   fetched_any=True, page_receipts=[dict(http_status=200)])],
                              official_urls_configured=[]) for k in h.ORDER])


@patch.dict(h.os.environ, GITHUB_STEP_SUMMARY="")
class Operations(unittest.TestCase):
    def setUp(self):
        self.log = io.StringIO()
        redirect = contextlib.redirect_stdout(self.log)
        redirect.__enter__()
        self.addCleanup(redirect.__exit__, None, None, None)
        self.names = list(h.PARENTS.values()) + [str(i) for i in range(68)]
        self.rows = {n: dict(status="OK", detail="", checked_at=START.isoformat(),
                            transport=[dict(host="example.org", outcome=200, method="requests")])
                     for n in self.names}
        self.a = fixture46()

    def check71(self):
        h.legacy(self.rows, self.names, START, END)

    def check46(self):
        h.independent(self.a, "12", "1", END)

    def test_successors_are_not_assumed(self):
        self.rows["Avidity Biosciences"].update(detail="successor Novartis:", status="RSS_ONLY")
        self.rows["Reata Pharmaceuticals"].update(detail="successor Biogen:")
        self.check71()
        for label in ["親会社経由の確認 2/3", "独立 取得 68/68", "JNANA Jnana Therapeutics",
                      "親会社経由は未確認", "Avidity Biosciences RSSで確認"]:
            self.assertIn(label, self.log.getvalue())

    def test_all_rss(self):
        for row in self.rows.values():
            row.update(status="RSS_ONLY")
        self.check71()
        self.assertNotIn("取得失敗", self.log.getvalue())

    def test_71_green_24_red_25(self):
        for i in range(24):
            self.rows[str(i)]["status"] = "FAIL"
        self.check71()
        self.rows["24"]["status"] = "FAIL"
        with self.assertRaises(ValueError):
            self.check71()
        for i in range(25):
            self.assertIn(f"::warning::{i} 取得失敗", self.log.getvalue())

    def test_missing_company(self):
        self.rows.pop("0")
        with self.assertRaises(ValueError):
            self.check71()

    def test_missing_attempt(self):
        self.rows["0"]["transport"] = []
        with self.assertRaises(ValueError):
            self.check71()

    def test_stale_status(self):
        self.rows["1"]["checked_at"] = (START-h.timedelta(days=1)).isoformat()
        with self.assertRaises(ValueError):
            self.check71()

    def test_coverage_does_not_mask_operation(self):
        self.check46()
        self.assertIn("期間確認 0/46", self.log.getvalue())
        self.assertIn("::warning::REGN Regeneron 期間未確認", self.log.getvalue())

    def test_46_green_12_red_13(self):
        for n in range(13):
            self.a["entries"][n]["index_attempts"][0].update(
                fetched_any=False, page_receipts=[], errors=[{"failure": "HTTP_403"}])
            if n == 11:
                self.check46()
        with self.assertRaises(ValueError):
            self.check46()

    def test_rss46_keeps_unverified(self):
        r = self.a["entries"][0]
        r["official_urls_configured"] = ["https://example.org/rss.xml"]
        r["index_attempts"][0]["official_listing_url"] = r["official_urls_configured"][0]
        self.check46()
        self.assertIn("RSSで確認", self.log.getvalue())
        self.assertEqual(r["status"], "未確認")

    def test_no_receipt_or_error(self):
        self.a["entries"][0]["index_attempts"] = []
        with self.assertRaises(ValueError):
            self.check46()

    def test_missing_order_attempt_or_qa(self):
        for key, val in [("run_attempt", "2"), ("run_id", "99"), ("qa_errors", ["error"]),
                         ("entries", self.a["entries"][:-1]), ("entries", self.a["entries"][::-1])]:
            self.a = fixture46()
            self.a[key] = val
            with self.assertRaises(ValueError):
                self.check46()

    def test_real_deadline(self):
        h.finish(DAY, END)
        for late in (END+h.timedelta(microseconds=1), START+h.timedelta(days=1)):
            with self.assertRaises(ValueError):
                h.finish(DAY, late)

    def test_scheduled_refresh(self):
        late = END+h.timedelta(minutes=13)
        with self.assertRaises(ValueError):
            h.morning_day(late, "", Mock(return_value=None))
        self.assertEqual(h.morning_day(late, "", Mock(return_value=12)), "")
        self.assertEqual(h.morning_day(START, "", Mock(return_value=None)), DAY)
        self.assertEqual(h.morning_day(START, DAY), DAY)
        self.assertEqual(h.morning_day(START.replace(hour=14), ""), "")

    def test_saved_and_deployed_before_finish(self):
        for name, marker in [("monitor", "actions/deploy-pages@"), ("pharma46", "uses: ./.github/actions/publish-generated")]:
            text = (Path(__file__).resolve().parents[1]/".github/workflows"/(name+".yml")).read_text()
            self.assertIn('if [[ "$DIRECT" != success && ! "$STAGED"', text)
            self.assertLess(text.index(marker), text.rindex("operation_health.py finish"))
            self.assertIn("if: success() && needs.monitor.result == 'success'", text)


def evidence(kind, at, direct=False):
    def job(name, *steps):
        return dict(name=name, conclusion="success",
                    steps=[dict(name=s, conclusion="success", completed_at=at.isoformat())
                           for s in steps])
    collect = (["Collect all 46 directly (no mail)", "Upload full raw HTML evidence and reports"]
               if kind == "46" else ["Check all official sources"])
    save = "Commit audit data and verified baselines" if kind == "46" else "Save monitor history"
    rows = [job("monitor", *collect, save if direct else "Stage generated output for the checked PR")]
    if not direct:
        rows.append(job("publish-generated", "Run ./.github/actions/publish-generated"))
    if kind == "71":
        rows.append(job("deploy", "Publish site and RSS"))
    return rows


@patch.dict(h.os.environ, GITHUB_RUN_ID="123", GITHUB_STEP_SUMMARY="")
class Publication(unittest.TestCase):
    def setUp(self):
        output = contextlib.redirect_stdout(io.StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)
        self.run = dict(id=12, event="workflow_dispatch", run_attempt=1,
                        head_branch="main", conclusion="success")

    def lookup(self, jobs, kind, runs=None):
        def read(path):
            if path.startswith("workflows/"):
                expected = "pharma46.yml" if kind == "46" else "monitor.yml"
                self.assertTrue(path.startswith(f"workflows/{expected}/runs?"))
                self.assertIn("2026-12-29T15:00:00Z..2026-12-29T20:30:00Z", path)
                return {"workflow_runs": [self.run] if runs is None else runs}
            self.assertEqual(path, "runs/12/attempts/1/jobs?per_page=100")
            return {"jobs": jobs}
        return h.prior_publication(START.date(), kind, read)

    def test_46_0421_then_0737(self):
        jobs = evidence("46", START.replace(minute=21))
        start = START.replace(hour=7, minute=37)
        self.assertEqual(h.morning_day(start, "", lambda d,k: self.lookup(jobs,k), kind="46"), "")
        with self.assertRaises(ValueError):
            h.morning_day(start, "", lambda d,k: self.lookup([],k,[]), kind="46")

    def test_71_0447_then_0528(self):
        jobs = evidence("71", START.replace(minute=47))
        start = END.replace(minute=28)
        self.assertEqual(h.morning_day(start, "", lambda d,k: self.lookup(jobs,k)), "")
        day = h.morning_day(start, "", lambda d,k: self.lookup([],k,[]))
        self.assertEqual(day, DAY)
        with self.assertRaises(ValueError):
            h.finish(day, END.replace(minute=31))

    def test_explicit_day_not_exempt(self):
        lookup = Mock()
        self.assertEqual(h.morning_day(START, DAY, lookup, event="workflow_dispatch"), DAY)
        lookup.assert_not_called()

    def test_46_starts_before_deadline_but_finishes_late(self):
        start = END.replace(minute=27)
        day = h.morning_day(start, "", Mock(return_value=None), kind="46")
        with self.assertRaises(ValueError):
            h.finish(day, END.replace(minute=31))
        self.assertEqual(h.morning_day(start, "", Mock(return_value=12), kind="46"), "")

    def test_push_and_pr_not_scored(self):
        lookup = Mock()
        for kind in ("46", "71"):
            for event in ("push", "pull_request"):
                self.assertEqual(h.morning_day(END.replace(hour=9), "", lookup,
                                               kind=kind, event=event), "")
        lookup.assert_not_called()

    def test_reject_wrong_run(self):
        for change in (dict(id=123), dict(event="push"), dict(event="pull_request"),
                       dict(run_attempt=2), dict(head_branch="dev"), dict(conclusion="failure")):
            self.assertIsNone(self.lookup(evidence("46", START), "46", [dict(self.run, **change)]))

    def test_direct_and_protected(self):
        for kind in ("71", "46"):
            for direct in (True, False):
                self.assertEqual(self.lookup(evidence(kind, END, direct), kind), 12)

    def test_no_credit_for_missing_or_late_publication(self):
        for kind in ("71","46"):
            for at in (END+h.timedelta(seconds=1), START-h.timedelta(days=1)):
                self.assertIsNone(self.lookup(evidence(kind, at), kind))
            jobs = evidence(kind, START)
            for i in range(len(jobs)):
                self.assertIsNone(self.lookup(jobs[:i]+jobs[i+1:], kind))
            jobs[-1]["steps"][0]["conclusion"] = "skipped"
            self.assertIsNone(self.lookup(jobs, kind))

    def test_lookup_error_does_not_exempt(self):
        with self.assertRaises(TimeoutError):
            h.morning_day(START, "", Mock(side_effect=TimeoutError()))
