import csv,sys
from pathlib import Path
p=Path(__file__).resolve().parent
r=list(csv.DictReader(open(p/'companies.csv',encoding='utf-8-sig')))
assert len(r)==71, len(r)
assert all(x['Official/Source page'].startswith('http') for x in r)
assert len({x['Company'] for x in r})==71
b=[x for x in r if x['Company']=='Biogen']; assert len(b)==1 and 'biogen' in b[0]['Official/Source page'].lower()
print('PASS: 71/71 unique companies; all official source URLs populated; Biogen included:',b[0]['Official/Source page'])

# These tests use temporary files only; no test articles reach published feeds.
import contextlib,io,json,tempfile,xml.etree.ElementTree as ET
import run as monitor
from unittest.mock import patch

def article(url,title):return {'url':url,'title':title,'score':5}
fixture='<nav><a href="/news/menu-not-a-press-release">Menu entry</a></nav><a href="/news-releases/news-release-details/new-release" aria-label="Read more about Biogen Announces New Clinical Results"></a>'
items=monitor.candidates('https://investors.biogen.com/news',fixture)
assert len(items)==1 and items[0]['title']=='Biogen Announces New Clinical Results'
assert monitor.candidates('https://akesobio.com/en/media/akeso-news/','<a href="/en/media/akeso-news/261105/" title="Akeso Announces New Clinical Results"></a>')
assert monitor.candidates('https://www.daiichisankyo.com/media/press_release/','<a href="/files/news/pressrelease/pdf/202610/20261030_E.pdf">Daiichi Sankyo Announces New Clinical Results</a>')
fixture='<div class="data_row"><div class="data_title">2026.11.09</div><div class="div_content">Innovent Announces Phase 3 Results</div><div><a href="/InvestorsAndMedia/PressReleaseDetail?key=623">Discover More</a></div></div>'
assert monitor.candidates('https://en.innoventbio.com/InvestorsAndMedia/PressRelease',fixture)[0]['title']=='Innovent Announces Phase 3 Results'
fixture='<div class="item href"><p class="time">2026-11-10</p><h3>Kelun Announces New Clinical Results</h3></div>'
assert monitor.candidates('https://en.kelun-biotech.com/newsCenter.aspx?mid=18',fixture)[0]['key'].startswith('https://en.kelun-biotech.com/newsCenter.aspx?mid=18#release-')
fixture='<div class="home_news"><h4>November 4, 2026</h4><p>Enanta Pharmaceuticals to Participate in Upcoming Investor Conferences</p><p><a href="https://ir.enanta.com/news-releases/news-release-details/enanta-participate-upcoming-investor">Read More »</a></p></div>'
assert monitor.candidates('https://www.enanta.com/',fixture)[0]['title']=='Enanta Pharmaceuticals to Participate in Upcoming Investor Conferences'

