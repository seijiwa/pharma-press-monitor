from datetime import datetime,timezone
from pharma46.engine import listing_anchor
from pharma46.api_observations import rss_matches,parse_api,coverage_check

def test_distinct_listing_date_is_scoped():
    url='https://investors.biogen.com/news-releases/news-release-details/biogen-announces-chief-human-resources-officer-transition'
    floor=dict(url=url,date='2026-12-16')
    assert listing_anchor('BIIB',floor,'2026-12-19')['date']=='2026-12-17'
    assert listing_anchor('BIIB',floor,'2026-12-17')==floor
    assert listing_anchor('BIIB',dict(floor,url=url+'-other'),'2026-12-19')['date']==floor['date']
    assert listing_anchor('AMGN',floor,'2026-12-19')==floor

def test_partial_amgen_response():
    raw=[dict(NewsReleases=[dict(Title='Issuer announces clinical data',Url='/newsroom/press-releases/2026/12/a',Date='12.21.2026'),
                            dict(Title='Off domain',Url='https://example.org/news',Date='12.21.2026')])]
    rows,_,count=parse_api('AMGN',raw)
    assert count==2 and len(rows)==1 and rows[0]['listing_date']=='2026-12-21'
    assert coverage_check('AMGN',raw,rows,'2026-12-21','2026-12-22',datetime(2026,12,22,tzinfo=timezone.utc),'Tue, 22 Dec 2026 00:00:00 GMT',0)=='API_SHORT_PREVIEW'

def test_feed_requires_same_title_date_and_url():
    title='Sarepta Therapeutics Announces Leadership Update'
    url='https://investorrelations.sarepta.com/news-releases/news-release-details/test'
    item=dict(url=url,listing_title=title,listing_date='2026-12-21')
    card=f'<item><title>{title}</title><link>{url}</link><pubDate>Mon, 21 Dec 2026 12:30:00 GMT</pubDate></item>'
    data=f'<rss><channel>{card}{card}</channel></rss>'.encode()
    assert rss_matches(data,[item])==[url]
    assert not rss_matches(data,[dict(item,listing_date='2026-12-20')])
    assert not rss_matches(data,[dict(item,listing_title='Completely unrelated release')])
    assert not rss_matches(data,[dict(item,url=url+'s')])

def test_future_ir_anchor_requires_proof_and_both_dates_before_window():
    prior=dict(url='https://investors.biogen.com/news-releases/news-release-details/another',
               date='2026-12-20',verified_ir_listing_date='2026-12-21')
    assert listing_anchor('BIIB',prior,'2026-12-22')==prior
    prior['listing_sha256']='c'*64
    assert listing_anchor('BIIB',prior,'2026-12-21')==prior
    assert listing_anchor('BIIB',prior,'2026-12-22')['date']=='2026-12-21'
    assert prior['date']=='2026-12-20'
