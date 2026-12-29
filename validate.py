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
        stack.enter_context(patch.dict(monitor.os.environ, GITHUB_ACTIONS="false"))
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

# M038: actual dated archive structures, strictly separated from home previews.
def primary(name, raw, final=None, **kwargs):
    return monitor.primary_release_cards(
        name, final or monitor.PRIMARY_RELEASE_INDEXES[name][0], raw, **kwargs)

def rejects(name, raw, final=None, **kwargs):
    try:
        primary(name, raw, final, **kwargs)
    except ValueError:
        return
    raise AssertionError('invalid archive card accepted: ' + name)

lily_card = (
    '<li class="press-release-item press-release-feed-item">'
    '<h2 class="press-release-feed-title">Lilly announces clinical trial results</h2>'
    '<div class="press-release-feed-date">12/16/2026</div>'
    '<a class="press-release-feed-readmore" href="'+detail+'">Read more</a></li>')
assert primary('Eli Lilly', lily_card)[0]['published_date'] == '2026-12-16'
assert primary('Eli Lilly', lily_card)[0]['url'] == detail
assert not primary('Eli Lilly', '<a href="'+detail+'">Lilly clinical results in an editorial story</a>')
rejects('Eli Lilly', lily_card, 'https://www.lilly.com/news')
rejects('Eli Lilly', lily_card.replace('investor.lilly.com','investor.lilly.com.invalid'))
rejects('Eli Lilly', lily_card.replace('12/16/2026','12/32/2026'))
rejects('Eli Lilly', lily_card + lily_card)
rejects('Eli Lilly', lily_card.replace('</li>', '<div class="press-release-feed-date">12/17/2026</div></li>'))

zeal_card = ('<arcticle class="card card-list card-article">'
    '<div class="card__meta"><time>18 Dec 2026</time></div>'
    '<div class="card-list__main"><h2>Total number of shares and voting rights in Zealand Pharma</h2></div>'
    '<div class="card-list__cta"><a href="'+wire+'">READ MORE</a></div></arcticle>')
assert primary('Zealand Pharma', zeal_card)[0]['url'] == wire
assert primary('Zealand Pharma', zeal_card)[0]['published_date'] == '2026-12-18'
assert not primary('Zealand Pharma', '<a href="'+wire+'">Zealand Pharma unrelated link</a>')
assert not monitor.candidates(monitor.PRIMARY_RELEASE_INDEXES['Zealand Pharma'][0], zeal_card)
rejects('Zealand Pharma', zeal_card.replace('18 Dec 2026','17 Dec 2026'))
rejects('Zealand Pharma', zeal_card.replace('in Zealand Pharma','in another company'))
rejects('Zealand Pharma', zeal_card.replace('zealand-pharma','another-company'))
rejects('Zealand Pharma', zeal_card.replace('www.globenewswire.com','www.globenewswire.com.invalid'))
rejects('Zealand Pharma', zeal_card, 'https://www.zealandpharma.com/Investors/')
rejects('Zealand Pharma', zeal_card + zeal_card)

orka = next(c for c in r if c['Company']=='Oruka Therapeutics')
orka_path = '/news-releases/news-release-details/oruka-therapeutics-host-conference-call'
orka_url = 'https://ir.orukatx.com'+orka_path
orka_card = ('<article class="nir-widget-article">'
    '<div class="nir-widget--news--headline"><a href="'+orka_path+'">Oruka Therapeutics to host conference on December 14</a></div>'
    '<div class="nir-widget--news--date-time">December 11, 2026</div>'
    '<a href="'+orka_path+'">Read more</a><a href="/node/12345/pdf">PDF</a></article>')
assert primary('Oruka Therapeutics', orka_card)[0]['published_date']=='2026-12-11'
assert primary('Oruka Therapeutics', orka_card)[0]['url']==orka_url
rejects('Oruka Therapeutics', orka_card, monitor.ORUKA_HOME)
rejects('Oruka Therapeutics', orka_card.replace(orka_path,'https://evil.invalid'+orka_path))
home = ('<section id="news-and-media"><article class="article-card">'
    '<span class="article-card__date">12.17.2026</span>'
    '<h4 class="article-card__title">Oruka Therapeutics announces new results</h4>'
    '<div class="btn-wrap"><a href="'+orka_url+'">Read Press Release</a></div></article></section>')
