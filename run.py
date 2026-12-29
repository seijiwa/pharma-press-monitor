import csv, json, os, re, hashlib, html, time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urljoin, urlparse
from concurrent.futures import ThreadPoolExecutor
import tempfile
import threading
import unicodedata
from email.utils import parsedate_to_datetime
from urllib.parse import unquote_plus, urlsplit, urlunsplit
import requests
from bs4 import BeautifulSoup
from feedgen.feed import FeedGenerator

ROOT=Path(__file__).resolve().parent; DATA=ROOT/'data'; DOCS=ROOT/'docs'
STATE=DATA/'state.json'; EVENTS=DATA/'events.json'; STATUS=DATA/'status.json'
UA='PharmaPressMonitor/1.0 (+GitHub Actions; official newsroom monitor)'
KEYWORDS=re.compile(r'(press|news|release|media|announcement|investor|article|story|202[0-9]|20[0-9]{2})',re.I)
EXCLUDE=re.compile(r'(privacy|cookie|terms|contact|career|job|facebook|linkedin|twitter|instagram|youtube|login|search|subscribe|mailto:|javascript:)',re.I)

def now(): return datetime.now(timezone.utc).isoformat()
def norm(u):
    if not u: return ''
    u=u.split('#')[0]
    return u[:-1] if u.endswith('/') else u

# Each pool worker collects one issuer at a time. Never publish headers,
# query strings, bodies, exception messages or runner identities in the trace.
_observation = threading.local()


def observe(url, method, outcome):
    trace = getattr(_observation, 'trace', None)
    if trace is not None:
        trace.append({'host': urlparse(url).hostname, 'method': method, 'outcome': outcome})


def observed_request(request, url, **kwargs):
    try:
        response = request(url, **kwargs)
    except Exception as exc:
        observe(url, 'requests', type(exc).__name__)
        raise
    observe(url, 'requests', response.status_code)
    return response


def observed_get(url, **kwargs):
    return observed_request(requests.get, url, **kwargs)


def observed_post(url, **kwargs):
    return observed_request(requests.post, url, **kwargs)


def observed_collection(company):
    _observation.trace = []
    try:
        result, failure = collect_with_preview(company)
        return result, failure, _observation.trace
    finally:
        del _observation.trace


GRIFOLS = 'https://www.grifols.com/en/newsroom'


def navigate(page, url):
    grifols = norm(url) == GRIFOLS
    try:
        response = page.goto(url, wait_until='commit' if grifols else 'domcontentloaded',
                             timeout=45000)
    except Exception as exc:
        observe(url, 'playwright', type(exc).__name__)
        raise
    observe(url, 'playwright', response.status if response else 'no-response')
    if not response or response.status >= 400:
        raise RuntimeError(f'Official page HTTP {response.status if response else "unknown"}')
    if grifols:
        if norm(page.url) != GRIFOLS:
            raise ValueError('unexpected Grifols newsroom redirect')
        page.locator('a[href*="/en/view-news/-/news/"]').first.wait_for(
            state='attached', timeout=15000)


def fetch_requests(url):
    r=observed_get(url,headers={'User-Agent':UA},timeout=35,allow_redirects=True)
    r.raise_for_status()
    if 'charset=' not in r.headers.get('content-type','').lower(): r.encoding='utf-8'
    return r.text, r.url, 'requests'

def fetch_browser(url):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b=p.chromium.launch(headless=True)
        page=b.new_page(viewport={'width':1440,'height':1200})
        navigate(page, url)
        try: page.wait_for_load_state('networkidle',timeout=15000)
        except Exception: pass
        page.evaluate('window.scrollTo(0, document.body.scrollHeight)'); page.wait_for_timeout(1200)
        out=(page.content(),page.url,'playwright'); b.close(); return out

def fetch(url):
    try:
        text,final,method=fetch_requests(url)
        soup=BeautifulSoup(text,'html.parser')
        if len(soup.find_all('a')) >= 8 and len(soup.get_text(' ',strip=True)) >= 500:
            return text,final,method
    except Exception: pass
    return fetch_browser(url)

BMS = 'Bristol Myers Squibb'


def bms_release(url):
    return bool(re.fullmatch(
        r'https://news\.bms\.com/news/(?:details|corporate-financial)/20\d{2}/'
        r'[\w.%~-]+(?:/default\.aspx)?/?', url, re.I))


def bayer_release(link, title):
    # Product and court releases can omit the issuer's name. Require a
    # matching headline on the already host- and path-checked newsroom.
    if 'bayer' in title.lower():
        return True
    words = re.findall(r'[a-z0-9]+', title.lower())
    return len(words) >= 5 and '-'.join(words) == urlparse(link).path.rstrip('/').split('/')[-1].lower()


# A short headline list is useful during an archive outage but cannot
# establish archive health. Never feed it into the normal event baseline.
IR_HOSTS = {
    'Eli Lilly': 'investor.lilly.com',
    'Vertex Pharmaceuticals': 'investors.vrtx.com',
    'Supernus Pharmaceuticals': 'ir.supernus.com',
    'Denali Therapeutics': 'investors.denalitherapeutics.com',
    'Structure Therapeutics': 'ir.structuretx.com',
    'Regeneron': 'investor.regeneron.com',
}


def ir_preview(name):
    origin = 'https://' + IR_HOSTS[name]
    response = observed_get(origin + '/', headers={'User-Agent': UA},
                            timeout=8, allow_redirects=False)
    if response.status_code != 200:
        raise ValueError(f'IR HTTP {response.status_code}')
    links = {}
    for item in candidates(origin + '/', response.text):
        url = item['url']
        if (re.fullmatch(re.escape(origin) + r'/news-releases/news-release-details/[\w-]+', url)
                and len(item['title']) >= 20):
            links[url] = item
    return list(links.values())[:5]



# Issuer-attributed distributor pages provide leads only. Never promote their
# presence to issuer archive success or write these URLs into event history.
WIRE_ORIGIN = 'https://www.globenewswire.com'
WIRE_DIR = WIRE_ORIGIN + '/en/search/organization/'
WIRE_PAGES = {
    'Zealand Pharma': ('Zealand%2520Pharma', 'Zealand Pharma'),
    'Oruka Therapeutics': ('Oruka%2520Therapeutics%CE%B4%2520Inc%C2%A7', 'Oruka Therapeutics, Inc.'),
    'Structure Therapeutics': ('Structure%2520Therapeutics%2520Inc%C2%A7', 'Structure Therapeutics Inc.'),
    'Regeneron': ('Regeneron%2520Pharmaceuticals%CE%B4%2520Inc%C2%A7', 'Regeneron Pharmaceuticals, Inc.'),
    'Supernus Pharmaceuticals': ('Supernus%CE%B4%2520Inc', 'Supernus, Inc.'),
    'Denali Therapeutics': ('Denali%2520Therapeutics%2520Inc%C2%A7', 'Denali Therapeutics Inc.'),
}
CISION = 'https://news.cision.com/h--lundbeck-a-s'
NOVARTIS_GLOBAL = 'https://www.feeds.novartis.com/media-releases/production/rss_live_2021-06-18-utc.xml'


def publisher_page(name):
    return CISION if name == 'Lundbeck' else WIRE_DIR + WIRE_PAGES[name][0]


def publisher_cards(name, final, raw):
    listing = publisher_page(name)
    if norm(final) != listing:
        raise ValueError('publisher redirect')
    soup = BeautifulSoup(raw, 'html.parser')
    cards = {}
    for a in soup.select('a[href]'):
        link = urljoin(final, a['href']).split('?')[0].split('#')[0]
        title = ' '.join(a.stripped_strings).strip()
        if not title or a.find_parent(['nav', 'footer', 'header']):
            continue
        if name == 'Lundbeck':
            if '/r/' not in link:
                continue
            match = re.fullmatch(re.escape(CISION) + r'/r/[a-z0-9-]+(?:,|%2[Cc])c(\d+)', link)
            if not match:
                raise ValueError('foreign distributor release')
            date = re.search(r'\b(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun), (\w{3} \d{1,2}, \d{4}) \d\d:\d\d (?:CET|CEST|EST|EDT|GMT|UTC)\b', title)
            if not date:
                continue
            day = datetime.strptime(date[1], '%b %d, %Y').date()
            title = title[:date.start()].strip()
            key = match[1]
        else:
            if '/news-release/' not in link:
                continue
            match = re.fullmatch(re.escape(WIRE_ORIGIN) + r'/news-release/(\d{4}/\d{2}/\d{2})/(\d+)/\d+/en/[\w%-]+\.html', link)
            if not match:
                raise ValueError('foreign distributor release')
            source = a.find_previous('a', href=re.compile(r'/search/organization/'))
            if (source is None or norm(urljoin(final, source['href'])) != listing
                    or source.get_text(' ', strip=True) != WIRE_PAGES[name][1]):
                raise ValueError('publisher attribution mismatch')
            # A preceding source outside the same card is not evidence.
            for parent in list(a.parents)[:6]:
                if parent.name in ('body', 'html', '[document]'):
                    raise ValueError('unbound publisher source')
                sources = parent.select('a[href*="/search/organization/"]')
                if not sources:
                    continue
                targets = {urljoin(final, el['href']).split('?')[0].split('#')[0]
                           for el in parent.select('a[href*="/news-release/"]')}
                if len(sources) != 1 or sources[0] is not source or targets != {link}:
                    raise ValueError('ambiguous distributor card')
                break
            else:
                raise ValueError('missing publisher card')
            day = datetime.strptime(match[1], '%Y/%m/%d').date()
            key = match[2]
        if len(title) < 16 or day > (datetime.now(timezone.utc)+timedelta(hours=14)).date():
            continue
        cards.setdefault(key, dict(title=title[:500], url=link, published_date=day.isoformat()))
    if not cards:
        raise ValueError('no verifiable publisher leads')
    return sorted(cards.values(), key=lambda item:item['published_date'], reverse=True)[:10]


