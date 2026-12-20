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
        payload=dict(DATA,cik=875045)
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


def test_undated_shell_requires_exact_api_floor():
    from pharma46.api_observations import shell_resolved
    gap = dict(reason='KNOWN_VERIFIED_ORIGINAL_NOT_IN_LISTING',floor_url=ROW['url'],floor_date=ROW['listing_date'])
    scan = dict(dated_entries_count=0, stale_cache=[gap], page_receipts=[{}])
    e = dict(ticker='NOVOB',stale_cache_status='STALE_CACHE',index_attempts=[scan])
    assert shell_resolved(e,[ROW])
    assert not shell_resolved(e,[dict(ROW,url='https://example.com/other')])
    assert not shell_resolved(e,[dict(ROW,listing_date='2026-12-18')])
    scan['dated_entries_count']=1
    assert not shell_resolved(e,[ROW])
    scan['dated_entries_count']=0
    scan['stale_cache'].append(dict(reason='AGE_GT_48H'))
    assert not shell_resolved(e,[ROW])


def test_press_scope():
    from pharma46.engine import press_scope
    root='https://www.alumis.com/'
    item={'url':'https://investors.alumis.com/news-releases/news-release-details/one'}
    assert press_scope('ALMS',root,[item])
    assert not press_scope('ALMS',root,[item,{'url':root+'events/one'}])
    assert not press_scope('ALMS',root,[{'url':'https://example.org/press-releases/test'}])
    assert not press_scope('LLY','https://www.lilly.com/news/stories/',[])


def test_editorial_recovery_once():
    from pharma46.engine import repair_press_history
    url='https://www.lilly.com/news/stories/story'
    floor=dict(url=url,date='2026-12-18')
    st=dict(last_verified_success_jst=NOW.isoformat(),latest_verified_original=floor)
    state=dict(companies=dict(LLY=st),verified_originals={url:dict(date='2026-12-08')})
    repair_press_history(state,NOW)
    assert st['pending_baseline_jst'].startswith('2026-12-07')
    assert 'last_verified_success_jst' not in st and st['excluded_editorial_floor']==floor
    st['last_verified_success_jst']=NOW.isoformat()
    repair_press_history(state,NOW)
    assert st['last_verified_success_jst']==NOW.isoformat()


def test_corporate_issuer_cards():
    import json
    from pathlib import Path
    from pharma46.engine import corporate_check
    from pharma46.extract import listing_entries
    companies=json.loads(Path('pharma46/sources.json').read_text())['companies']
    routes={c['ticker']:c for c in companies if c.get('corporate_press_index')}
    assert set(routes)=={'BIIB','KURA','HRMY','CGEM','ERAS'}
    for c in routes.values():
        page=c['corporate_press_index']
        assert page==c['official_indexes'][-1] and len(c['official_indexes'])<=3
        host=c['corporate_press_host']
        root='https://'+host+'/news-releases/news-release-details/'
        def card(d):
            title=f'Company announces clinical trial results {d} on November 4, 2026'
            link=f'<a href="{root}{d}">{title}</a>'
            if c['ticker']=='BIIB':
                return f'<div class="news-feed-item"><div class="news-feed-date">December {d}, 2026</div><div class="news-feed-title">{title}</div><a href=" {root}{d}"></a></div>'
            if c['ticker']=='ERAS':
                return f'<div class="announce"><p class="date">12. {d}. 2026</p>{link}</div>'
            if c['ticker']=='HRMY':
                return f'<article class="post"><div class="post__meta">Dec {d}, 2026</div><h3 class="post__title">{link}</h3></article>'
            if c['ticker']=='KURA':
                return f'<div class="pr_post_listing"><span class="pr_post_date">12-{d}-2026</span><h3 class="pr_post_title">{link}</h3></div>'
            return f'<article><time datetime="2026-12-{d}">December {d}, 2026</time><a href="{root}{d}">Company announces clinical trial results {d}</a></article>'
        html=''.join(card(d) for d in [18,16])
        rows=listing_entries(page,html,preserve_order=True)
        floor=dict(url=root+'16',date='2026-12-16')
        assert corporate_check(page,html,host,rows,floor) is None
        assert corporate_check(page,html,host,rows,dict(floor,date='2026-12-15'))
        assert corporate_check(page,html,host,rows,None)
        assert corporate_check(page,html+f'<a href="{root}19">New</a>',host,rows,floor)
        assert corporate_check(page,html.replace(host,'unrelated.example'),host,rows,floor)


def test_older_append_requires_strict_continuation():
    from pharma46.engine import older_append
    rows=[dict(url=str(d),listing_date=f'2026-12-{d}') for d in (18,16,15,14)]
    boundary='2026-12-17'
    assert older_append(rows[:2],rows,boundary)
    assert not older_append(rows[:2],rows[:2],boundary)
    assert not older_append(rows[:2],rows,'2026-12-15')
    assert not older_append(rows[:2],rows+[rows[1]],boundary)
    assert not older_append(rows[:2],rows[::-1],boundary)