assert primary('Oruka Therapeutics', home, monitor.ORUKA_HOME, preview=True)[0]['url']==orka_url
assert not primary('Oruka Therapeutics', home, preview=False)
rejects('Oruka Therapeutics', home, 'https://orukatx.com/about', preview=True)
rejects('Oruka Therapeutics', home.replace('12.17.2026','12.39.2026'), monitor.ORUKA_HOME, preview=True)
assert lilly['Official/Source page']==monitor.PRIMARY_RELEASE_INDEXES['Eli Lilly'][0]
assert orka['Official/Source page']==monitor.PRIMARY_RELEASE_INDEXES['Oruka Therapeutics'][0]
with patch.object(monitor, 'fetch', return_value=(home, monitor.ORUKA_HOME, 'requests')), \
     patch.object(monitor, 'fetch_browser', return_value=(orka_card, orka['Official/Source page'], 'playwright')), \
     patch.object(monitor, 'collect_page', side_effect=AssertionError('generic fallthrough')):
    result, failure = monitor.collect_with_preview(orka)
    assert failure is None and result[2][0]['url']==orka_url
with patch.object(monitor, 'fetch', side_effect=RuntimeError('HTTP 403')), \
     patch.object(monitor, 'fetch_requests', return_value=(home,monitor.ORUKA_HOME,'requests')):
    result, failure = monitor.collect_with_preview(orka)
    assert result is None and failure['status']=='FAIL'
    assert [x['url'] for x in failure['ir_preview']]==[orka_url]
with patch.object(monitor, 'fetch', side_effect=RuntimeError('HTTP 403')), \
     patch.object(monitor, 'fetch_requests', side_effect=RuntimeError('HTTP 403')):
    result, failure = monitor.collect_with_preview(orka)
    assert result is None and failure['status']=='FAIL' and 'ir_preview' not in failure
print('PASS: dated issuer cards, redirects, foreign links, duplicate & date rejection, Oruka preview isolation')

# M039: keep the complete multi-company loop offline, including generated feeds.
from unittest import TestCase
check = TestCase()
with patch.dict(monitor.os.environ, GITHUB_ACTIONS='true', GITHUB_REF='refs/heads/topic'):
    with check.assertRaisesRegex(RuntimeError, 'requires main'):
        monitor.guard_publication()
    with patch.dict(monitor.os.environ, GITHUB_REF='refs/heads/main'):
        monitor.guard_publication()

assert monitor.identity('https://x/a/?id=1&utm_source=test') == 'https://x/a?id=1'
assert monitor.identity('https://x/a?id=1') != monitor.identity('https://x/a?id=2')
assert monitor.identity('https://x/#release-1') != monitor.identity('https://x/#release-2')
mixed = (f'<a href="{wire}">Zealand Pharma voting rights</a>'
         f'<a href="{wire.replace("zealand-pharma","other")}">Another issuer announcement</a>')
with check.assertRaisesRegex(ValueError, 'partial Zealand'):
    monitor.issuer_cards('Zealand Pharma', monitor.ISSUER_INDEXES['Zealand Pharma'][0], mixed)

lund = next(c for c in r if c['Company'] == 'Lundbeck')
archive = {'items':[dict(url='https://example.org/c4208413', title='Old statement',
                         language='en', publishDate='2025-07-18T10:00:00Z')]}
with patch.object(monitor, 'fetch_requests', side_effect=[
        ('<div data-template="newsarchive" data-url="/data"></div>', '', ''),
        (json.dumps(archive), '', '')]):
    prior = monitor.collect_official_data(lund)[2][0]
assert monitor.release_day(prior).isoformat() == '2025-07-18'
history = [{'id':'df632581cf8bf3d01f9be15e5ce13ed789c5cf70b7c2deecfcf3f5fedcc9d5ba'}, {'id':'other'}]
assert monitor.public_events(history) == history[1:] and len(history) == 2