def publisher_preview(name):
    raw, final, _ = fetch_requests(publisher_page(name))
    return publisher_cards(name, final, raw)


HEXML_LINK = re.compile(r'https://rss\.globenewswire\.com/HexMLItem/Content/FullText/[\w/]*?/Identifier/(\d+)/language/en/[\w/]*')


def hexml_releases(root):
    # The live production file is hexML, not RSS. Its date has no stated zone,
    # so keep only the calendar date. German copies repeat English releases.
    items = {}
    for node in root.findall('./body/press_releases/press_release'):
        if node.get('language') != 'en':
            continue
        place, stamp = node.find('location'), node.find('published')
        url = (place.get('href') if place is not None else '') or ''
        match = HEXML_LINK.fullmatch(url)
        title = ' '.join(BeautifulSoup(node.findtext('headline') or '', 'html.parser').get_text(' ', strip=True).split())
        day = ((stamp.get('date') if stamp is not None else '') or '')[:10]
        if (not match or match[1] != node.get('joint_id') or len(title) < 16
                or not re.fullmatch(r'\d{4}-\d\d-\d\d', day) or url in items):
            raise ValueError('invalid global release')
        items[url] = dict(url=url, title=title[:500], published_date=day, score=3)
        if not release_time(items[url]):
            raise ValueError('invalid global release')
    if not items:
        raise ValueError('no verified global releases')
    return list(items.values())


def global_media_feed():
    # Global Media Releases / Production, https://www.feeds.novartis.com/
    import xml.etree.ElementTree as ET
    raw, final, _ = fetch_requests(NOVARTIS_GLOBAL)
    if final != NOVARTIS_GLOBAL:
        raise ValueError('unexpected global feed redirect')
    root = ET.fromstring(raw.encode('utf-8'))
    if root.tag == 'hexML':
        return final, 'official-rss-global-media', hexml_releases(root)
    items = {}
    for node in root.findall('./channel/item'):
        url = norm((node.findtext('link') or '').strip())
        title = (node.findtext('title') or '').strip()
        item = dict(url=url, title=title[:500], published_date=(node.findtext('pubDate') or '').strip(), score=3)
        if (not re.fullmatch(ISSUER_INDEXES['Novartis'][1], url) or len(title) < 16
                or not release_time(item) or url in items):
            raise ValueError('invalid global release')
        items[url] = item
    if not items:
        raise ValueError('no verified global releases')
    return final, 'official-rss-global-media', list(items.values())


def collect_with_preview(company):
    try:
        return collect(company), None
    except Exception as failure:
        name = company['Company']
        record = {'status': 'FAIL', 'checked_at': now(), 'detail': str(failure)[:300],
                  'source_url': company['Official/Source page'].strip()}
        if name == 'Oruka Therapeutics':
            try:
                raw, final, _ = fetch_requests(ORUKA_HOME)
                record['ir_preview'] = primary_release_cards(name, final, raw, preview=True)[:5]
                record['detail'] += f"; limited corporate homepage links: {len(record['ir_preview'])}"
            except Exception as exc:
                record['detail'] += f'; corporate preview unavailable: {str(exc)[:100]}'
        elif name in IR_HOSTS:
            try:
                record['ir_preview'] = ir_preview(name)
                record['detail'] += f"; limited IR links: {len(record['ir_preview'])}"
            except Exception as exc:
                record['detail'] += f'; IR preview unavailable: {str(exc)[:100]}'
        if name in WIRE_PAGES or name == 'Lundbeck':
            try:
                record['publisher_preview'] = publisher_preview(name)
                record['detail'] += f"; distributor leads: {len(record['publisher_preview'])}"
            except Exception as exc:
                record['detail'] += f'; distributor unavailable ({type(exc).__name__})'
        return None, record


BUTTON = re.compile(r'(?:read more(?: about)? )?this press release|\(PDF,\s*[0-9.,]+\s*[km]b\)', re.I)


NODE_PDF = re.compile(r'/node/\d+/pdf$')


def headline_key(title):
    return ''.join(ch for ch in unicodedata.normalize('NFKD', title).casefold() if ch.isalnum())


def cross_host_repeat(name, item, events, checked):
    # One release can appear on the newsroom, IR host and feed under different
    # URLs. Same-host repeats stay separate: weekly notices reuse a headline.
    key = headline_key(item['title'])
    if len(key) < 30:
        return None
    host = urlparse(item['url']).hostname
    for event in reversed(events):
        if (event['company'] != name or urlparse(event['url']).hostname == host
                or headline_key(event['title']) != key):
            continue
        first, second = release_day(event), release_day(item)
        if first and second and first != second and not (
                release_time(event) and release_time(event).tzinfo
                and release_time(item) and release_time(item).tzinfo
                and release_time(event) == release_time(item)):
            continue
        if first and second:
            if abs((first - second).days) <= 1:
                return event
        elif abs(datetime.fromisoformat(checked) - datetime.fromisoformat(event['detected_at'])) <= timedelta(days=30):
            return event
    return None


def local_headline(anchor, page_url, target):
    # Stop at the first card with a heading. Do not borrow a neighbouring title.
    for parent in list(anchor.parents)[:5]:
        if parent.name in ('body', 'html', 'main', '[document]'):
            break
        headings = parent.select('h2,h3,h4,h5,h6')
        if not headings:
            continue
        targets = {norm(urljoin(page_url, a['href'])) for a in parent.select('a[href]')
                   if not a['href'].startswith('#')}
        if len(headings) == 1 and target.endswith('.pdf') and len(targets) == 2:
            primary = headings[0].select_one('a[href]')
            if primary:
                node = norm(urljoin(page_url, primary['href']))
                if re.fullmatch(r'https://www\.fresenius\.com/node/\d+', node) and targets == {node, target}:
                    return node
        if len(headings) != 1 or targets != {target}:
            return ''
        title = headings[0].get_text(' ', strip=True)
        if len(title) >= 12 and not BUTTON.fullmatch(title) and title.lower() not in (
                'press releases', 'news releases', 'latest news', 'featured news'):
            return title
        break
    return ''


class ReleaseList(list):
    """Quarantined buttons never enter the event or seen-URL lists."""
    def __init__(self, items, holds):
        super().__init__(items)
        self.holds = sorted(holds)


