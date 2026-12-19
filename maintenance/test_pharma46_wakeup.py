import copy
import unittest
from datetime import datetime, timedelta
from pharma46_wakeup import authorization, check_runs, evaluate, JST

NOW = datetime(2026, 12, 1, 4, 21, tzinfo=JST)
EVENT = {"action":"created","issue":{"number":32},"repository":{"full_name":"seijiwa/pharma-press-monitor"},"comment":{"user":{"login":"seijiwa"},"author_association":"OWNER","body":"/pharma46-collect 2026-12-01","created_at":NOW.isoformat()}}

class WakeupTests(unittest.TestCase):
    def test_authorized(self):
        self.assertEqual(authorization(EVENT,NOW),"collect")
    def test_unauthorized(self):
        e=copy.deepcopy(EVENT);e["comment"]["user"]["login"]="other"
        self.assertIsNone(authorization(e,NOW))
    def test_wrong_issue(self):
        e=copy.deepcopy(EVENT);e["issue"]["number"]=31
        self.assertIsNone(authorization(e,NOW))
    def test_pull_request(self):
        e=copy.deepcopy(EVENT);e["issue"]["pull_request"]={}
        self.assertIsNone(authorization(e,NOW))
    def test_non_owner(self):
        e=copy.deepcopy(EVENT);e["comment"]["author_association"]="MEMBER"
        self.assertIsNone(authorization(e,NOW))
    def test_stale(self):
        self.assertIsNone(authorization(EVENT,NOW+timedelta(minutes=11)))
    def test_outside_window(self):
        e=copy.deepcopy(EVENT);now=NOW.replace(hour=6)
        e["comment"]["created_at"]=now.isoformat()
        self.assertIsNone(authorization(e,now))
    def test_probe_outside_window(self):
        e=copy.deepcopy(EVENT);now=NOW.replace(hour=6)
        e["comment"]["created_at"]=now.isoformat();e["comment"]["body"]="/pharma46-probe 2026-12-01"
        self.assertEqual(authorization(e,now),"probe")
    def test_wrong_date(self):
        e=copy.deepcopy(EVENT);e["comment"]["body"]="/pharma46-collect 2026-11-30"
        self.assertIsNone(authorization(e,NOW))
    def test_extra_text(self):
        e=copy.deepcopy(EVENT);e["comment"]["body"]+="\nanything"
        self.assertIsNone(authorization(e,NOW))
    def test_active(self):
        self.assertEqual(check_runs({"total_count":1,"workflow_runs":[{"head_branch":"main","event":"schedule","status":"queued","created_at":NOW.isoformat()}]},NOW),"active-main-collector")
    def test_completed_dispatch(self):
        self.assertEqual(check_runs({"total_count":1,"workflow_runs":[{"head_branch":"main","event":"workflow_dispatch","status":"completed","created_at":NOW.isoformat()}]},NOW),"already-dispatched-in-wakeup-window")
    def test_old_or_wrong_workflow(self):
        self.assertIsNone(check_runs({"total_count":1,"workflow_runs":[{"head_branch":"topic","event":"pull_request","status":"queued","created_at":NOW.isoformat()}]},NOW))
    def test_truncated(self):
        with self.assertRaises(ValueError):check_runs({"total_count":1,"workflow_runs":[]},NOW)
    def test_no_audit_no_run(self):
        def fake(path,**kw):
            return None if path.startswith("contents/") else {"total_count":0,"workflow_runs":[]}
        self.assertEqual(evaluate(NOW,fake),"dispatch-needed")
    def test_api_failure(self):
        def fake(*a,**kw):raise RuntimeError("HTTP 403")
        with self.assertRaises(RuntimeError):evaluate(NOW,fake)
    def test_wrong_scope(self):
        def fake(path,**kw):
            return {"audit_date_jst":"2026-12-01","source_scope":"71"} if path.startswith("contents/") else {"total_count":0,"workflow_runs":[]}
        self.assertEqual(evaluate(NOW,fake),"dispatch-needed")

    def test_opening_boundary(self):
        e=copy.deepcopy(EVENT);now=NOW.replace(minute=10)
        e["comment"]["created_at"]=now.isoformat()
        self.assertEqual(authorization(e,now),"collect")
        self.assertIsNone(authorization(e,now-timedelta(seconds=1)))

    def test_exclusive_close(self):
        e=copy.deepcopy(EVENT);now=NOW.replace(minute=29,second=59)
        e["comment"]["created_at"]=now.isoformat()
        self.assertEqual(authorization(e,now),"collect")
        self.assertIsNone(authorization(e,now+timedelta(seconds=1)))

    def test_comment_at_close(self):
        e=copy.deepcopy(EVENT);now=NOW.replace(minute=30)
        e["comment"]["created_at"]=now.isoformat()
        self.assertIsNone(authorization(e,now))