with tempfile.TemporaryDirectory() as directory, contextlib.ExitStack() as stack:
    root = Path(directory)
    with (root/'companies.csv').open('w', newline='') as file:
        writer = csv.DictWriter(file, fieldnames=r[0].keys())
        writer.writeheader()
        writer.writerows([r[0], lund])
    for name, value in replacement.items():
        stack.enter_context(patch.object(monitor, name, root/value.relative_to(replacement['ROOT'])))
    stack.enter_context(patch.dict(monitor.os.environ, GITHUB_ACTIONS='false'))
    stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
    stack.enter_context(patch.object(monitor, 'now', return_value='2026-12-27T12:00:00+00:00'))
    batch = [article(f'https://example.org/{i}', f'Release number {i}') for i in range(20)]

    def replay(items, route='primary', failed=False):
        def collect_fake(company):
            if company == lund:
                return ('archive', 'test', [batch[0]] + ([prior] if monitor.STATE.exists() else []))
            return (route, 'test', items)
        with patch.object(monitor, 'collect', side_effect=collect_fake):
            if failed:
                with check.assertRaises(SystemExit) as caught:
                    monitor.main()
                assert caught.exception.code == 2
            else:
                monitor.main()
        return monitor.read_history()[1]

    assert not replay(batch) and not replay(batch[:5]) and not replay(batch)
    fresh = dict(article('https://example.org/new', 'New result'),
                 published_date='Sun, 27 Dec 2026 12:00:00 GMT')
    unknown = article('https://example.org/check', 'Awaiting date')
    assert len(replay([fresh, unknown], 'rss', True)) == 1
    assert json.loads(monitor.STATUS.read_text())[r[0]['Company']]['pending_samples']
    # A missing alternate item remains reviewable without blocking a good primary.
    assert len(replay(batch)) == 1
    health = json.loads(monitor.STATUS.read_text())[r[0]['Company']]
    assert health['status'] == 'OK' and health['review_count'] == 1
    assert len(replay([fresh, dict(unknown, published_date='2026-12-27')], 'rss')) == 2
    assert len(replay(batch + [dict(fresh, url=fresh['url']+'?utm_medium=email')])) == 2
    entries = ET.parse(monitor.DOCS/'feed.xml').findall('.//item')
    assert len(entries) == 2 and sum(e.find('pubDate') is not None for e in entries) == 1
    # Crash after state replacement, before events. Recovery must not need the
    # item to remain on the next page. An independent edit must block replay.
    delayed = dict(article('https://example.org/late', 'Delayed listing'),
                   published_date='2026-12-27T11:00:00+00:00')
    original_save = monitor.save

    def interrupt(path, value):
        if path == monitor.EVENTS:
            raise OSError('interrupted event save')
        original_save(path, value)

    with patch.object(monitor, 'save', side_effect=interrupt), check.assertRaises(OSError):
        replay(batch + [delayed])
    intact = monitor.EVENTS.read_bytes()
    monitor.EVENTS.write_text('[]')
    with check.assertRaisesRegex(ValueError, 'independently'):
        monitor.read_history()
    assert monitor.EVENTS.read_text() == '[]'
    monitor.EVENTS.write_bytes(intact)
    recovered = replay(batch)
    assert len(recovered) == 3 and recovered[-1]['url'] == delayed['url']
    assert len(replay(batch + [delayed])) == 3
    assert not (root/'.legacy71-history-intent.json').exists()
    with patch.object(monitor, 'collect') as untouched:
        for path, bad in [(monitor.STATE, '{'), (monitor.EVENTS, '{}'), (monitor.EVENTS, '[')]:
            original = path.read_bytes()
            path.write_text(bad)
            before = [f.read_bytes() for f in (monitor.STATE, monitor.EVENTS)]
            with check.assertRaises(ValueError):
                monitor.main()
            assert before == [f.read_bytes() for f in (monitor.STATE, monitor.EVENTS)]
            path.write_bytes(original)
        untouched.assert_not_called()
print('PASS: multi-company history, 20/5/20, stale and pending dates, RSS, corrupt files, mixed wire and main guard')

# M040: mock transports, never make a real network call from validation.
def button_card(url, label):
    return f'<article><h3>Issuer announces new results</h3><a href="{url}">{label}</a></article>'


scholar = 'https://scholarrock.com/investors-media/press-releases/'
scholar_link = 'https://investors.scholarrock.com/news-releases/news-release-details/results'
fre = 'https://www.fresenius.com/news'
pdf = '/sites/default/files/2026-12/20261208_fse_pressrelease_sbi_0.pdf'
for listing, href, label in [(scholar, scholar_link, 'this Press Release'), (fre, pdf, '(PDF, 115kB)')]:
    raw = button_card(href, label)
    assert monitor.candidates(listing, raw)[0]['title'] == 'Issuer announces new results'
    if listing == fre:
        ambiguous = raw.replace('<h3>', '<h3>Neighbouring release</h3><h3>')
        held = monitor.candidates(fre, ambiguous)
        assert not held and held.holds == ['https://www.fresenius.com'+pdf]
        mixed = monitor.candidates(fre, ambiguous*2 + '<a href="/node/7472">Moody’s Ratings raises outlook for Fresenius to positive from stable</a>')
        instant45 = '2026-12-27T12:00:00Z'
        baseline45 = {'archive':[str(i) for i in range(9)]}
        resolved45 = {mixed[0]['url']:mixed[0]}
        result45 = monitor.classify('Fresenius',{'checked_at':instant45},baseline45,
                                    'archive',resolved45,[],instant45,holds=mixed.holds)
        assert result45[1] == resolved45
        with check.assertRaisesRegex(RuntimeError,'collapsed'):
            monitor.classify('Fresenius',{},baseline45,'archive',resolved45,[],instant45)
        assert len(mixed)==1 and mixed.holds == held.holds and mixed[0]['url'].endswith('/7472')
        with patch.object(monitor,'fetch',return_value=(ambiguous,fre,'requests')):
            assert monitor.collect_page(fre)[2].holds == held.holds
        continue
    with check.assertRaisesRegex(ValueError, 'unresolved'):
        monitor.candidates(listing, raw.replace('<h3>', '<h3>Neighbouring release</h3><h3>'))