def candidates(page_url, raw):
    if urlparse(page_url).hostname == 'investors.immunome.com' and '/.well-known/sgcaptcha' in page_url:
        raise RuntimeError('Immunome returned a verification challenge, not an archive')
    soup=BeautifulSoup(raw,'html.parser')
    host=urlparse(page_url).netloc.lower().removeprefix('www.')
    if host == 'grifols.com' and norm(page_url) != GRIFOLS:
        raise ValueError('unexpected Grifols listing')
    unresolved = set()
    items={}
    # Kelun displays article cards in dialogs and supplies no permanent article URL.
    # The date/title key detects changes; RSS opens the official listing.
    if host == 'en.kelun-biotech.com':
        for card in soup.select('.item.href'):
            heading=card.select_one('h3'); date=card.select_one('.time')
            if heading and date:
                title=heading.get_text(' ',strip=True)
                key=hashlib.sha256((date.get_text(strip=True)+'|'+title).encode()).hexdigest()
                items[key]={'url':page_url,'key':page_url+'#release-'+key,'title':title,'score':5}
        return list(items.values())
    for el in soup.select('nav, header, footer, [role="navigation"]'): el.decompose()
    for a in soup.find_all('a',href=True):
        href=a['href'].strip()
        if not href or href.startswith(('#','javascript:','mailto:')): continue
        n=norm(urljoin(page_url,href)); parsed=urlparse(n)
        if parsed.scheme not in ('http','https'): continue
        h=parsed.netloc.lower().removeprefix('www.')
        if h!=host and not h.endswith('.'+host) and not host.endswith('.'+h): continue
        path=parsed.path.lower()
        if re.search(r'/(privacy|cookie|terms|contact|careers?|jobs?|search|subscribe|governance|sustainability|capabilities|production-systems)(/|$)',path): continue
        # Match article routes, never the mere presence of "news" in a host/menu.
        article=bool(re.search(r'/20[0-9]{2}[-/]\d{2}[-/]\d{2}|news-release-details/|press-release-detail/|news-details/|press-releases/detail/|pressreleasedetail\?|newsdetail|newsdetails|/node/\d+|/media/releases/med-|/news_releases/\d{4}/|/news/\d{4}/|/release/\d+',n,re.I))
        if host == 'grifols.com':
            if not re.fullmatch(r'https://www\.grifols\.com/en/view-news/-/news/[a-z0-9-]+', n):
                continue
            article = True
        if host == 'news.bms.com':
            if not bms_release(n):
                continue
            article = True
        if not article:
            article=bool(re.search(r'/(?:news(?:room|-releases)?|press[-_]releases?|media-releases|company-announcements)/[^/?]+',path) and len(path.rstrip('/').split('/')[-1].split('-'))>=4)
        routes={
            'akesobio.com':r'/en/media/akeso-news/[0-9][^/]*',
            'daiichisankyo.com':r'/files/news/pressrelease/pdf/.*\.pdf$',
            'sumitomo-pharma.com':r'/news/(?:20[0-9]{6}[^/]*\.html|assets/pdf/[^/]+\.pdf)$',
            'investors.immunome.com':r'^/immunome-[a-z0-9-]+$',
        }
        if host in routes and re.search(routes[host],path): article=True
        if not article: continue
        texts=[a.get_text(' ',strip=True),a.get('aria-label',''),a.get('title','')]
        heading=a.find(re.compile('^h[1-6]$'))
        if heading: texts.insert(0,heading.get_text(' ',strip=True))
        txt=' '.join((heading.get_text(' ',strip=True) if heading else max(texts,key=len)).split())
        txt=re.sub(r'^Read more(?: about|:| -)?\s*', '', txt, flags=re.I)
        if host in ('fresenius.com', 'scholarrock.com', 'investors.scholarrock.com') and BUTTON.fullmatch(txt):
            txt = local_headline(a, page_url, n)
            if txt.startswith('https://www.fresenius.com/node/'):
                unresolved.add(txt)
                continue
            if not txt:
                unresolved.add(n)
                continue
        if host == 'alkermes.com':
            if '/news-releases/news-release-details/' not in path: continue
            card=a.parent.parent
            for paragraph in card.find_all('p'):
                value=paragraph.get_text(' ',strip=True)
                if len(value)>40:
                    txt=re.sub(r'^[A-Z][a-z]+ \d{1,2}, \d{4}\s*','',value); break
        if host == 'enanta.com':
            card=a.find_parent(class_='home_news')
            if card:
                title=next((p for p in card.find_all('p') if not p.find('a')),None)
                if title: txt=title.get_text(' ',strip=True)
        if host == 'en.innoventbio.com':
            card=a.find_parent(class_='data_row')
            if card and card.select_one('.div_content'): txt=card.select_one('.div_content').get_text(' ',strip=True)
        if host == 'sumitomo-pharma.com' and path.endswith('.pdf'):
            # PDF-only releases have their headline beside the PDF button.
            card=a.find_parent('li') or a.find_parent('dd')
            if card:
                primary=card.select_one('a[href*=".html"]')
                if primary: continue
                txt=re.sub(r'（PDF/[^）]+）','',card.get_text(' ',strip=True)).strip()
        if len(txt)<12 or re.fullmatch(r'(Read (the )?(Press Release|Release|Media Update|more)|Discover More|More|Download PDF)',txt,re.I):
            parent=a.parent
            for _ in range(5):
                if parent is None: break
                title=parent.find(re.compile('^h[1-6]$')) or parent.select_one('[class*="title"], [class*="Title"], .text-bold')
                if title and len(title.get_text(' ',strip=True))>=12 and title.get_text(' ',strip=True) not in ('Featured News','Press Releases','News Releases'):
                    txt=' '.join(title.get_text(' ',strip=True).split()); break
                parent=parent.parent
        if len(txt)<12 or n==norm(page_url): continue
        if re.fullmatch(r'(Read (the )?(Press Release|Release|Media Update|more)|Discover More|More|Download PDF)',txt,re.I): continue
        if n not in items or len(txt)>len(items[n]['title']):
            items[n]={'url':n,'title':txt[:500],'score':3}
    holds = unresolved - items.keys()
    if holds and host != 'fresenius.com':
        raise ValueError('unresolved release button without unique headline')
    # A node PDF is the same release only when its article is listed too.
    articles = {headline_key(x['title']): x for u, x in items.items() if not NODE_PDF.search(u)}
    result = []
    for u, x in items.items():
        sibling = articles.get(headline_key(x['title']))
        if NODE_PDF.search(u) and sibling:
            sibling.setdefault('alternate_urls', []).append(u)
        else:
            result.append(x)
    return ReleaseList(result, holds) if holds else result

def read_history():
    recover_history()
    # A new local installation may bootstrap. Production must never reset.
    if not STATE.exists() and not EVENTS.exists() and os.getenv('GITHUB_ACTIONS') != 'true':
        return {}, []
    state = json.loads(STATE.read_text(encoding='utf-8'))
    events = json.loads(EVENTS.read_text(encoding='utf-8'))
    return validate_history(state, events)


def validate_history(state, events):
    if not isinstance(state, dict) or not state or not isinstance(events, list):
        raise ValueError('invalid monitor history')
    for record in state.values():
        if (record.get('parser_version') != 3 or not record.get('final_url')
                or record['count'] != len(record['urls'])
                or datetime.fromisoformat(record['checked_at']).tzinfo is None):
            raise ValueError('invalid company baseline')
        for links in [record['urls'], record.get('retired', []), *record.get('routes', {}).values()]:
            if not isinstance(links, list) or not all(isinstance(u, str) and u for u in links):
                raise ValueError('invalid history keys')
        if not isinstance(record.get('pending', {}), dict):
            raise ValueError('invalid pending history')
        for key, candidate in record.get('pending', {}).items():
            if (not key or not candidate['title'] or not candidate['url']
                    or datetime.fromisoformat(candidate['since']).tzinfo is None):
                raise ValueError('invalid pending candidate')
    if os.getenv('GITHUB_ACTIONS') == 'true' and not events:
        raise ValueError('empty production event archive')
    ids = set()
    for event in events:
        if (not all(isinstance(event.get(k), str) and event[k] for k in
                    ('id','company','title','url','detected_at'))
                or event['company'] not in state or event['id'] in ids or datetime.fromisoformat(event['detected_at']).tzinfo is None):
            raise ValueError('invalid event record')
        ids.add(event['id'])
    return state, events


def save(p, x):
    p.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=p.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            json.dump(x, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            os.replace(tmp, p)
        finally:
            tmp.unlink(missing_ok=True)


def pair_digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def current_digest(path):
    return pair_digest(json.loads(path.read_text(encoding='utf-8'))) if path.exists() else None


def recover_history():
    # The intent is local to this worktree, never staged with data/ or docs/.
    journal = ROOT / '.legacy71-history-intent.json'
    if not journal.exists():
        return
    intent = json.loads(journal.read_text(encoding='utf-8'))
    pair = intent['pair']
    if pair_digest(pair) != intent['digest']:
        raise ValueError('damaged history intent')
    validate_history(*pair)
    paths = (STATE, EVENTS)
    current = [current_digest(path) for path in paths]
    target = [pair_digest(value) for value in pair]
    if current not in (intent['before'], [target[0], intent['before'][1]], target):
        raise ValueError('history changed independently of pending save')
    for path, value, actual, wanted in zip(paths, pair, current, target):
        if actual != wanted:
            save(path, value)
    if [current_digest(path) for path in paths] != target:
        raise ValueError('history readback mismatch')
    journal.unlink()


def save_history(state, events, before):
    pair = [state, events]
    validate_history(*pair)
    journal = ROOT / '.legacy71-history-intent.json'
    if journal.exists() or [current_digest(path) for path in (STATE, EVENTS)] != before:
        raise ValueError('history changed during collection')
    save(journal, {'before':before, 'pair':pair, 'digest':pair_digest(pair)})
    recover_history()


def sarepta_path(url):
    return re.sub(r'^https://www\.sarepta\.com/index%2[eE]php/(?=newsroom/[^/?#])',
                  'https://www.sarepta.com/', url)


def identity(url, *, raw_path=False):
    # Only strip known campaign parameters. IDs and Kelun modal keys are significant.
    parts = urlsplit(url if raw_path else sarepta_path(url))
    query = '&'.join(q for q in parts.query.split('&') if q and not
                     re.fullmatch(r'utm_.*|gclid|fbclid', unquote_plus(q.split('=', 1)[0]).lower()))
    fragment = parts.fragment if parts.fragment.startswith('release-') else ''
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path.rstrip('/'), query, fragment))


def release_time(item):
    value = item.get('published_date')
    if value:
        try:
            return datetime.fromisoformat(value)
        except (TypeError, ValueError):
            try:
                return parsedate_to_datetime(value)
            except (TypeError, ValueError, OverflowError):
                return None
    return None


def release_day(item):
    stamp = release_time(item)
    if stamp:
        return stamp.date()
    lonza = re.fullmatch(r'https://www\.lonza\.com/news/(\d{4}-\d{2}-\d{2}-\d{2}-\d{2})/?', item['url'])
    if lonza:
        try:
            return datetime.strptime(lonza[1], '%Y-%m-%d-%H-%M').date()
        except ValueError:
            return None
    match = re.fullmatch(r'https://www\.kyowakirin\.com/media_center/news_releases/\d{4}/e(\d{8})_\d+\.html', item['url'])
    if match:
        return datetime.strptime(match[1], '%Y%m%d').date()
    return None


# A rolling budget survives retries, midnight and repeated schedule ticks.
DELAY_LIMIT = 5
DELAY_ISSUER_LIMIT = 2
JAPAN = timezone(timedelta(hours=9))


def delayed_slots(events, name, instant):
    recent = [e for e in events if e.get('delayed')
              and datetime.fromisoformat(e['detected_at']) > instant - timedelta(days=1)]
    return max(0, min(DELAY_LIMIT - len(recent),
                      DELAY_ISSUER_LIMIT - sum(e['company'] == name for e in recent)))