with tempfile.TemporaryDirectory() as directory:
    root=Path(directory)
    with (root/'companies.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=r[0].keys());writer.writeheader();writer.writerow(r[0])
    replacement={'ROOT':root,'DATA':root/'data','DOCS':root/'docs','STATE':root/'data/state.json','EVENTS':root/'data/events.json','STATUS':root/'data/status.json'}
    with contextlib.ExitStack() as stack:
        for name,value in replacement.items():stack.enter_context(patch.object(monitor,name,value))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        source=r[0]['Official/Source page']
        one=article('https://news.abbvie.com/2026-11-01-existing','Existing release')
        two=article('https://news.abbvie.com/2026-11-02-new','New release & XML characters')
        with patch.object(monitor,'collect',return_value=(source,'test',[one])):monitor.main()
        assert json.loads(monitor.EVENTS.read_text())==[]
        with patch.object(monitor,'collect',return_value=(source,'test',[one,two])):monitor.main();monitor.main()
        assert len(json.loads(monitor.EVENTS.read_text()))==1
        assert len(ET.parse(root/'docs/feed.xml').findall('.//item'))==1
        feed_events=[{'id':str(i),'company':'AbbVie','title':str(i),'url':f'https://example.com/{i}',
                      'detected_at':f'2026-11-0{i+1}T00:00:00+00:00'} for i in range(3)]
        monitor.make_feeds(feed_events,r[:1])
        assert [x.findtext('title') for x in ET.parse(root/'docs/feed.xml').findall('.//item')]==['AbbVie: 2','AbbVie: 1','AbbVie: 0']
        with patch.object(monitor,'collect',return_value=('https://example.com/alternate','test',[one])):
            monitor.main()
        three=article('https://news.abbvie.com/2026-11-03-return','Detected on primary return')
        with patch.object(monitor,'collect',return_value=(source,'test',[one,two,three])):
            monitor.main()
            monitor.main()
        assert sorted(x['title'] for x in json.loads(monitor.EVENTS.read_text()))==sorted([two['title'],three['title']])
        before=monitor.STATE.read_text()
        with patch.object(monitor,'collect',side_effect=RuntimeError('test unavailable')):
            try:monitor.main()
            except SystemExit as e:assert e.code==2
            else:raise AssertionError('Failed source must fail the run')
        assert monitor.STATE.read_text()==before
        assert json.loads(monitor.STATUS.read_text())[r[0]['Company']]['status']=='FAIL'
        assert len(ET.parse(root/'docs/feed.xml').findall('.//item'))==2
print('PASS: article parsers, first-run baseline, new detection, deduplication, RSS XML, and failure preservation')

# Legacy secondary listings must not import unrelated links or old press items.
def card(issuer, href, heading):
    listing = monitor.ISSUER_INDEXES[issuer][0]
    raw = f'<article><h2>{heading}</h2><p><a href="{href}">Read more</a></p></article>'
    return monitor.issuer_cards(issuer, listing, raw)

rare = '/news-releases/news-release-details/ultragenyx-announces-retirement-president-and-ceo-dr-emil-kakkis'
assert card('Ultragenyx', rare, 'Ultragenyx announces retirement')[0]['title'] == 'Ultragenyx announces retirement'
assert not card('Ultragenyx', '/press-releases', 'Ultragenyx press releases')
assert not card('Ultragenyx', 'https://other.invalid'+rare, 'Ultragenyx announces retirement')
wire = 'https://www.globenewswire.com/news-release/2026/12/18/3424549/0/en/total-number-of-shares-and-voting-rights-in-zealand-pharma-as-of-december-18-2026.html'
assert card('Zealand Pharma', wire, 'Total number of shares in Zealand Pharma')
assert not card('Zealand Pharma', wire, 'An unrelated announcement')
assert not card('Zealand Pharma', wire.replace('zealand-pharma','other'), 'Zealand Pharma investor news')
assert card('Bayer', '/media/en-us/bayer-and-pairwise-advance-more-than-30-genome-edited-crop-traits/', 'Bayer and Pairwise advance research')
assert card('Lonza', '/news/2026-12-02-07-00', 'Lonza official announcement')
assert not card('Lonza', '/news/archives', 'Lonza news and media archive')
try:
    monitor.candidates('https://investors.immunome.com/.well-known/sgcaptcha/', '<html></html>')
except RuntimeError as exc:
    assert 'challenge' in str(exc)
else:
    raise AssertionError('challenge should fail')
avidity = next(c for c in r if c['Company']=='Avidity Biosciences')
listing = monitor.ISSUER_INDEXES['Novartis'][0]
raw = ('<a href="/news/media-releases/avidity-update">Novartis announces Avidity update</a>'
       '<a href="/news/media-releases/other-news">Novartis reports other results</a>')
with patch.object(monitor,'collect_page',side_effect=RuntimeError('403')), \
     patch.object(monitor,'fetch',return_value=(raw,listing,'requests')):
    assert [x['title'] for x in monitor.collect(avidity)[2]] == ['Novartis announces Avidity update']
with patch.object(monitor,'collect_page',side_effect=RuntimeError('403')), \
     patch.object(monitor,'fetch',side_effect=RuntimeError('403')), \
     patch.object(monitor,'fetch_requests',return_value=('<rss><item><title>Release</title><link>https://www.novartis.com/news/sample</link></item></rss>', 'feed', 'requests')):
    assert monitor.collect(next(c for c in r if c['Company']=='Novartis'))[1].startswith('official-rss')
    try: monitor.collect(avidity)
    except RuntimeError as exc: assert '403' in str(exc)
    else: raise AssertionError('blocked index must not pass')
print('PASS: scoped alternate indexes, distributor constraints, successor, challenge and RSS fallback')

# Run 125: BMS subscription is not news, and Bayer need not name itself.
bms = next(c for c in r if c['Company'] == monitor.BMS)
alert_url = 'https://www.bms.com/media/press-releases/press-release-alerts-subscribe.html'
real_url = 'https://news.bms.com/news/details/2026/Update-on-Phase-3-LIBREXIA-Stroke-Trial/default.aspx'
assert not monitor.bms_release(alert_url)
assert not monitor.bms_release(real_url.replace('news.bms.com', 'news.bms.com.invalid'))
assert monitor.bms_release(real_url)
alert = f'<a href="{alert_url}">Sign up for email alerts</a>'
news = f'<a href="{real_url}">Update on Phase 3 LIBREXIA Stroke Trial</a>'
assert not monitor.candidates(bms['Official/Source page'], alert)
assert [x['url'] for x in monitor.candidates(bms['Official/Source page'], alert+news)] == [real_url]
rss = '<rss><channel>' + ''.join(f'<item><title>Example release</title><link>{u}</link></item>'
                                  for u in [alert_url, real_url]) + '</channel></rss>'
with patch.object(monitor, 'collect_page', return_value=('page','requests',[article(alert_url,'Sign up for email alerts')])), \
     patch.object(monitor, 'fetch_requests', return_value=(rss,'feed','requests')):
    _, method, links = monitor.collect(bms)
    assert method.startswith('official-rss') and [item['url'] for item in links] == [real_url]
for slug, headline in [
    ('court-grants-final-approval-to-roundup-class-settlement',
     'Court grants final approval to Roundup™ class settlement'),
    ('sevabertinib-approved-in-china-as-first-line-treatment-for-patients-with-her2-mutant-non-small-cell-lung-cancer',
     'Sevabertinib approved in China as first-line treatment for patients with HER2-mutant non-small cell lung cancer')]:
    href = '/media/en-us/' + slug + '/'
    assert card('Bayer', href, headline)
    assert not card('Bayer', href, 'Unrelated press release about another product')
    assert not card('Bayer', 'https://other.invalid' + href, headline)
lilly = next(c for c in r if c['Company']=='Eli Lilly')
detail = 'https://investor.lilly.com/news-releases/news-release-details/lilly-presents-new-results'
from unittest.mock import Mock
response = Mock(status_code=200, text='<html></html>')
with patch.object(monitor, 'collect', side_effect=RuntimeError('HTTP 403')), \
     patch.object(monitor.requests, 'get', return_value=response), \
     patch.object(monitor, 'candidates', return_value=[
         article(detail, 'Lilly presents new results'), article(detail+'.pdf?x', 'Another non-article link'),
         article(detail.replace('investor.lilly.com','other.invalid'), 'Wrong domain for the article')]):
    result, failure = monitor.collect_with_preview(lilly)
    assert result is None and failure['status']=='FAIL'
    assert [item['url'] for item in failure['ir_preview']] == [detail]
    response.status_code = 403
    assert 'ir_preview' not in monitor.collect_with_preview(lilly)[1]
print('PASS: BMS alert rejection and feed, two Bayer releases, IR isolation and denied preview')