paired = button_card(pdf, '(PDF, 163kB)').replace('<h3>', '<h3><a href="/node/7472">').replace('</h3>', '</a></h3>')
assert [a['url'] for a in monitor.candidates(fre, paired)] == ['https://www.fresenius.com/node/7472']

page = Mock(url=monitor.GRIFOLS)
page.goto.return_value.status = 200
monitor.navigate(page, monitor.GRIFOLS)
assert page.goto.call_args.kwargs['wait_until'] == 'commit'
page.locator.return_value.first.wait_for.assert_called_once()
page.goto.return_value.status = 403
with check.assertRaisesRegex(RuntimeError, '403'):
    monitor.navigate(page, monitor.GRIFOLS)
page.locator.return_value.first.wait_for.assert_called_once()
with patch.object(monitor, 'fetch', return_value=('html', 'https://example.org/news', 'requests')):
    with check.assertRaisesRegex(ValueError, 'Grifols listing redirect'):
        monitor.collect_page(monitor.GRIFOLS)
news = '/en/view-news/-/news/grifols-official-release'
assert len(monitor.candidates(monitor.GRIFOLS, button_card(news,'Grifols official release') +
                              button_card('/news/unrelated-content-with-long-slug', 'Unrelated story'))) == 1

denied = Mock(status_code=403)
denied.raise_for_status.side_effect = monitor.requests.HTTPError('403')
with patch.object(monitor.requests, 'get', return_value=denied),      patch.object(monitor, 'fetch_browser', side_effect=lambda url: monitor.navigate(page, url)):
    result, failure, trace = monitor.observed_collection({'Company':'Test', 'Official/Source page':'https://example.org/news?private=1'})
    assert result is None and failure['status'] == 'FAIL'
    assert [t['outcome'] for t in trace] == [403,403] and 'private' not in str(trace)
    assert not hasattr(monitor._observation, 'trace')

bay = next(c for c in r if c['Company'] == 'Bayer')
bay_xml = ('<rss><channel><item><title>Bayer announces research results</title>'
           '<link>https://www.bayer.com/media/en-us/bayer-announces-research-results/</link>'
           '<pubDate>Sun, 27 Dec 2026 08:00:00 GMT</pubDate></item></channel></rss>')
with patch.object(monitor, 'collect_page', side_effect=RuntimeError('403')),      patch.object(monitor, 'issuer_fallback', side_effect=RuntimeError('403')),      patch.object(monitor, 'fetch_requests') as read_feed:
    read_feed.return_value = bay_xml, monitor.BAYER_FEED, 'requests'
    assert monitor.collect(bay)[1].startswith('official-rss')
    read_feed.assert_called_once_with(monitor.BAYER_FEED)
    for xml, final in [(bay_xml, 'https://example.org/feed'),
                       (bay_xml.replace('www.bayer.com','example.org'), monitor.BAYER_FEED),
                       (bay_xml.replace('pubDate','unknown'), monitor.BAYER_FEED)]:
        read_feed.return_value = xml, final, 'requests'
        with check.assertRaisesRegex(RuntimeError, 'RSS also unavailable'):
            monitor.collect(bay)
print('PASS: issuer title isolation, Grifols navigation, HTTP trace and Bayer RSS controls')

# M041: dated first observation, delayed discovery and privacy-safe counts.
instant = '2026-12-27T12:00:00+00:00'
def dated_result(stamp, record=None):
    item = dict(delayed, published_date=stamp)
    return monitor.classify('Bayer', record or {}, {}, 'rss', {item['url']:item}, [], instant)[1:]

assert dated_result('2026-12-26T12:00:00Z')[0]
assert next(iter(dated_result('2026-12-26T11:59:59Z')[0].values()))['delayed']
assert dated_result('2026-12-27T12:01:00Z')[1]
assert dated_result('2026-12-24T10:00:00Z', {'checked_at':'2026-12-23T10:00:00Z'})[0]
assert dated_result('2025-07-18') == ({}, {})
for url, title in monitor.PDF_TITLES.items():
    original = {'company':'Fresenius', 'url':url, 'title':'(PDF, 115kB)'}
    assert monitor.display_event(original)['title'] == title
    assert original['title'] == '(PDF, 115kB)'
assert monitor.audit_counts({
    'a':dict(status='OK', review_count=2),
    'b':dict(status='RSS_ONLY'),
    'c':dict(status='FAIL', transport=[dict(outcome=403),dict(outcome='TimeoutError')]),
    'd':dict(status='FAIL', pending_samples=[{}]),
    'e':dict(status='FAIL', detail='Timeout 45000ms exceeded'),
    'f':dict(status='FAIL', detail='private message')}) == {
        'OK':1,'RSS_ONLY':1,'FAIL':4,'403':1,'TIMEOUT':1,'PENDING':1,'OTHER':1}