def classify(name, record, routes, final, current, events, checked, *, holds=()):
    previous = routes.get(final, [])
    observed = len(current) + (len(set(holds) - current.keys()) if name == "Fresenius" else 0)
    if len(previous) >= 8 and observed < max(2, int(len(previous)*0.25)):
        raise RuntimeError('candidate count collapsed; possible page/parser failure')
    known = {identity(u) for u in record.get('retired', [])}
    known.update(identity(u) for urls in routes.values() for u in urls)
    known.update(identity(e['key'] if 'key' in e else e['url'])
                 for e in events if e['company'] == name)
    pending = {identity(k):v for k,v in record.get('pending', {}).items()}
    instant = datetime.fromisoformat(checked)
    today = instant.astimezone(JAPAN).date()
    new, delayed = {}, {}
    reviewed = {article_key(x) for x in record.get('review_window', []) if x.get('kind') == 'review'}
    reported = {k for e in events if e['company'] == name for k in signatures(e)}
    reported.update(('link', identity(url)) for urls in record.get('alternate_links', {}).values() for url in urls)
    for key, item in current.items():
        if corrected(name, item):
            pending.pop(key, None)
            continue
        # Only reconsider an observed review lead when the official source
        # actually returns it again. Never promote failed-source previews.
        retry = article_key(item) in reviewed
        if article_key(item) in reported:
            pending.pop(key, None)
            continue
        if key in known and key not in pending and not retry:
            continue
        day = release_day(item)
        # Initial undated archive links are a baseline, never inferred releases.
        if not record and not day:
            continue
        stamp = release_time(item)
        # Retain a full day of overlap, and any longer outage. Pending
        # candidates keep the original cutoff even after the window moves.
        since = pending.get(key, {}).get('since', record.get('checked_at', checked))
        cutoff = datetime.fromisoformat(since) - timedelta(hours=24)
        precise = stamp is not None and stamp.tzinfo is not None
        # Allow for the issuer's local calendar when the archive supplies only a date.
        stale = stamp < cutoff if precise else day and day < (cutoff - timedelta(hours=12)).date()
        future = stamp > instant if precise else day and day > (instant + timedelta(hours=14)).date()
        calendar = stamp.astimezone(JAPAN).date() if precise else day
        if (stale or retry) and calendar and calendar < today - timedelta(days=13):
            pending.pop(key, None)
            continue
        # Preserve the ordinary last-success overlap even across outages.
        # Only older discoveries and previously reviewed leads spend the budget.
        if day and not future and calendar <= today and (stale or retry):
            pending.pop(key, None)
            delayed[key] = dict(item, delayed=True)
            continue
        if stale:
            pending.pop(key, None)
            continue
        if (future
                or (not day and (name == 'Lundbeck' or 'published_date' in item
                                 or final not in routes or key in pending))):
            pending.setdefault(key, {'since': since, 'url': item['url'],
                                     'title': item['title']})
            continue
        pending.pop(key, None)
        new[key] = item
    # Unselected rows remain in reconcile() / review_window for later cycles.
    ordered = sorted(delayed, key=lambda k: (release_day(delayed[k]), k), reverse=True)
    for key in ordered[:delayed_slots(events, name, instant)]:
        new[key] = delayed[key]
    return known, new, pending


def guard_publication():
    if os.getenv('GITHUB_ACTIONS') == 'true' and os.getenv('GITHUB_REF') != 'refs/heads/main':
        raise RuntimeError('legacy71 output generation requires main')


# Verified against page 1 of each official release. Preserve original IDs,
# URLs, titles and timestamps in data/events.json.
PDF_TITLES = {
    'https://www.fresenius.com/sites/default/files/2026-11/20261119_fse_pressrelease_moodys_rating.pdf':
        'Moody’s Ratings raises outlook for Fresenius to positive from stable',
    'https://www.fresenius.com/sites/default/files/2026-12/20261208_fse_pressrelease_sbi_0.pdf':
        'Fresenius protects brain health with novel anesthesia management',
}


def display_event(event):
    if (event.get('company') == 'Fresenius' and event.get('url') in PDF_TITLES
            and BUTTON.fullmatch(event.get('title', ''))):
        return dict(event, title=PDF_TITLES[event['url']])
    return event


# Source-verified omissions. Keep separate from the live event stream even
# when an archive eventually becomes reachable after a prolonged outage.


# These two pairs were individually reviewed. Detection day alone is not
# a substitute for publication date when comparing unknown releases.
ALIASES = {
    'dfaf42b0ae52c43b67f28d4d475cff3defc3bdd28e33947eebaa2a1ec25c1000':
    '2020705cd9d31188a538775cb38639c4fe2d1b504285d93741c973bf2fdf681a',
    '455555728bba2a6feeedd5340027dd98e7b609b2ff875335b4c007be2060ad53':
    '9635ce30288b6eabd1a20887277c8739575da3ca22252c098a20e69c5c9b5b8c',
}


def article_key(item):
    url = identity(item.get('key') or item['url'])
    if urlsplit(url).hostname == 'en.kelun-biotech.com' and not item.get('key'):
        return ('modal', item.get('id') or item['title'])
    wire = re.fullmatch(r'https://www\.globenewswire\.com/news-release/(\d{4}/\d{2}/\d{2}/\d+)/\d+/en/[^/]+\.html', url)
    return ('wire', wire[1]) if wire else ('link', url)


def load_corrections(path):
    with (ROOT/'companies.csv').open(encoding='utf-8-sig') as stream:
        names = {r['Company'] for r in csv.DictReader(stream)}
    rows = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(rows, list) or not rows:
        raise ValueError('missing correction records')
    grouped, seen = {}, set()
    required = {'company','published_date','title','url'}
    for row in rows:
        if (not isinstance(row, dict) or not required <= row.keys() <= required | {'hex_title'}
                or not all(isinstance(v,str) and v.strip() == v and v for v in row.values())
                or row['company'] not in names
                or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}', row['published_date'])
                or ('hex_title' in row and row['company'] != 'Novartis')):
            raise ValueError('invalid correction fields')
        datetime.strptime(row['published_date'], '%Y-%m-%d')
        parts = urlsplit(row['url'])
        if (parts.scheme != 'https' or not parts.hostname or parts.username is not None
                or not parts.path.strip('/') or any(c.isspace() for c in row['url'])):
            raise ValueError('invalid correction URL')
        name = row['company']
        key = (name, article_key(row))
        if key in seen:
            raise ValueError('duplicate correction')
        seen.add(key)
        grouped.setdefault(name, []).append(row)
    return grouped


CORRECTIONS = load_corrections(ROOT/'maintenance'/'legacy71_corrections.json')


def matches_correction(row, item):
    if article_key(item) == article_key(row):
        return True
    return ('hex_title' in row and HEXML_LINK.fullmatch(item['url']) is not None
            and item.get('published_date') == row['published_date']
            and headline_key(item['title']) == headline_key(row['hex_title']))


def corrected(name, item):
    return any(matches_correction(row, item) for row in CORRECTIONS.get(name, ()))


def headline(item):
    title = ' '.join(unicodedata.normalize('NFKC', item['title']).casefold().split())
    if len(title) >= 40 and len(title.split()) >= 6 and len(item['title']) < 500:
        return title


def signatures(item):
    yield article_key(item)
    for url in item.get('alternate_urls', []):
        yield article_key({'url':url})



def new_undated(record, current, known):
    # A baseline, previous reviews, failed-source samples and repeated pending
    # links do not represent new detections in this successful collection.
    if not record:
        return 0
    previous = set(known) | set(record.get('pending', {}))
    previous.update(identity(x.get('key') or x['url']) for x in record.get('review_window', []))
    return len({article_key(x) for k, x in current.items()
                if k not in previous and not release_day(x)})


def reconcile(name, observations, events, checked):
    instant = datetime.fromisoformat(checked)
    today = instant.astimezone(timezone(timedelta(hours=9))).date()
    seen = {key for e in events if e['company'] == name for key in signatures(e)}
    result = []
    for row in CORRECTIONS.get(name, ()):
        item = {field:row[field] for field in ('url','title','published_date')}
        if item['published_date'] <= today.isoformat() and not any(
                e['company'] == name and matches_correction(row, e) for e in events):
            result.append(dict(item, kind='verified'))
            seen.update(signatures(item))
    for item in observations:
        if not item.get('url','').startswith('https://') or not item.get('title') or corrected(name, item):
            continue
        day = release_day(item)
        stamp = release_time(item)
        if stamp and stamp.tzinfo:
            day = stamp.astimezone(timezone(timedelta(hours=9))).date()
        if (not day or not today - timedelta(days=13) <= day <= today
                or (stamp and stamp.tzinfo and stamp > instant)):
            continue
        keys = set(signatures(item))
        if keys.isdisjoint(seen) and not any(
                headline(item) and headline(item) == headline(x)
                and release_day(x) == release_day(item) and is_pdf(x['url']) != is_pdf(item['url'])
                for x in result):
            result.append(dict(item, kind='review', published_date=day.isoformat()))
            seen.update(keys)
    return result


def is_pdf(url):
    return bool(re.search(r'(?:/|\.)pdf/?$', urlsplit(url).path, re.I))


