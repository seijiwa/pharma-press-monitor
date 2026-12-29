import unittest
from unittest.mock import Mock, patch
from tempfile import TemporaryDirectory
import legacy71_wakeup as w

# Fields retained from scheduled monitor run 165.
ROW = dict(id=52189468269, workflow_id=413939042, status='completed')
T = w.datetime(2026,12,28,4,45,tzinfo=w.JST)


def snapshot(stamp):
    with (w.Path(__file__).resolve().parents[1]/'companies.csv').open(encoding='utf-8-sig') as f:
        return w.json.dumps({row['Company']:dict(checked_at=stamp.isoformat(),status='FAIL')
                             for row in w.csv.DictReader(f)})


class Wake(unittest.TestCase):
    def test_full_page(self):
        api = Mock(side_effect=[[ROW]*50, [], [], [dict(ROW,status='pending')]])
        self.assertEqual(w.active_run(api),ROW['id'])
        self.assertIn('status=pending',api.call_args.args[0])
        api = Mock(side_effect=[[ROW]*50]+[[]]*5)
        self.assertIsNone(w.active_run(api))
        self.assertEqual(api.call_count,6)

    def test_native_only_fallback(self):
        path = self.root/'status.json'
        for value in (None,'{','{}',w.json.dumps({str(i):{} for i in range(71)})):
            if value is not None:
                path.write_text(value)
            self.assertTrue(w.should_collect('schedule','',T,path))
            with self.assertRaises((ValueError,KeyError,OSError)):
                w.should_collect('workflow_dispatch','2026-12-28',T,path)

    def test_watch(self):
        at = T.replace(hour=5,minute=10)
        for minute, expected in [(25,True),(24,False),(None,False)]:
            with patch.object(w.subprocess,'run') as sub:
                sub.return_value.stdout = snapshot(T.replace(minute=minute)) if minute else '{}'
                self.assertEqual(w.watch(at),expected)
                self.assertEqual(sub.call_count,1 if expected else 2)
                if not expected:
                    self.assertEqual(sub.call_args.args[0][0],'/usr/bin/osascript')
                self.assertNotIn('dispatches',str(sub.call_args_list))

    def test_agents(self):
        with patch.object(w,'ROOT',self.root), patch.object(w.shutil,'which',return_value='/usr/bin/gh'), patch.object(w,'datetime') as dt:
            dt.now.return_value = Mock()
            dt.now.return_value.astimezone.return_value.utcoffset.return_value = w.timedelta(hours=9)
            for watch, hour, minute in [(True,5,10)]:
                a = w.plistlib.loads(w.plistlib.dumps(w.agent()))
                self.assertEqual(a['StartCalendarInterval'],dict(Hour=hour,Minute=minute))
                self.assertEqual(a['ProgramArguments'][-1],'--watch')

    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = w.Path(d.name)

    def invoke(self, api, clock=lambda:T):
        with patch.object(w,'saved_status',return_value=snapshot(T-w.timedelta(minutes=21))):
            return w.wake(self.root, api, clock, lambda _:None)

    def test_cloud(self):
        c = dict(id=42, user=dict(login='seijiwa'), author_association='OWNER',
                 created_at='2026-12-27T19:45:00Z', body='/legacy71-wake 2026-12-28')
        e = dict(comment=c, issue=dict(number=231), action='created',
                 repository=dict(full_name='seijiwa/pharma-press-monitor'))
        launch = Mock()
        w.cloud(e,T,'1',lambda:[c],launch)
        for event,stamp,attempt,rows in [
                (e,T,'2',[c]),(e,T,'1',[]),(e,T,'1',[dict(c,id=41),c]),
                (e,T.replace(hour=5,minute=5),'1',[c]),(dict(e,issue=dict(number=32)),T,'1',[c]),
                (dict(e,comment=dict(c,author_association='MEMBER')),T,'1',[c]),
                (dict(e,comment=dict(c,user=dict(login='other'))),T,'1',[c]),
                (dict(e,comment=dict(c,created_at='2026-12-26T19:45:00Z')),T,'1',[c])]:
            with self.assertRaises(ValueError):
                w.cloud(event,stamp,attempt,lambda:rows,launch)
        launch.assert_called_once()
        first = dict(c,created_at='2026-12-27T19:41:00Z',body=c['body']+'\n')
        w.cloud(dict(e,comment=first),T.replace(hour=5,minute=3),'1',lambda:[first,dict(c,id=43)],launch)
        self.assertEqual(launch.call_count,2)
        self.assertTrue(w.request_window(T.replace(minute=41),T.date()))
        self.assertFalse(w.eligible(T.replace(hour=5,minute=5),T.date()))

    def test_cloud_delay(self):
        early = T.replace(minute=24)
        self.assertTrue(w.request_window(early,T.date()))
        self.assertFalse(w.eligible(early,T.date()))
        pause = Mock()
        self.assertEqual(w.wait_until(early,4,45,Mock(side_effect=[early,T]),pause),T)
        pause.assert_called_once_with(30)
        with self.assertRaises(RuntimeError):
            w.wait_until(early,4,45,lambda:T.replace(day=29))
        self.assertTrue(w.eligible(T.replace(hour=5,minute=3),T.date()))

    def test_snapshot_retry_only(self):
        with patch.object(w.time,'sleep'), patch.object(w,'read_snapshot',
                side_effect=[TimeoutError(),snapshot(T)]) as read:
            api = Mock(return_value=[ROW])
            self.assertIn('snapshot',w.wake(self.root,api,lambda:T))
            self.assertEqual(read.call_count,2)
            self.assertEqual(api.call_count,1)

    def test_persistent_get_failure(self):
        with patch.object(w.time,'sleep'), patch.object(w,'read_snapshot',side_effect=TimeoutError()) as read:
            api = Mock(return_value=[ROW])
            with self.assertRaises(TimeoutError):
                w.wake(self.root,api,lambda:T)
            self.assertEqual(read.call_count,3)
            self.assertEqual(api.call_count,1)
            self.assertIn('reserved',self.invoke(api))

    def test_saved_but_empty_health(self):
        at=T.replace(hour=5,minute=10)
        with patch.object(w,'now',return_value=at), patch.object(w,'wait_until',return_value=at), patch.object(w,'saved_status') as read:
            read.return_value=snapshot(T)
            with self.assertRaisesRegex(RuntimeError,'all 71'):
                w.deadline()
            rows=w.json.loads(snapshot(T))
            rows['Bayer']['status']='RSS_ONLY'
            read.return_value=w.json.dumps(rows)
            w.deadline()

    def test_once(self):
        api = Mock(side_effect=[[ROW],[ROW],None,[dict(ROW,id=99)]])
        self.assertIn('99',self.invoke(api))
        self.assertIn('reserved',self.invoke(api))
        self.assertEqual(api.call_count,4)
        api.assert_any_call('dispatches',post=True,day='2026-12-28')

    def test_bounds(self):
        for x in (T.replace(minute=39), T.replace(hour=5,minute=5)):
            with self.assertRaises(RuntimeError):
                self.invoke(Mock(),lambda:x)
        with self.assertRaises(RuntimeError):
            self.invoke(Mock(side_effect=[[ROW],[ROW]]),Mock(side_effect=[T,T,T.replace(day=29)]))

    def test_active(self):
        self.assertIn('skipped',self.invoke(Mock(return_value=[dict(ROW,status='queued')])))

    def test_recent(self):
        api = Mock(return_value=[dict(ROW,conclusion='failure')])
        with patch.object(w,'saved_status',return_value=snapshot(T-w.timedelta(minutes=20))):
            self.assertIn('snapshot',w.wake(self.root,api,lambda:T))
        self.assertEqual(api.call_count,1)

    def test_failed_without_save(self):
        failed = [dict(ROW,conclusion='failure')]
        api = Mock(side_effect=[failed,failed,None,[dict(ROW,id=123)]])
        self.assertIn('123',self.invoke(api))
        self.assertIn('reserved',self.invoke(api))
        self.assertEqual(sum(c.kwargs.get('post',False) for c in api.call_args_list),1)

    def test_race_during_read(self):
        api = Mock(side_effect=[[ROW],[dict(ROW,status='in_progress')]])
        self.assertIn('active',self.invoke(api))
        self.assertEqual(api.call_count,2)

    def test_bad_or_unreadable_save(self):
        wrong = w.json.loads(snapshot(T))
        wrong['Other'] = wrong.pop('Bayer')
        for raw in ['{}',w.json.dumps(wrong),snapshot(T+w.timedelta(seconds=1))]:
            api = Mock(return_value=[ROW])
            with patch.object(w,'saved_status',return_value=raw), self.assertRaises(ValueError):
                w.check(api,lambda:T)
            self.assertEqual(api.call_count,1)
        with patch.object(w,'saved_status',side_effect=TimeoutError()), self.assertRaises(TimeoutError):
            w.wake(self.root,Mock(return_value=[ROW]),lambda:T)
        self.assertIn('reserved',self.invoke(Mock()))

    def test_unknown(self):
        api = Mock(side_effect=[[ROW],[ROW],TimeoutError()])
        with self.assertRaises(TimeoutError):
            self.invoke(api)
        self.assertIn('reserved',self.invoke(api))
        self.assertEqual(api.call_count,3)

    def test_missing(self):
        with self.assertRaises(RuntimeError):
            self.invoke(Mock(side_effect=[[ROW],[ROW],None]+[[]]*12))

    def test_racing_schedule(self):
        path = self.root/'status.json'
        path.write_text(snapshot(T))
        self.assertFalse(w.should_collect('schedule','',T.replace(minute=47),path))
        self.assertFalse(w.should_collect('workflow_dispatch','2026-12-28',T,path))
        self.assertTrue(w.should_collect('workflow_dispatch','',T,path))
        self.assertTrue(w.should_collect('schedule','',T+w.timedelta(minutes=22),path))
        with self.assertRaises(RuntimeError):
            w.should_collect('workflow_dispatch','2026-12-27',T,path)
        with self.assertRaises(RuntimeError):
            w.should_collect('workflow_dispatch','2026-12-28',T.replace(hour=5,minute=5),path)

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