print('PASS: overlapping dates, review backlog, history recovery, PDF display and aggregate isolation')

# M042: synthetic issuer cards may supplement a failure, never clear it.
for issuer, (_, attribution) in monitor.WIRE_PAGES.items():
    listing = monitor.publisher_page(issuer)
    release = '/news-release/2025/07/18/123456/0/en/issuer-reports-results.html'
    raw = (f'<article><span><a href="{listing}">{attribution}</a></span>'
           f'<h3><a href="{release}">Issuer reports quarterly results</a></h3></article>')
    lead = monitor.publisher_cards(issuer, listing, raw)
    assert len(lead) == 1 and lead[0]['published_date'] == '2025-07-18'
    for invalid in [raw.replace(attribution+'</a>', 'Other</a>'),
                    raw.replace('<h3>', '</article><article><h3>'),
                    raw.replace(release, 'https://foreign.invalid'+release),
                    raw.replace('2025/07/18','2025/02/31')]:
        with check.assertRaises(ValueError):
            monitor.publisher_cards(issuer, listing, invalid)
    with check.assertRaises(ValueError):
        monitor.publisher_cards(issuer, listing+'-other', raw)
    company = next(c for c in r if c['Company'] == issuer)
    with patch.object(monitor, 'collect', side_effect=ValueError('403')), \
         patch.object(monitor, 'ir_preview', return_value=[]), \
         patch.object(monitor, 'fetch_requests', return_value=(raw, listing, 'requests')):
        collected, report = monitor.collect_with_preview(company)
        assert collected is None and report['status'] == 'FAIL' and report['publisher_preview'] == lead

cision = '<a href="/h--lundbeck-a-s/r/issuer-announcement,c12345">Issuer statement on trial results Fri, Jul 18, 2025 11:00 CEST</a>'
assert monitor.publisher_cards('Lundbeck', monitor.CISION, cision)[0]['published_date'] == '2025-07-18'
with check.assertRaises(ValueError):
    monitor.publisher_cards('Lundbeck', monitor.CISION, cision.replace('lundbeck','other'))
rss_item = ('<item><title>Novartis announces Avidity results</title>'
            '<link>https://www.novartis.com/news/media-releases/avidity-update</link>'
            '<pubDate>Sun, 27 Dec 2026 08:00:00 GMT</pubDate></item>')
global_feed = '<rss><channel>'+rss_item+rss_item.replace('Avidity','other').replace('avidity','other')+'</channel></rss>'
with patch.object(monitor, 'collect_page', side_effect=ValueError('403')), \
     patch.object(monitor, 'issuer_fallback', side_effect=ValueError('403')), \
     patch.object(monitor, 'fetch_requests') as read_global:
    good = (global_feed, monitor.NOVARTIS_GLOBAL, 'requests')
    read_global.return_value = good
    assert len(monitor.collect(avidity)[2]) == 1
    read_global.side_effect = [ValueError('403'), good]
    result = monitor.collect(next(c for c in r if c['Company']=='Novartis'))
    assert result[1].startswith('official-rss') and len(result[2]) == 2
    read_global.side_effect = None
    for invalid in [global_feed.replace('www.novartis.com','other.invalid'), global_feed.replace('pubDate','x')]:
        read_global.return_value = invalid, monitor.NOVARTIS_GLOBAL, 'requests'
        with check.assertRaises(ValueError):
            monitor.global_media_feed()

with tempfile.TemporaryDirectory() as location, patch.object(monitor,'DOCS',Path(location)), \
     patch.dict(monitor.os.environ, GITHUB_ACTIONS='true', GITHUB_REF='refs/heads/main',
                GITHUB_RUN_ID='12345', GITHUB_RUN_ATTEMPT='2', GITHUB_SHA='a'*40):
    statuses = {c['Company']:{'status':'OK','detail':'not for review'} for c in r}
    path = monitor.DOCS/'status.json'
    monitor.save(path, statuses)
    pointer = monitor.audit_pointer(statuses)
    data = json.loads(monitor.BeautifulSoup(pointer,'html.parser').script.string)
    assert data['counts']['OK'] == 71 and data['attempt']=='2' and 'not for review' not in pointer
    assert data['status_sha256'] == monitor.hashlib.sha256(path.read_bytes()).hexdigest()
    path.write_text('{}')
    with check.assertRaises(ValueError):
        monitor.audit_pointer(statuses)
    with patch.dict(monitor.os.environ,GITHUB_RUN_ID='bad-id'):
        assert not monitor.audit_pointer(statuses)
print('PASS: publisher attribution, separate global feed, failure isolation and daily run pointer')