def public_events(events, *, before_aliases=False):
    visible, index, simultaneous = [], {}, {}
    for raw in events:
        if raw['id'] == 'df632581cf8bf3d01f9be15e5ce13ed789c5cf70b7c2deecfcf3f5fedcc9d5ba':
            continue
        e = dict(display_event(raw))
        if not e.get('url'):
            visible.append(e)
            continue
        keys = [(e['company'], k) for k in signatures(e)]
        if before_aliases and sarepta_path(e['url']) != e['url']:
            keys = [(e['company'], ('link',identity(e['url'],raw_path=True)))]
        keys.append((e['company'], ALIASES.get(e['id'], e['id'])))
        match = next((index[k] for k in keys if k in index), None)
        # Never merge two HTML articles on headline alone. A PDF sibling
        # needs a matching release day or a simultaneous undated capture.
        stamp = release_day(e) or e.get('detected_at')
        if stamp and headline(e):
            batch = (e['company'], stamp, headline(e))
            pdf = is_pdf(e['url'])
            if match is None:
                match = simultaneous.get((batch, not pdf))
            simultaneous.setdefault((batch, pdf), match if match is not None else e)
        if match is None:
            match = e
            visible.append(match)
        else:
            links = list(dict.fromkeys([match['url'], *match.get('alternate_urls', []), e['url']]))
            links.sort(key=lambda url:(is_pdf(url), sarepta_path(url)!=url))
            match['url'] = links[0]
            match['alternate_urls'] = links[1:]
            match['merge_reason'] = ('reviewed' if e['id'] in ALIASES or match['id'] in ALIASES
                                     else 'format' if any(is_pdf(u) for u in links) else 'article-id')
        for key in keys:
            index.setdefault(key, match)
    return visible


def review_html(status):
    missing = sum(row.get('undated_count', 0) for row in status.values())
    failures = sum(row.get('status') == 'FAIL' for row in status.values())
    parts = [f'<p id="review">照合範囲は本日を含む直近14日間 (日本時間)。今回初検出で発表日不明の候補 {missing}件。'
             f'取得失敗 {failures}社。未取得記事、長期停止中の期間は網羅未確認です。</p>']
    for kind, title in [('verified', '過去の取得漏れ (確認済み・新着対象外)'),
                        ('review', '直近14日間の未登録候補 (要確認・新着対象外)')]:
        rows = [f"<li>{html.escape(x['published_date'])} {html.escape(name)} "
                f"<a href='{html.escape(x['url'])}'>{html.escape(x['title'])}</a></li>"
                for name, record in status.items() for x in record.get('reconciliation', [])
                if x['kind'] == kind]
        if rows:
            parts.append(f'<h2>{title} {len(rows)}件</h2><ul>{"".join(rows)}</ul>')
    return ''.join(parts)


def alternate_html(event):
    return ''.join(f" · <a href='{html.escape(u)}'>{'PDF' if is_pdf(u) else '別掲載'}</a>"
                   for u in event.get('alternate_urls', []))


def make_feeds(events,companies,previous_view=None):
    DOCS.mkdir(exist_ok=True); base=os.getenv('PAGES_URL','').rstrip('/')
    def build(path,title,evs,issuer=None):
        # Shrink the feed rather than reintroducing older GUIDs when merging.
        if previous_view is not None:
            prior = [e for e in previous_view if issuer is None or e['company']==issuer]
            eligible = {e['id'] for e in prior[-300:]}
            evs = [e for e in evs if e['id'] in eligible]
        fg=FeedGenerator(); fg.id(base or 'urn:pharma-press-monitor'); fg.title(title); fg.description('New releases detected directly from official company newsroom/press-release pages.' + (' Historical corrections: ' + base + '/#review' if base else '')); fg.link(href=(base+'/' if base else 'https://github.com/'),rel='alternate'); fg.language('en')
        for e in reversed(evs[-300:]):
            fe=fg.add_entry(order='append'); fe.id(e['id']); fe.title(('【遅延検知】' if e.get('delayed') else '') + f"{e['company']}: {e['title']}"); fe.link(href=e['url']); fe.description("Official company source.")
            extra = ''.join(' | Alternate: ' + u for u in e.get('alternate_urls', []))
            if e.get('published_date'):
                fe.description(f"Published {e['published_date']}. Detected {e['detected_at']}{extra}")
            else:
                fe.description(f"Publication date unverified. Detected {e['detected_at']}{extra}")
            # The detection clock is not the publication time.
            if e.get('published_at'):
                fe.pubDate(datetime.fromisoformat(e['published_at']))
        fg.rss_file(str(path),pretty=True)
    build(DOCS/'feed.xml','Pharma Official Press Releases',events)
    d=DOCS/'feeds'; d.mkdir(exist_ok=True)
    for c in companies:
        slug=re.sub(r'[^a-z0-9]+','-',c['Company'].lower()).strip('-')
        build(d/f'{slug}.xml',f"{c['Company']} Official Press Releases",[e for e in events if e['company']==c['Company']],c['Company'])

def audit_pointer(status):
    run = os.getenv('GITHUB_RUN_ID', '')
    attempt = os.getenv('GITHUB_RUN_ATTEMPT', '')
    revision = os.getenv('GITHUB_SHA', '')
    if (len(status) != 71 or os.getenv('GITHUB_ACTIONS') != 'true'
            or os.getenv('GITHUB_REF') != 'refs/heads/main'
            or not re.fullmatch('[1-9][0-9]*', run)
            or not re.fullmatch('[1-9][0-9]*', attempt)
            or not re.fullmatch('[0-9a-f]{40}', revision)):
        return ''
    raw = (DOCS/'status.json').read_bytes()
    if json.loads(raw) != status:
        raise ValueError('audit status readback mismatch')
    data = dict(run_id=run, attempt=attempt, revision=revision,
                status_sha256=hashlib.sha256(raw).hexdigest(), counts=audit_counts(status))
    return '<script id="legacy71-audit" type="application/json">' + json.dumps(data, sort_keys=True) + '</script>'


def make_site(events,status,companies):
    failures=[s for s in status.values() if s.get('status')!='OK']
    rows=''.join(f"<tr><td>{html.escape(e['detected_at'][:16].replace('T',' '))} UTC</td><td>{html.escape(e['company'])}</td><td><a target='_blank' href='{html.escape(e['url'])}'>{'【遅延検知】' if e.get('delayed') else ''}{html.escape(e['title'])}</a>{alternate_html(e)}</td></tr>" for e in reversed(events[-500:])) or '<tr><td colspan=3>基準値の保存後、新着記事はまだ検出されていません。</td></tr>'
    cards=''
    for c in companies:
        record=status.get(c['Company'],{})
        label={'OK':'取得できています','RSS_ONLY':'公式RSSで補完中','FAIL':'取得できません'}.get(record.get('status'),'未実行')
        if record.get('pending_samples'):
            label = '発表日未確認・判定保留'
        if record.get('review_count'):
            label += f" (過去の判定保留 {record['review_count']}件)"
        if record.get('ir_preview'):
            label = '一覧未確認・公式IRの一部記事のみ (新着判定なし)'
        source=html.escape(record.get('source_url') or c['Official/Source page'],quote=True)
        samples=''.join(f"<li><a href='{html.escape(x['url'],quote=True)}' target='_blank' rel='noopener'>{html.escape(x['title'])}</a></li>" for x in record.get('ir_preview') or record.get('samples',[]))
        if record.get('headline_hold_urls'):
            label = ('一部取得' if record.get('samples') else '取得未完了')
            label += f"・見出し保留 {record['headline_hold_count']}件"
            if record.get('pending_samples'):
                label += '・発表日判定保留あり'
            samples += ''.join(f"<li>見出し保留 <a href='{html.escape(u, quote=True)}'>{html.escape(u)}</a></li>"
                               for u in record['headline_hold_urls'])
        if record.get('publisher_preview'):
            label += ' (配信元の参考記事あり・網羅未確認)'
            samples += ''.join(
                f"<li>配信元 {item['published_date']} <a href='{html.escape(item['url'], quote=True)}' target='_blank' rel='noopener'>{html.escape(item['title'])}</a></li>"
                for item in record['publisher_preview'])
        slug=re.sub(r'[^a-z0-9]+','-',c['Company'].lower()).strip('-')
        cards+=f"<div class='card {'bad' if record.get('status')!='OK' else ''}'><b>{html.escape(c['Company'])}</b><br><span>{label}</span><br><small>{html.escape(record.get('checked_at',''))}</small><p><a href='{source}' target='_blank' rel='noopener'>公式の取得先</a> · <a href='feeds/{slug}.xml'>この会社のRSS</a></p><details><summary>取得した記事と確認情報</summary><ul>{samples}</ul><small>{html.escape(record.get('detail',''))}</small></details></div>"
    page=f'''<!doctype html><html><head><meta charset="utf-8">{audit_pointer(status)}<meta name="viewport" content="width=device-width"><title>製薬会社 公式ニュース監視</title><style>body{{font:14px system-ui;margin:24px;max-width:1400px}}h1{{margin-bottom:4px}}.summary{{padding:12px;background:#f3f3f3;border-radius:8px}}.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:8px;margin:16px 0}}.card{{border:1px solid #ddd;padding:9px;border-radius:7px}}.bad{{border:2px solid #b00020;background:#fff1f2}}table{{border-collapse:collapse;width:100%}}td,th{{padding:8px;border-bottom:1px solid #ddd;text-align:left}}a{{color:inherit}}</style></head><body><h1>製薬会社 公式ニュース監視</h1><div class="summary"><b>登録:</b> {len(companies)}社 &nbsp; <b>公式ページ取得:</b> {sum(v.get("status")=="OK" for v in status.values())}社 &nbsp; <b>公式RSSのみ:</b> {sum(v.get("status")=="RSS_ONLY" for v in status.values())}社 &nbsp; <b>取得失敗:</b> {sum(v.get("status")=="FAIL" for v in status.values())}社 &nbsp; <a href="feed.xml">全社統合RSS</a></div><p>20分ごとの起動を設定していますが、GitHub側の混雑等で実行が遅れることがあります。実際の最終確認時刻を確認してください。初回は直近24時間の発表を日付の精度に応じて確認し、日付不明の既存記事は基準値として保存します。「取得できています」は公式サイトの記事候補を取得できた状態です。全記事の網羅は未検証です。公式RSSによる補完と取得失敗は区別して表示します。Kelunは記事の固定URLがないため、見出しと日付で新着を判定し、ニュース一覧にリンクします。</p><p id="freshness" data-checked="{html.escape(max((v.get('checked_at','') for v in status.values()),default=''))}">最終確認: {html.escape(max((v.get('checked_at','') for v in status.values()),default='未実行'))}（UTC）</p><script>const el=document.getElementById('freshness');const stamp=new Date(el.dataset.checked);function showAge(){{const age=Math.floor((Date.now()-stamp.getTime())/60000);if(!Number.isFinite(age))return;el.textContent='最終確認: '+stamp.toLocaleString('ja-JP',{{timeZone:'Asia/Tokyo'}})+'（日本時間） / '+Math.max(0,age)+'分前';if(age>90){{el.textContent+=' — 更新が遅れています。新着なしを意味しません。';el.style.color='#b00020';el.style.fontWeight='bold';}}}}showAge();setInterval(showAge,60000);</script>{review_html(status)}<h2>会社別の取得状況</h2><div class="grid">{cards}</div><h2>検出記事 (検出時刻は発表時刻とは異なります)</h2><table><tr><th>Detected</th><th>Company</th><th>Official release</th></tr>{rows}</table></body></html>'''
    (DOCS/'index.html').write_text(page,encoding='utf-8')


