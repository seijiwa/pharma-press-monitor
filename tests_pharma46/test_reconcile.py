from datetime import datetime, timezone, timedelta
from types import SimpleNamespace
from pharma46.reconcile import reconcile, append_evidence, observe_sec, filings, identity

NOW = datetime(2026, 12, 20, tzinfo=timezone.utc)
ROW = dict(url="https://example.com/?id=1", original_confirmed=False,
           listing_date="2026-12-19", listing_title="Release")
TABLE = dict(form=['8-K']*2, accessionNumber=['0000000001-26-123456']*2,
             acceptanceDateTime=['2026-12-19T23:59:00Z']*2)
DATA = dict(cik=1, tickers=['BIIB'], filings={'recent':TABLE})


def entry():
    return dict(ticker='BIIB', status='未確認', primary_releases=[ROW], alternative_attempts=[],
                comparison_period={'start_jst':(NOW-timedelta(days=1)).isoformat()})


def test_conflicting_sources():
    e = entry()
    e.update(status='なし',new_success_jst=NOW.isoformat())
    reconcile(e)
    assert e['status']=='未確認' and not e['new_success_jst']
    e.update(status='なし',primary_releases=[dict(ROW,original_confirmed=True)])
    reconcile(e)
    assert e['status']=='未確認' and not e['unresolved_candidates']


def test_tracking_without_collapsing_identifiers():
    e = entry()
    e['primary_releases'].extend([dict(ROW,url=ROW['url']+'&utm_source=news#top'),
                                  dict(ROW,url='https://example.com/?id=2')])
    reconcile(e)
    assert len(e['unresolved_candidates'])==2
    lines=[]
    append_evidence(lines,[e,e])
    assert len([l for l in lines if l.startswith('- ')])==2
    assert identity(ROW['url'])!=identity(ROW['url']+'2')


def test_retain_api_candidate():
    e = entry()
    e['alternative_attempts']=[dict(in_window_candidates=[dict(url='https://example.com/2',
                                      title='Other',listing_date='2026-12-19')])]
    reconcile(e)
    assert len(e['unresolved_candidates'])==2


def test_filing_limits():
    start=NOW-timedelta(days=1)
    assert len(filings(DATA,'BIIB',1,start,NOW))==1
    assert not filings(DATA,'BIIB',1,NOW,NOW)
    for bad in [dict(DATA,cik=2),dict(DATA,tickers=['ABC']),
                dict(DATA,filings={'recent':dict(TABLE,form=[])})]:
        try:
            filings(bad,'BIIB',1,start,NOW)
        except ValueError:
            continue
        raise AssertionError('bad SEC row')


def test_sec_never_grants_coverage():
    def get(url,**kwargs):
        payload={'0':dict(ticker='BIIB',cik_str=1)} if 'tickers' in url else DATA
        return SimpleNamespace(status_code=200,json=lambda:payload,content=b'fixture')
    e=entry()
    observe_sec([e],NOW,get)
    assert e['status']=='未確認' and len(e['alternative_attempts'][0]['filings'])==1
    assert not e['alternative_attempts'][0]['coverage_credit']


def test_stop_after_denial():
    calls=[]
    def get(url,**kwargs):
        calls.append(url)
        return SimpleNamespace(status_code=403)
    rows=[entry(),dict(entry(),ticker='REGN')]
    observe_sec(rows,NOW,get)
    assert len(calls)==1 and all(e['alternative_attempts'][0]['error'] for e in rows)