# M043, run of 2026-12-27 07:47 UTC: live Novartis feed is hexML; one
# release arrived twice through PDF nodes and through two issuer hosts.
def hexml(number, title, day, language='en', joint=None):
    return (f'<press_release id="1{number}" joint_id="{joint or number}" language="{language}" type="5">'
            f'<published date="{day}T06:00:00"/><headline><![CDATA[{title}]]></headline>'
            f'<location href="https://rss.globenewswire.com/HexMLItem/Content/FullText/Attachments/All/Identifier/{number}'
            f'/language/{language}/keywordtags/true//timezone/UTC"/></press_release>')

def hexml_file(*rows):
    return '<?xml version="1.0" encoding="utf-8"?><hexML><body><press_releases>' + ''.join(rows) + '</press_releases></body></hexML>'

approval = 'Novartis receives example approval for a targeted treatment'
rows = [hexml(11, approval + '\u00ae', '2026-12-15'), hexml(12, 'Novartis provides update on an example Phase III study', '2026-12-21'),
        hexml(13, 'Novartis meldet Ergebnisse eines Beispiels', '2026-12-21', 'de')]
with patch.object(monitor, 'fetch_requests') as read_hexml:
    read_hexml.return_value = hexml_file(*rows), monitor.NOVARTIS_GLOBAL, 'requests'
    _, method, found = monitor.global_media_feed()
    assert method.startswith('official-rss') and [x['published_date'] for x in found] == ['2026-12-15', '2026-12-21']
    for broken in [hexml_file(), hexml_file(rows[0], rows[0]), hexml_file(hexml(14, 'Short', '2026-12-21')),
                   hexml_file(hexml(15, approval, '2026-13-41')), hexml_file(hexml(16, approval, '2026-12-21', joint=99)),
                   hexml_file(rows[0].replace('rss.globenewswire.com', 'rss.globenewswire.com.invalid'))]:
        read_hexml.return_value = broken, monitor.NOVARTIS_GLOBAL, 'requests'
        with check.assertRaises(ValueError):
            monitor.global_media_feed()

vrtx = 'https://investors.vrtx.com/news-events/press-releases'
page = '<a href="/news-releases/news-release-details/vertex-example-update">Vertex provides an example update</a>'
pdf = '<a href="/node/35281/pdf" title="Vertex provides an example update">PDF</a>'
assert [x['url'][-21:] for x in monitor.candidates(vrtx, page + pdf)] == ['vertex-example-update']
assert len(monitor.candidates(vrtx, pdf)) == 1

old = {'company': 'Novartis', 'title': approval, 'url': 'https://www.novartis.com/news/media-releases/example', 'detected_at': '2026-12-15T16:40:00+00:00'}
when = '2026-12-27T07:00:00+00:00'
assert monitor.cross_host_repeat('Novartis', found[0], [old], when)
assert not monitor.cross_host_repeat('Novartis', found[1], [old], when)
assert not monitor.cross_host_repeat('Bayer', found[0], [old], when)
assert not monitor.cross_host_repeat('Novartis', dict(old, url=old['url'] + '-weekly'), [old], when)
assert not monitor.cross_host_repeat('Novartis', found[0], [dict(old, published_date='2026-11-15')], when)
print('PASS: live-shape Novartis feed, paired node PDFs and cross-host repeats')

# M044: retrospective corrections must not become fresh notifications.
clock43 = '2026-12-27T04:00:00+00:00'
for issuer, records43 in monitor.CORRECTIONS.items():
    date43, title43, link43 = (records43[0][k] for k in ('published_date','title','url'))
    item43 = dict(url=link43, title=title43, published_date=date43)
    rec43 = monitor.reconcile(issuer, [item43, item43], [], clock43)
    assert any(x['url']==link43 and x['kind']=='verified' for x in rec43)
    assert not any(x['url']==link43 for x in monitor.reconcile(issuer, [item43], [dict(item43, company=issuer)], clock43))
    assert not monitor.classify(issuer, {'checked_at':'2026-12-01T00:00:00Z'}, {},
                                'archive', {link43:item43}, [], clock43)[1]
assert {'Novartis','Zealand Pharma','Bayer','Lonza','Oruka Therapeutics'} <= monitor.CORRECTIONS.keys()
pdf43 = dict(company='Example', id='a', title='Study ABC positive results for the treatment of condition X',
             url='https://example.org/node/123/pdf', published_date='2026-12-14')