# These observed official archives expose a date, headline and article link
# in the same card. Never fall back to unrelated generic links on these pages.
PRIMARY_RELEASE_INDEXES = {
    'Eli Lilly': (
        'https://www.lilly.com/news/press-releases',
        'li.press-release-item.press-release-feed-item',
        '.press-release-feed-title', '.press-release-feed-date',
        'a.press-release-feed-readmore[href]', '%m/%d/%Y',
        r'https://investor\.lilly\.com/news-releases/news-release-details/[a-zA-Z0-9-]+'),
    'Zealand Pharma': (
        'https://www.zealandpharma.com/news-media/',
        '.card-list.card-article', '.card-list__main h2', '.card__meta time',
        '.card-list__cta a[href]', '%d %b %Y',
        r'https://www\.globenewswire\.com/news-release/(\d{4}/\d{2}/\d{2})/\d+/0/en/[a-zA-Z0-9-]+\.html'),
    'Oruka Therapeutics': (
        'https://ir.orukatx.com/news-events/press-releases',
        'article.nir-widget-article', '.nir-widget--news--headline',
        '.nir-widget--news--date-time', '.nir-widget--news--headline a[href]',
        '%B %d, %Y',
        r'https://ir\.orukatx\.com/news-releases/news-release-details/[a-zA-Z0-9-]+'),
}
ORUKA_HOME = 'https://orukatx.com/'


def primary_release_cards(name, final, raw, *, preview=False):
    listing, selector, title_sel, date_sel, link_sel, fmt, pattern = PRIMARY_RELEASE_INDEXES[name]
    if preview:
        if name != 'Oruka Therapeutics':
            raise ValueError('unsupported preview')
        listing, selector, title_sel, date_sel, link_sel, fmt = (
            ORUKA_HOME, '#news-and-media article.article-card',
            '.article-card__title', '.article-card__date', '.btn-wrap a[href]', '%m.%d.%Y')
    if norm(final) != norm(listing):
        raise ValueError('unexpected primary archive redirect')
    items = {}
    for row in BeautifulSoup(raw, 'html.parser').select(selector):
        headings, dates, anchors = row.select(title_sel), row.select(date_sel), row.select(link_sel)
        if len(headings) != 1 or len(dates) != 1 or len(anchors) != 1:
            raise ValueError('ambiguous release card fields')
        title = ' '.join(headings[0].get_text(' ', strip=True).split())
        value = ' '.join(dates[0].get_text(' ', strip=True).split())
        try:
            published = datetime.strptime(value, fmt).date()
        except ValueError:
            raise ValueError('invalid release card date') from None
        link = norm(urljoin(final, anchors[0]['href'].strip()))
        match = re.fullmatch(pattern, link)
        if not match or len(title) < 16:
            raise ValueError('unvalidated release card target or title')
        if name == 'Zealand Pharma':
            slug = urlparse(link).path.rsplit('/', 1)[-1].lower().removesuffix('.html')
            if not (re.search(r'\bzealand pharma\b', title, re.I)
                    and re.search(r'(?:^|-)zealand-pharma(?:-|$)', slug)
                    and match[1] == published.strftime('%Y/%m/%d')):
                raise ValueError('Zealand wire date or issuer mismatch')
        if link in items:
            raise ValueError('duplicate release card target')
        items[link] = {'url': link, 'title': title[:500], 'score': 5,
                       'published_date': published.isoformat()}
    return list(items.values())


def collect_primary_release_index(name, url):
    if norm(url) != norm(PRIMARY_RELEASE_INDEXES[name][0]):
        raise ValueError('unexpected configured primary archive')
    raw, final, method = fetch(url)
    try:
        items = primary_release_cards(name, final, raw)
    except ValueError:
        if method == 'playwright':
            raise
        items = []
    if not items and method != 'playwright':
        raw, final, method = fetch_browser(url)
        items = primary_release_cards(name, final, raw)
    if not items:
        raise ValueError('no validated dated primary release cards')
    return final, method + ' (dated official primary archive)', items


def collect_page(url):
    raw,final,method=fetch(url)
    if norm(url) == GRIFOLS and norm(final) != GRIFOLS:
        raise ValueError('unexpected Grifols listing redirect')
    cand=candidates(final,raw)
    if getattr(cand, 'holds', None):
        return final, method, cand
    if not cand and method != 'playwright':
        raw,final,method=fetch_browser(url); cand=candidates(final,raw)
    if not cand: raise RuntimeError('No release links found; source/parser needs review')
    return final,method,cand

def collect_official_data(company):
    """Read public data endpoints used by the official newsroom itself."""
    name=company['Company']; page=company['Official/Source page'].strip()
    if name in ('Hims & Hers Health','Summit Therapeutics','Teva'):
        # Public feed used by the company's own Q4 newsroom widget.
        origin={'Hims & Hers Health':'https://investors.hims.com',
                'Summit Therapeutics':'https://smmttx.com',
                'Teva':'https://ir.tevapharm.com'}[name]
        response=observed_get(origin+'/feed/PressRelease.svc/GetPressReleaseList',params={
            'LanguageId':1,'bodyType':0,'pressReleaseDateFilter':3,'categoryId':'',
            'pageSize':50,'pageNumber':0,'tagList':'','includeTags':'true','year':-1
        },headers={'User-Agent':UA},timeout=40)
        response.raise_for_status()
        items=[{'url':norm(urljoin(origin,x['LinkToDetailPage'])),'title':html.unescape(x['Headline']),'score':5}
            for x in response.json()['GetPressReleaseListResult']
            if x.get('Headline') and x.get('LinkToDetailPage')]
    elif name == 'Lundbeck':
        raw,_,_=fetch_requests(page)
        listing=BeautifulSoup(raw,'html.parser').select_one('[data-template="newsarchive"][data-url]')
        if not listing: raise RuntimeError('Lundbeck official news index configuration missing')
        data,_,_=fetch_requests(urljoin(page,listing['data-url']))
        records=sorted(json.loads(data)['items'],key=lambda x:x.get('publishDate',''),reverse=True)
        # Links are published by Lundbeck itself and may point to its Cision newsroom.
        items=[{'url':x['url'],'title':html.unescape(x['title']),'score':5,'published_date':x.get('publishDate')}
            for x in records if x.get('language')=='en' and x.get('url','').startswith('https://')][:50]
    elif name == 'Amgen':
        raw,_,_=fetch_requests(page)
        node=BeautifulSoup(raw,'html.parser').select_one('#rootId')
        if not node: raise RuntimeError('Amgen official news configuration missing')
        response=observed_get('https://www.amgen.com/MyApi/Custom/NewsListing/GetRecentNewsReleasesV2',
            params={'count':30,'isNasdaq':'false','rootId':node['value']},headers={'User-Agent':UA},timeout=40)
        response.raise_for_status()
        items=[{'url':urljoin(page,x['Url']),'title':x['Title'],'score':5}
            for month in response.json() for x in month['NewsReleases']]
        # The newsroom endpoint sometimes serves only its five-item preview.
        if len(items) < 8:
            raise RuntimeError('Amgen newsroom returned a short preview')
    elif name == 'BioMarin':
        response=observed_post('https://www.biomarin.com/wp-admin/admin-ajax.php',
            data={'press-release-year':'','search':'','paged':1,'action':'filter_press_releases'},
            headers={'User-Agent':UA},timeout=40)
        response.raise_for_status(); response.encoding='utf-8'; items=candidates(page,response.text)
    elif name == 'Neurocrine Biosciences':
        raw,_,_=fetch_requests('https://www.neurocrine.com/api/gcs/news')
        items=[{'url':x['url'],'title':x['title'],'score':5} for x in json.loads(raw)
            if x.get('type')=='news' and x.get('url','').startswith('https://neurocrine.gcs-web.com/news-releases/')]
    elif name == 'Novo Nordisk':
        today=datetime.now(timezone.utc).date()
        response=observed_get('https://www.novonordisk.com/bin/nncorp/news-search',params={
            'searchtext':'null','start':str(today-timedelta(days=366)),'end':str(today),
            'newspath':'/content/dam/nncorp/global/en/investors/content-fragments/ir-materials',
            'limit':50,'currentresults':0,'function':'search','language':'all','type':'all','disablesearchfromdb':'false'
        },headers={'User-Agent':UA},timeout=40)
        response.raise_for_status(); data=response.json()
        if data.get('status')!=200: raise RuntimeError('Official news index returned an error')
        items=[]
        for x in data['data']['resultBeanList']:
            if x.get('language') not in ('en','English'): continue
            if x.get('fromIntegration') and x.get('id'):
                link='https://www.novonordisk.com/news-and-media/news-and-ir-materials/news-details.html?id='+str(x['id'])
            else: link=x.get('newsArticleLink') or x.get('pdfLink')
            if link and link.startswith('https://'): items.append({'url':link,'title':x['title'],'score':5})
    elif name == 'Samsung Biologics':
        response=observed_post('https://samsungbiologics.com/front/en/mediaCenter/listDataAjax.do',data={
            'boardTyp':'PRESS','ccdGrp':'BOARD_CTGRY_CCD_PRESS','lang':'en','schBoardCtgryCcd':'1',
            'schBoardYear':'','schString':'','maxnum':30,'page':1,'pagination':'pagination'
        },headers={'User-Agent':UA},timeout=40)
        response.raise_for_status(); items=[]
        for x in response.json()['dataMainList']:
            slug=x.get('engSortcutLink')
            link='https://samsungbiologics.com/media/company-news/'+slug if slug else 'https://samsungbiologics.com/media/company-news-view?boardseq='+str(x['boardseq'])
            items.append({'url':link,'title':x['engSbjt'],'score':5})
    else: return None
    if not items: raise RuntimeError('Official newsroom data contains no releases')
    return page,'official-newsroom-data',items

