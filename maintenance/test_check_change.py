import copy
import unittest
from check_change import validate, LEDGER

class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.old = {"schema":1,"families":["source_routes","governance"],"records":[{"id":"H1","type":"historical","scope":"legacy71","families":["source_routes"],"evidence":["url"],"result":"failed"}]}
        self.plan = {"id":"P1","type":"plan","scope":"pharma46","families":["source_routes"],"base_ledger":"abc","reviewed":["H1"],"prior_failure":"403","new_mechanism":"issuer supplied distinct endpoint","target":"coverage","acceptance":"three actual runs","cost":"no new charge","files":["run.py"]}
        self.new = copy.deepcopy(self.old)
        self.new["records"].append(self.plan)
    def check(self, paths=None):
        return validate(self.old,self.new,{LEDGER,"run.py"} if paths is None else paths,"abc")
    def test_valid(self): self.assertEqual(self.check(),[])
    def test_missing_ledger(self): self.assertTrue(self.check({"run.py"}))
    def test_no_plan(self):
        self.new=copy.deepcopy(self.old)
        self.assertTrue(self.check())
    def test_stale(self):
        self.plan["base_ledger"]="old"
        self.assertTrue(self.check())
    def test_history_rewrite(self):
        self.new["records"][0]["result"]="success"
        self.assertTrue(self.check())
    def test_duplicate_id(self):
        self.plan["id"]="H1"
        self.assertTrue(self.check())
    def test_cross_scope_review_required(self):
        self.plan["reviewed"]=[]
        self.assertTrue(self.check())
    def test_missing_new_mechanism(self):
        self.plan["new_mechanism"]=""
        self.assertTrue(self.check())
    def test_unplanned_file(self): self.assertTrue(self.check({LEDGER,"run.py","other.py"}))
    def test_generated_only(self):
        self.new=copy.deepcopy(self.old)
        self.assertEqual(self.check({"data/status.json","docs/feed.xml"}),[])
    def test_plan_only(self): self.assertEqual(self.check({LEDGER}),[])
    def test_scope(self):
        self.plan["scope"]="unknown"
        self.assertTrue(self.check())
    def test_result(self):
        self.new["records"].append({"id":"R1","type":"result","plan_id":"P1","scope":"pharma46","families":["source_routes"],"status":"partial","evidence":["https://github.com/seijiwa/pharma-press-monitor/actions/runs/1"],"measurements":"1/46","remaining":"45"})
        self.assertEqual(self.check(),[])
    def test_result_without_evidence(self):
        self.new["records"].append({"id":"R1","type":"result","plan_id":"P1","scope":"pharma46","families":["source_routes"],"status":"verified","evidence":[],"measurements":"x","remaining":"x"})
        self.assertTrue(self.check())
