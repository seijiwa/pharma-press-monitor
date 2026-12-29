import contextlib
import io
import unittest
from pathlib import Path
from unittest.mock import Mock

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

    def test_majority71(self):
        for i in range(35):
            self.rows[str(i)]["status"] = "FAIL"
        self.check71()
        self.rows["35"]["status"] = "FAIL"
        with self.assertRaises(ValueError):
            self.check71()
        for i in range(36):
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

    def test_majority46(self):
        for n in range(24):
            self.a["entries"][n]["index_attempts"][0].update(
                fetched_any=False, page_receipts=[], errors=[{"failure": "HTTP_403"}])
            if n == 22:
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
        self.assertEqual(h.morning_day(START, ""), DAY)
        self.assertEqual(h.morning_day(START, DAY), DAY)
        self.assertEqual(h.morning_day(START.replace(hour=14), ""), "")

    def test_saved_and_deployed_before_finish(self):
        for name, marker in [("monitor", "actions/deploy-pages@"), ("pharma46", "uses: ./.github/actions/publish-generated")]:
            text = (Path(__file__).resolve().parents[1]/".github/workflows"/(name+".yml")).read_text()
            self.assertIn('if [[ "$DIRECT" != success && ! "$STAGED"', text)
            self.assertLess(text.index(marker), text.rindex("operation_health.py finish"))
            self.assertIn("if: success() && needs.monitor.result == 'success'", text)