SUCCESSORS={
    'Avidity Biosciences':('Novartis',r'avidity|del[- ]?desiran|del[- ]?brax|del[- ]?pacibart|aoc.?1001|aoc.?1020|aoc.?1044'),
    'Reata Pharmaceuticals':('Biogen',r'reata|skyclarys|omaveloxolone'),
}
ALTERNATE_OFFICIAL_PAGES={
    'Denali Therapeutics':'https://investors.denalitherapeutics.com/investors',
    'Regeneron':'https://investor.regeneron.com/news/press-releases',
    'Scholar Rock':'https://scholarrock.com/investors-media/press-releases/',
    'Amgen':'https://investors.amgen.com/news-and-events/press-releases',
    'Biogen':'https://www.biogen.com/home.html',
    'Reata Pharmaceuticals':'https://www.biogen.com/home.html',
    'Harmony Biosciences':'https://www.harmonybiosciences.com/newsroom/',
}

# Constrain secondary indexes by both listing origin and article route.
# The Zealand IR page itself links to the distributor, not to local articles.
ISSUER_INDEXES = {
    'Novartis': ('https://www.novartis.com/news/newsroom?type=media_release',
                 r'https://www\.novartis\.com/news/media-releases/[\w-]+'),
    'Bayer': ('https://www.bayer.com/media/en-us/',
              r'https://www\.bayer\.com/media/en-us/[\w-]{24,}'),
    'Ultragenyx': ('https://ir.ultragenyx.com/press-releases',
                   r'https://ir\.ultragenyx\.com/news-releases/news-release-details/[\w-]+'),
    'Zealand Pharma': ('https://www.zealandpharma.com/Investors/',
                       r'https://www\.globenewswire\.com/news-release/\d{4}/\d{2}/\d{2}/\d+/\d+/en/[\w-]+\.html'),
    'Lonza': ('https://www.lonza.com/news-and-media',
              r'https://www\.lonza\.com/news/\d{4}-\d{2}-\d{2}-\d{2}-\d{2}'),
}


def issuer_cards(name, final, raw):
    listing, pattern = ISSUER_INDEXES[name]
    if norm(final) != norm(listing):
        raise ValueError('unexpected official index redirect')
    soup = BeautifulSoup(raw, 'html.parser')
    found = {}
    excluded = 0
    for a in soup.find_all('a', href=True):
        link = norm(urljoin(final, a['href'].strip()))
        if not re.fullmatch(pattern, link) or a.find_parent(['nav', 'footer', 'header']):
            continue
        title = ' '.join(a.get_text(' ', strip=True).split())
        # A Read more control needs the one heading in its own card.
        if len(title) < 16 or re.fullmatch(r'read more\W*', title, re.I):
            title = ''
            for parent in a.parents:
                if parent.name in ('body', 'html', 'main', '[document]'):
                    break
                headings = parent.find_all(['h2', 'h3', 'h4'])
                if headings:
                    targets = {norm(urljoin(final, node['href'].strip())) for node in
                               parent.find_all('a', href=True)}
                    if len(headings) == 1 and sum(bool(re.fullmatch(pattern, t)) for t in targets) == 1:
                        title = headings[0].get_text(' ', strip=True)
                    break
        if name == 'Zealand Pharma' and (len(title) < 16 or not (
                re.search(r'\bzealand pharma\b', title, re.I)
                and re.search(r'(?:^|-)zealand-pharma(?:-|\.html$)', link.rsplit('/', 1)[-1], re.I))):
            excluded += 1
            continue
        if len(title) < 16:
            continue
        if name == 'Bayer' and not bayer_release(link, title):
            continue
        found[link] = {'url': link, 'title': title[:500], 'score': 5}
        if name == 'Lonza':
            found[link]['published_date'] = datetime.strptime(link.rsplit('/',1)[1], '%Y-%m-%d-%H-%M').date().isoformat()
        if name == 'Zealand Pharma':
            found[link]['published_date'] = datetime.strptime(link.split('/news-release/')[1][:10], '%Y/%m/%d').date().isoformat()
    if excluded and found:
        raise ValueError(f'partial Zealand index: {excluded} unverified wire links')
    return list(found.values())


def issuer_fallback(name):
    listing = ISSUER_INDEXES[name][0]
    raw, final, method = fetch(listing)
    items = issuer_cards(name, final, raw)
    if not items and method != 'playwright':
        raw, final, method = fetch_browser(listing)
        items = issuer_cards(name, final, raw)
    if not items:
        raise ValueError('no validated release cards on official index')
    return final, method + ' (official secondary index)', items


def route_history(record):
    # Keep a separate baseline per index when primary and fallback alternate.
    if record.get('parser_version') != 3:
        return {}
    routes = dict(record.get('routes', {}))
    if record.get('final_url'):
        routes[record['final_url']] = record.get('urls', [])
    return routes


# Corporate News link published on https://www.bayer.com/en/rss.
BAYER_FEED = 'https://www.bayer.com/node/2126'


def collect(company):
    url=company['Official/Source page'].strip()
    index_result = None
    try:
        name = company['Company']
        if name in PRIMARY_RELEASE_INDEXES:
            result = collect_primary_release_index(name, url)
        else:
            result=collect_official_data(company) or collect_page(url)
            if name == 'Lonza':
                final, method, items = result
                if norm(final) != norm(url) or not items:
                    raise ValueError('unexpected Lonza archive')
                for item in items:
                    if not re.fullmatch(ISSUER_INDEXES[name][1], norm(item['url'])):
                        raise ValueError('non-article on Lonza archive')
                    item['published_date'] = datetime.strptime(
                        norm(item['url']).rsplit('/',1)[1], '%Y-%m-%d-%H-%M').date().isoformat()
        if company['Company'] == BMS:
            final, method, items = result
            items = [item for item in items if bms_release(item['url'])]
            if not items:
                raise ValueError('BMS archive has no verified detail links')
            result = final, method, items
    except Exception as source_error:
        result=None
        issuer = SUCCESSORS.get(company['Company'], (company['Company'],))[0]
        if issuer in ISSUER_INDEXES:
            try:
                result = issuer_fallback(issuer)
                if issuer == 'Bayer':
                    # Supplement the short secondary index with the strict feed.
                    index_result = result
                    result = None
            except Exception as secondary:
                source_error = RuntimeError(f'{source_error}; official index: {secondary}')
        alternate=ALTERNATE_OFFICIAL_PAGES.get(company['Company'])
        if result is None and alternate:
            try:
                final,method,items=collect_page(alternate)
                result=final,method+' (official corporate latest-news index)',items
            except Exception as extra:
                source_error = RuntimeError(f'{source_error}; alternate: {extra}')
        if result is None:
            feed=company.get('Feed URL','').strip()
            if name == 'Bayer':
                feed = BAYER_FEED
            if not feed and issuer != 'Novartis':
                raise source_error
            try:
                if not feed:
                    raise ValueError('no primary feed')
                import xml.etree.ElementTree as ET
                raw,final,_=fetch_requests(feed)
                if name == 'Bayer' and norm(final) != BAYER_FEED:
                    raise ValueError('unexpected Bayer feed redirect')
                root=ET.fromstring(raw)
                items=[]
                for item in root.findall('.//item'):
                    title=(item.findtext('title') or '').strip()
                    link=(item.findtext('link') or '').strip()
                    if name == 'Bayer':
                        if (len(title) < 16 or not re.fullmatch(ISSUER_INDEXES[name][1], norm(link))
                                or not bayer_release(link, title)
                                or not release_day({'url':link, 'published_date':item.findtext('pubDate')})):
                            raise ValueError('unverified Bayer feed item')
                    if company['Company'] == BMS and not bms_release(link):
                        continue
                    if title and link.startswith('https://'):
                        entry = {'url':norm(link),'title':title[:500],'score':3}
                        if item.findtext('pubDate'):
                            entry['published_date'] = item.findtext('pubDate').strip()
                        items.append(entry)
                if not items: raise RuntimeError('Official RSS contains no items')
                if index_result:
                    listing, method, cards = index_result
                    merged = {identity(x['url']): x for x in cards + items}
                    result = listing, method + ' + official RSS', list(merged.values())
                else:
                    result=final,'official-rss-fallback (newsroom unavailable)',items
            except Exception as feed_error:
                if index_result:
                    listing, method, cards = index_result
                    return listing, method + ' (supplemental RSS unavailable)', cards
                if issuer != 'Novartis':
                    raise RuntimeError(str(source_error)+'; official RSS also unavailable: '+str(feed_error)[:100])
                try:
                    result = global_media_feed()
                except Exception as global_error:
                    raise RuntimeError(f'{source_error}; RSS and global feed unavailable ({type(global_error).__name__})')
    successor=SUCCESSORS.get(company['Company'])
    if successor:
        final,method,items=result
        parent,pattern=successor
        matches=[x for x in items if re.search(pattern,x['title'],re.I)]
        return final,method+f'; successor {parent}: {len(items)} parent releases checked, keyword matches only',matches
    return result