html43 = dict(pdf43, id='b', url='https://example.org/detail')
assert monitor.public_events([pdf43]) == [pdf43]
one43, = monitor.public_events([pdf43, html43])
assert one43['id']=='a' and one43['url']==html43['url'] and one43['alternate_urls']==[pdf43['url']]
assert len(monitor.public_events([pdf43,dict(html43,published_date='2026-12-15')]))==2
assert len(monitor.public_events([pdf43,dict(html43,company='Other')]))==2
assert len(monitor.reconcile('Example',[pdf43,html43],[],clock43))==1
assert not monitor.reconcile('Example',[dict(pdf43,published_date='2026-12-13')],[],clock43)
modal43 = 'https://en.kelun-biotech.com/newsCenter.aspx?mid=18'
assert len(monitor.public_events([dict(pdf43,url=modal43),dict(html43,url=modal43,title='Different')]))==2
with patch.object(monitor,'collect_page',side_effect=RuntimeError('403')), patch.object(
        monitor,'issuer_fallback',return_value=('index','secondary',[html43])), patch.object(
        monitor,'fetch_requests',return_value=(bay_xml,monitor.BAYER_FEED,'requests')):
    assert len(monitor.collect(bay)[2])==2
for issuer in ['Lonza','Zealand Pharma']:
    date43, link43 = (monitor.CORRECTIONS[issuer][0][k] for k in ('published_date','url'))
    cards43 = monitor.issuer_cards(issuer,monitor.ISSUER_INDEXES[issuer][0],
                                  f'<a href="{link43}">{issuer} announces important company news</a>')
    assert cards43[0]['published_date']==date43
print('PASS: five historical corrections, 14-day review, modality, issuer and release separation')
undated43 = [dict(x, published_date=None, detected_at=clock43) for x in (pdf43, html43)]
assert len(monitor.public_events(undated43)) == 1
undated43[1]['detected_at'] = '2026-12-27T04:30:00+00:00'
assert len(monitor.public_events(undated43)) == 2

assert monitor.candidates(vrtx, page + pdf)[0]['alternate_urls'] == ['https://investors.vrtx.com/node/35281/pdf']

other43 = dict(html43, id='c', url='https://example.org/second')
assert len(monitor.public_events([html43, other43])) == 2
assert len(monitor.reconcile('Example',[html43, other43],[],clock43)) == 2
for day44, expected in [('2026-12-12',0), ('2026-12-13',0), ('2026-12-14',1),
                        ('2026-12-13T14:59:59Z',0), ('2026-12-13T15:00:00Z',1),
                        ('2026-12-27T04:01:00Z',0), (None,0)]:
    assert len(monitor.reconcile('Example',[dict(html43,published_date=day44)],[],clock43)) == expected
wire44 = dict(url=monitor.CORRECTIONS['Zealand Pharma'][0]['url'].replace('/0/en/', '/1/en/'),
              title='Another syndicated URL',published_date='2026-12-21')
assert monitor.corrected('Zealand Pharma',wire44)
assert len(monitor.reconcile('Zealand Pharma',[wire44],[],'2027-02-10T04:00:00Z')) == 1
assert monitor.public_events([pdf43,html43])[0]['merge_reason']=='format'
print('PASS: distinct article IDs, alternate wire, long outage, JST rolling boundaries')

plain48 = 'https://www.sarepta.com/newsroom/when-timing-matters-micahs-duchenne-story'
for encoded48 in ['index%2Ephp','index%2ephp']:
    alt48 = plain48.replace('/newsroom/', '/'+encoded48+'/newsroom/')
    assert monitor.identity(alt48) == plain48
    assert monitor.identity(alt48+'?id=2') != plain48
    for foreign in [alt48.replace('sarepta.com','example.org'),alt48.replace('newsroom','products')]:
        assert monitor.identity(foreign) == foreign
    assert not monitor.classify('Sarepta Therapeutics', {'retired':[alt48]}, {'list':[]},'list',
                                {plain48:article(plain48,'Story headline')}, [], clock43)[1]
pair48 = [dict(company='Sarepta Therapeutics',title='Story headline',detected_at=clock43,id=str(i),url=u)
          for i,u in enumerate([alt48,plain48])]
joined48, = monitor.public_events(pair48)
assert joined48['id']=='0' and joined48['url']==plain48 and pair48[0]['url']==alt48
batch48 = [dict(pair48[0],id='prior'+str(i),url='https://example.org/'+str(i)) for i in range(299)] + pair48
with tempfile.TemporaryDirectory() as d, patch.object(monitor,'DOCS',Path(d)):
    monitor.make_feeds(monitor.public_events(batch48),[{'Company':'Sarepta Therapeutics'}],
                       monitor.public_events(batch48,before_aliases=True))
    for rss48 in Path(d).rglob('*.xml'):
        ids48 = [x.findtext('guid') for x in ET.parse(rss48).findall('.//item')]
        assert len(ids48)==299 and 'prior0' not in ids48 and '0' in ids48
print('PASS: Sarepta encoded paths, distinct parameters, stable IDs and no RSS backfill')

