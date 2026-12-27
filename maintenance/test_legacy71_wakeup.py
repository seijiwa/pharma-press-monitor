import unittest
from unittest.mock import Mock, patch
from tempfile import TemporaryDirectory
import legacy71_wakeup as w

# Fields retained from scheduled monitor run 165.
ROW = dict(id=52189468269, workflow_id=413939042, status='completed')
T = w.datetime(2026,12,28,4,45,tzinfo=w.JST)


class Wake(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = w.Path(d.name)

    def invoke(self, api, clock=lambda:T):
        return w.wake(self.root, api, clock, lambda _:None)

    def test_once(self):
        api = Mock(side_effect=[[ROW],[],None,[dict(ROW,id=99)]])
        self.assertIn('99',self.invoke(api))
        self.assertIn('reserved',self.invoke(api))
        self.assertEqual(api.call_count,4)
        api.assert_any_call('dispatches',post=True,day='2026-12-28')

    def test_bounds(self):
        for x in (T.replace(minute=44), T.replace(minute=50)):
            with self.assertRaises(RuntimeError):
                self.invoke(Mock(),lambda:x)
        with self.assertRaises(RuntimeError):
            self.invoke(Mock(side_effect=[[ROW],[]]),Mock(side_effect=[T,T.replace(day=29)]))

    def test_active(self):
        self.assertIn('skipped',self.invoke(Mock(return_value=[dict(ROW,status='queued')])))

    def test_recent(self):
        self.assertIn('skipped',self.invoke(Mock(side_effect=[[ROW],[ROW]])))

    def test_unknown(self):
        api = Mock(side_effect=[[ROW],[],TimeoutError()])
        with self.assertRaises(TimeoutError):
            self.invoke(api)
        self.assertIn('reserved',self.invoke(api))
        self.assertEqual(api.call_count,3)

    def test_missing(self):
        with self.assertRaises(RuntimeError):
            self.invoke(Mock(side_effect=[[ROW],[],None]+[[]]*12))

    def test_racing_schedule(self):
        path = self.root/'status.json'
        path.write_text(w.json.dumps({str(i):{'checked_at':T.isoformat()} for i in range(71)}))
        self.assertFalse(w.should_collect('schedule','',T.replace(minute=47),path))
        self.assertFalse(w.should_collect('workflow_dispatch','2026-12-28',T,path))
        self.assertTrue(w.should_collect('workflow_dispatch','',T,path))
        self.assertTrue(w.should_collect('schedule','',T+w.timedelta(minutes=22),path))
        with self.assertRaises(RuntimeError):
            w.should_collect('workflow_dispatch','2026-12-27',T,path)
        with self.assertRaises(RuntimeError):
            w.should_collect('workflow_dispatch','2026-12-28',T.replace(minute=50),path)

    def test_payload(self):
        with patch.object(w.subprocess,'run') as sub:
            w.github('dispatches',post=True,day='2026-12-28')
            self.assertEqual(w.json.loads(sub.call_args.kwargs['input']),
                             {'ref':'main','inputs':{'protected_save':True,'morning_date':'2026-12-28'}})
            sub.return_value.stdout=w.json.dumps({'workflow_runs':[ROW]})
            self.assertEqual(w.github('runs'),[ROW])
            sub.return_value.stdout='{}'
            with self.assertRaises(KeyError):
                w.github('runs')


if __name__=='__main__':
    unittest.main()