def audit_counts(status):
    # One primary category per failure. Never interpolate free text into this record.
    counts = dict.fromkeys(('OK','RSS_ONLY','FAIL','403','TIMEOUT','PENDING','OTHER'), 0)
    for row in status.values():
        label = row['status']
        if label not in ('OK','RSS_ONLY','FAIL'):
            raise ValueError('invalid health status')
        counts[label] += 1
        if label != 'FAIL':
            continue
        outcomes = [str(t['outcome']).lower() for t in row.get('transport', [])]
        if row.get('pending_samples'):
            kind = 'PENDING'
        elif '403' in outcomes:
            kind = '403'
        elif any('timeout' in v for v in outcomes) or 'timeout' in row.get('detail','').lower():
            kind = 'TIMEOUT'
        else:
            kind = 'OTHER'
        counts[kind] += 1
    return counts


def main():
    companies=list(csv.DictReader(open(ROOT/'companies.csv',encoding='utf-8-sig')))
    state, events = read_history()
    before = [pair_digest(state) if STATE.exists() else None,
              pair_digest(events) if EVENTS.exists() else None]
    observations = {n: list(rec.get('samples', [])) for n, rec in state.items()}
    for n, rec in state.items():
        observations[n].extend(rec.get('review_window', []))
    status = {}
    pool=ThreadPoolExecutor(max_workers=6)
    futures={c['Company']:pool.submit(observed_collection,c) for c in companies}
    for i,c in enumerate(companies):
        name=c['Company']; url=c['Official/Source page'].strip(); t=now()
        transport = []
        holds = []
        try:
            result, failure, transport = futures[name].result()
            if failure is not None:
                failure["transport"] = transport
                status[name] = failure
                print(f'{i+1}/71 {name}: {failure}', flush=True)
                continue
            final,method,cand=result
            if name == "Fresenius":
                holds = getattr(cand, "holds", [])
            if not cand and name not in SUCCESSORS:
                raise ValueError('no release candidates')
            current={identity(x.get('key',x['url'])):x for x in cand}
            observations.setdefault(name, []).extend(cand)
            routes = route_history(state.get(name, {}))
            if name == BMS:
                # A subscription-only snapshot is not a valid comparison set.
                routes = {k: [u for u in links if bms_release(u)] for k, links in routes.items()}
                routes = {k: links for k, links in routes.items() if links}
            record = state.get(name, {})
            known, new, pending = classify(name, record, routes, final, current, events, t, holds=holds)
            undated = new_undated(record, current, known)
            additions = []
            alternate = dict(record.get('alternate_links', {}))
            for key, candidate in current.items():
                if candidate.get('alternate_urls'):
                    article_id = hashlib.sha256((name+'|'+key).encode()).hexdigest()
                    if key in new or any(e['id'] == article_id for e in events):
                        alternate[article_id] = sorted(set(alternate.get(article_id, [])) | set(candidate['alternate_urls']))
            repeats = 0
            for u, item in sorted(new.items()):
                eid = hashlib.sha256((name+'|'+u).encode()).hexdigest()
                if any(e['id'] == eid for e in events):
                    continue
                original = cross_host_repeat(name, item, events + additions, t)
                if original:
                    links = alternate.setdefault(original['id'], [])
                    for link in [item['url'], *item.get('alternate_urls', [])]:
                        if link not in links:
                            links.append(link)
                    alternate.pop(eid, None)
                    repeats += 1
                    continue
                event = {'id':eid,'company':name,'ticker':c['Ticker'],'title':item['title'],
                         'url':item['url'],'key':u,'detected_at':t,'source_page':final}
                if item.get('delayed'):
                    event['delayed'] = True
                day = release_day(item)
                if day:
                    event['published_date'] = day.isoformat()
                    stamp = release_time(item)
                    if stamp and stamp.tzinfo is not None:
                        event['published_at'] = stamp.isoformat()
                else:
                    event['publication_unknown'] = True
                additions.append(event)
            routes.pop(final, None)
            routes = dict(list(routes.items())[-3:])
            active = set(current) | {identity(v) for links in routes.values() for v in links}
            retired = sorted(known - active)
            state[name] = {'parser_version':3, 'routes':routes, 'urls':sorted(current),
                           'checked_at':t, 'final_url':final, 'method':method, 'count':len(current),
                           'samples':list(current.values())[:5], 'retired':retired, 'pending':pending}
            if alternate:
                state[name]['alternate_links'] = alternate
            events.extend(additions)
            label = 'RSS_ONLY' if method.startswith('official-rss') else 'OK'
            new_count = 0
            if additions:
                own = [e for e in events if e['company'] == name]
                new_count = len(public_events(own)) - len(public_events(own[:-len(additions)]))
            detail = f'{method}; {len(current)} release/article links; {new_count} new'
            late = sum(bool(e.get('delayed')) for e in additions)
            if late:
                detail += f'; 遅延検知 {late}件'
            if repeats:
                detail += f'; {repeats} already reported under another official URL'
            if not record:
                detail += '; initial baseline'
            active_pending = sorted(pending.keys() & current.keys())
            missing = sorted(pending.keys() - current.keys())
            if active_pending:
                label = 'FAIL'
                detail += f'; {len(active_pending)} pending publication checks'
            if missing:
                detail += f'; {len(missing)} unresolved prior candidates not on current list'
            status[name] = {'undated_count':undated, 'transport':transport, 'status':label,'checked_at':now(),'detail':detail,'source_url':final,
                            'samples':list(current.values())[:3]}
            if active_pending:
                status[name]['pending_samples'] = [pending[k] for k in active_pending[:3]]
            if missing:
                status[name]['review_count'] = len(missing)
                status[name]['review_samples'] = [pending[k] for k in missing[:3]]
        except Exception as e:
            status[name]={'transport':transport,'status':'FAIL','checked_at':t,'detail':str(e)[:300],'source_url':url}
        if holds:
            status[name].update(status='FAIL', headline_hold_count=len(holds),
                                headline_hold_urls=holds)
            status[name]['detail'] += f'; unresolved headlines: {len(holds)}'
        print(f'{i+1}/71 {name}: {status[name]}', flush=True)
    pool.shutdown()
    for name, rec in status.items():
        items = observations.get(name, []) + rec.get('ir_preview', []) + rec.get('publisher_preview', [])
        linked = state.get(name, {}).get('alternate_links', {})
        aliases = {u for urls in linked.values() for u in urls}
        items = [x for x in items if x['url'] not in aliases]
        rec.setdefault('undated_count', 0)
        rec['reconciliation'] = reconcile(name, items, events, rec['checked_at'])
        if name in state and (rec['status'] != 'FAIL' or
                              (rec.get('headline_hold_urls') and rec.get('samples'))):
            state[name]['review_window'] = [x for x in rec['reconciliation'] if x['kind'] == 'review']
    save_history(state, events, before)
    visible = public_events(events)
    for event in visible:
        links = state[event['company']].get('alternate_links', {}).get(event['id'], [])
        if links:
            ordered = list(dict.fromkeys([event['url'], *event.get('alternate_urls', []), *links]))
            ordered.sort(key=is_pdf)
            event['url'], event['alternate_urls'] = ordered[0], ordered[1:]
        if event.get('alternate_urls'):
            status[event['company']].setdefault('merged_links', []).append({
                'id':event['id'], 'url':event['url'], 'alternates':event['alternate_urls'],
                'reason':event.get('merge_reason','issuer-alternate')})
    save(STATUS, status)
    make_feeds(visible, companies, public_events(events, before_aliases=True))
    save(DOCS/'status.json', status)
    make_site(visible, status, companies)
    ok=sum(v['status']=='OK' for v in status.values()); fail=len(companies)-ok
    rss = sum(v['status']=='RSS_ONLY' for v in status.values())
    print('LEGACY71_AUDIT ' + json.dumps(audit_counts(status), sort_keys=True))
    print(f'Configured {len(companies)} | OK {ok} | RSS_ONLY {rss} | FAIL {fail-rss} | events {len(events)}')
    # Do not silently accept missing checks. GitHub Actions will show red if any source failed.
    if fail: raise SystemExit(2)
if __name__=='__main__':
    guard_publication()
    main()
