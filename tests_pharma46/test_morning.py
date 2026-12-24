import json
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pytest

from pharma46 import deadline, morning
from pharma46.engine import JST, ORDER
import shutil

REGISTRY = json.loads(Path('pharma46/sources.json').read_text())
NOW = datetime(2026,12,24,5,30,tzinfo=JST)
DAY = NOW.date()


def sample():
    a = json.loads(Path('data/pharma_monitor_2026-12-24_audit.json').read_text())
    a.update(run_id='9999',run_attempt='1',start_jst=NOW.replace(hour=4).isoformat(),completed_jst=NOW.isoformat())
    md = '# '+DAY.isoformat()+'\n|Ticker|判定|\n|---|---|\n'
    for e in a['entries']:
        md += f"|{e['ticker']}|{e['status']}|\n"
        md += ''.join(p['url']+'\n' for p in e['primary_releases'] if p['original_confirmed'])
    return a,md.encode()


def save(tmp,a,md):
    return morning.archive(tmp,REGISTRY,DAY,json.dumps(a).encode(),md,a['run_attempt'],'a'*40,NOW)


def test_boundary_integrity_and_replay(tmp_path):
    a,md=sample()
    folder=save(tmp_path,a,md)
    assert save(tmp_path,a,md)==folder
    assert morning.select(tmp_path,REGISTRY,DAY,NOW)==a
    assert morning.select(tmp_path,REGISTRY,DAY,NOW-timedelta(seconds=1)) is None
    with pytest.raises(ValueError):save(tmp_path,a,md+b'conflict')
    assert (folder/'report.md').read_bytes()==md
    (folder/'report.md').write_bytes(b'tampered')
    assert morning.select(tmp_path,REGISTRY,DAY,NOW) is None


def test_latest_attempt_without_mixing(tmp_path):
    a,md=sample()
    save(tmp_path,a,md)
    a.update(run_attempt='2',completed_jst=(NOW-timedelta(minutes=5)).isoformat())
    save(tmp_path,a,md)
    assert morning.select(tmp_path,REGISTRY,DAY,NOW)['run_attempt']=='1'
    assert morning.select(tmp_path,REGISTRY,DAY,NOW-timedelta(minutes=2))['run_attempt']=='2'


def test_wrong_source_order_and_time(tmp_path):
    a,md=sample()
    for change in (dict(source_scope='pharma71'),dict(expected_tickers=ORDER[::-1]),
                   dict(completed_jst=(NOW+timedelta(seconds=1)).isoformat()),
                   dict(audit_date_jst='2026-12-23'),dict(qa_errors=['error']),dict(is_live_direct_http=False)):
        with pytest.raises(ValueError):save(tmp_path,dict(a,**change),md)
    with pytest.raises(ValueError):save(tmp_path,a,md.replace(b'|LLY|',b'|ABBV|'))


@pytest.mark.parametrize('hour,minute',[(5,9),(5,20),(8,28),(9,26)])
def test_late_job_never_reads_or_sends(tmp_path,monkeypatch,hour,minute):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('GITHUB_EVENT_NAME','schedule')
    monkeypatch.setenv('PHARMA46_DEADLINE_DELIVERY','true')
    monkeypatch.setattr('sys.argv',['deadline','--send'])
    clock=Mock()
    clock.now.return_value=NOW.replace(hour=hour,minute=minute)
    monkeypatch.setattr(deadline,'datetime',clock)
    read,send=Mock(),Mock()
    monkeypatch.setattr(deadline,'build_report',read)
    monkeypatch.setattr(deadline,'send_report',send)
    assert deadline.main()==0
    read.assert_not_called()
    send.assert_not_called()


def test_deployed_checkout_reads_pair_without_artifact(tmp_path):
    a,md=sample()
    folder=save(tmp_path,a,md)
    state={}
    morning.register(state,folder,DAY)
    shutil.rmtree(tmp_path/'evidence')
    current=tmp_path/'pharma46_state.json'
    current.write_text(json.dumps(state))
    assert morning.select(tmp_path,REGISTRY,DAY,NOW)==a
    state['morning_archive'][DAY.isoformat()]['9999-1']['pair'][1]='invalid'
    current.write_text(json.dumps(state))
    assert morning.select(tmp_path,REGISTRY,DAY,NOW) is None


def test_ten_protected_pairs_survive_rolling_replacement(tmp_path):
    if not Path('.git').exists() or subprocess.check_output(['git','rev-parse','--is-shallow-repository']).strip()==b'true':
        pytest.skip('Full main history required for historical replay')
    morning.restore_history(tmp_path,REGISTRY,NOW.replace(hour=10))
    morning.restore_history(tmp_path,REGISTRY,NOW.replace(hour=10))
    assert len(list(tmp_path.rglob('manifest.json')))==10
    state={}
    for label,(rev,run) in morning.HISTORY.items():
        morning.register(state,tmp_path/'evidence'/'morning'/label/(run+'-legacy'),
                         datetime.fromisoformat(label).date(),rev)
        state['morning_archive'][label][run+'-legacy'].pop('pair',None)
    (tmp_path/'pharma46_state.json').write_text(json.dumps(state))
    shutil.rmtree(tmp_path/'evidence')
    for label,(rev,run) in morning.HISTORY.items():
        at=datetime.fromisoformat(label+'T05:15:00+09:00')
        daily=tmp_path/f'pharma_monitor_{label}_audit.json'
        daily.write_bytes((Path('data')/daily.name).read_bytes())
        a=morning.select(tmp_path,REGISTRY,at.date(),at)
        assert a['run_id']==run
        started,entries=deadline.load_independent_audit(tmp_path,REGISTRY,at.date(),at)
        assert entries==a['entries'] and started.isoformat()==a['start_jst']
        _,body,summary=deadline.build_report(tmp_path,REGISTRY,at)
        assert summary['direct_attempts']==46
        assert [s.split('|')[1] for s in body.splitlines() if s.startswith('|')][2:]==ORDER
