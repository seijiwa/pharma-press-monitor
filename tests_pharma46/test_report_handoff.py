"""Regression checks for the fallback-ready Pharma46 evidence report."""
from datetime import datetime
from pharma46.engine import JST, ORDER, render_report

def entry(ticker):
    return {'ticker':ticker,'status':'未確認','homepage_visit_status':'未訪問',
            'latest_publication_date':None,'oldest_publication_date':None,
            'pagination_complete':False,'reason':'NO_AUDIT',
            'primary_releases':[],'stale_cache_status':None}

def test_fixed_46_order_and_unknowns():
    now=datetime(2026,12,2,4,26,tzinfo=JST)
    rows=[entry(t) for t in ORDER]
    _,body,summary=render_report(now,rows,[],'fixture')
    found=[line.split('|')[1] for line in body.splitlines() if line.startswith('|') and line.split('|')[1] in ORDER]
    assert found==ORDER
    assert summary['unconfirmed']==46 and summary['direct_attempts']==0
    assert '前日05:30からの連続性' in body
    assert '取得証拠(SHA256)' in body
    assert '|LLY|未確認|未訪問|不明|False|NO_AUDIT|不明|不明|不明|不明|不明|不明|不明|' in body

def test_preserves_evidence_and_denial_without_credit():
    now=datetime(2026,12,2,4,26,tzinfo=JST)
    row=entry('LLY')
    row.update(homepage_visit_status='失敗',official_listing_url='https://investor.lilly.com/',
               comparison_period={'start_jst':'2026-12-01T04:26:00+09:00','end_jst':now.isoformat()},
               attempt_end_jst=now.isoformat(),reason='403 | denied\nretry not permitted',
               index_attempts=[{'official_listing_url':'https://investor.lilly.com/',
                               'errors':[{'failure':'HTTP_403 | BROWSER_HTTP_403'}],'page_receipts':[]}])
    _,body,summary=render_report(now,[row],[],'fixture')
    assert summary['period_verified']==0 and summary['unconfirmed']==1
    assert '2026-12-01T04:26:00+09:00' in body
    assert 'https://investor.lilly.com/' in body
    assert 'HTTP_403 / BROWSER_HTTP_403' in body
    assert '403 / denied retry not permitted' in body
    assert '不明' in body

def test_retains_actual_original_and_verified_fields():
    now=datetime(2026,12,2,4,26,tzinfo=JST)
    row=entry('ABBV')
    row.update(status='あり',homepage_visit_status='成功',pagination_complete=True,
               latest_publication_date='2026-12-01',oldest_publication_date='2026-11-01',
               official_listing_url='https://news.abbvie.com/',tool_evidence_ref='a'*64,
               primary_releases=[{'ticker':'ABBV','published_date':'2026-12-01',
                                  'original_title':'Example','url':'https://news.abbvie.com/example',
                                  'original_confirmed':True}])
    _,body,summary=render_report(now,[row],[],'fixture')
    assert summary['period_verified']==1 and summary['primary_originals']==1
    assert 'https://news.abbvie.com/example' in body
    assert 'a'*64 in body and '2026-11-01' in body