for input49, output49 in [('Thu, 17 Dec 2026 06:59:00 -0500','2026-12-17'),
                          ('2026-12-18T17:00:00+00:00','2026-12-19'),
                          ('2026-12-18','2026-12-18')]:
    original49 = dict(html43,published_date=input49)
    normalized49, = monitor.reconcile('Example',[original49],[],clock43)
    assert normalized49['published_date']==output49 and original49['published_date']==input49
items49 = {key:article('https://example.org/'+key,'Unknown date') for key in ['seen','pending','new']}
items49['dated']=html43
assert monitor.new_undated({},items49,set())==0
assert monitor.new_undated({'pending':{'pending':{}}},items49,{'seen'})==1
assert monitor.new_undated({'checked_at':clock43},items49,set(items49))==0
print('PASS: normalized review days and first-observation-only unknown dates')

# Live BMS feed sample retained by 52189468269.
bms47 = dict(url='https://news.bms.com/news/details/2026/Bristol-Myers-Squibb-to-Report-Results-for-Fourth-Quarter-2026-on-February-2-2027/default.aspx',
             title='Bristol Myers Squibb to Report Results for Fourth Quarter 2026 on February 2, 2027',
             published_date='Thu, 17 Dec 2026 06:59:00 -0500')
at47 = '2026-12-27T23:40:50+00:00'
def delayed47(items, prior=None, events=None):
    prior = prior or {}
    return monitor.classify(monitor.BMS, prior, {'feed':prior.get('urls',[])},'feed',
                            {x['url']:x for x in items},events or [],at47)[1]

known47 = {'checked_at':at47,'urls':[bms47['url']]}
review47 = dict(known47, review_window=[dict(bms47,kind='review')])
assert not delayed47([bms47],known47)
assert delayed47([bms47],review47)[bms47['url']]['delayed']
assert delayed47([bms47])[bms47['url']]['delayed']
assert not delayed47([dict(bms47,published_date='2026-12-14')])
assert delayed47([dict(bms47,published_date='2026-12-15')])
many47 = [dict(bms47,url=bms47['url']+'?id='+str(i)) for i in range(30)]
assert len(delayed47(many47,{'checked_at':at47}))==2
outage47 = {'checked_at':'2026-12-23T23:40:50Z'}
recovery47 = [dict(x,published_date=f'2026-12-{24+i}T12:00:00Z') for i,x in enumerate(many47[:4])]
assert len(delayed47(recovery47,outage47))==4
assert delayed47([dict(bms47,published_date='2026-12-13')],{'checked_at':'2026-12-08T00:00:00Z'})
group47 = []
for i47 in range(7):
    n47 = f'Issuer{i47}'
    recovered47 = monitor.classify(n47,outage47,{},'feed',
        {x['url']:x for x in recovery47[:2]},group47,at47)[1]
    group47.extend(dict(x,company=n47,detected_at=at47) for x in recovered47.values())
assert len(group47)==14 and not any(x.get('delayed') for x in group47)
past47 = [dict(company='Other', delayed=True,detected_at=at47) for i in range(5)]
assert not delayed47(many47, events=past47)
assert len(delayed47(many47, events=past47[:4]))==1
assert delayed47([dict(bms47,published_date='2026-12-28')],events=past47)
with tempfile.TemporaryDirectory() as d, patch.object(monitor,'DOCS',Path(d)):
    saved47=dict(bms47,company=monitor.BMS,id='bms47',delayed=True,detected_at=at47)
    assert not delayed47([bms47],review47,[saved47])
    monitor.make_feeds([saved47],[{'Company':monitor.BMS}])
    for feed47 in Path(d).rglob('*.xml'):
        assert '遅延検知' in ET.parse(feed47).findtext('.//item/title')
print('PASS: BMS delayed detection, rolling budgets, labelled feeds and repeat protection')

with tempfile.TemporaryDirectory() as folder50:
    catalog50 = Path(folder50)/'test.json'
    row50 = monitor.CORRECTIONS['Bayer'][0]
    for invalid50 in [[],[row50,row50],[dict(row50,company='Unknown')],[dict(row50,url='http://example.org/a')],
                      [dict(row50,published_date='2026-02-31')],[{'title':'missing fields'}]]:
        catalog50.write_text(json.dumps(invalid50))
        with check.assertRaises(ValueError):
            monitor.load_corrections(catalog50)
    catalog50.write_text(json.dumps([row50,dict(row50,url='https://www.bayer.com/another-item')]))
    with patch.object(monitor,'CORRECTIONS',monitor.load_corrections(catalog50)):
        assert len(monitor.reconcile('Bayer',[],[],clock43))==2
        assert len(monitor.reconcile('Bayer',[],[row50],clock43))==1
print('PASS: validated correction data, duplicate rejection and multiple entries per issuer')
