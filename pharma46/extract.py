"""Conservative parsing: only dated links in official listing content are candidates."""
import re
import json
from datetime import datetime, date
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup
from dateutil import parser as dateparser

DATE_RE = re.compile(
    r'\b(?:20\d{2}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]20\d{2}|'
    r'(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)[.]?\s+\d{1,2},?\s+20\d{2}|'
    r'\d{1,2}\s+(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+20\d{2})\b',
    re.I)
MONTH_DATE_RE = re.compile(r'^20\d{2}-\d{2}-\d{2}$')
EXCLUDE_RE = re.compile(r'/privacy|/terms|/careers?|/contact|/search|/login|/about-us|/governance|/investor-faq', re.I)
ARTICLE_RE = re.compile(r'/(?:news(?:room)?|press[-_]?releases?|media[-_]?releases?|news-release-details|press-release-details|news-details|akeso-news|article|stories|releases?|node)/[^/?#]+|/(?:pressReleasesDetail|newsDetail|newsCenterDetail)\.(?:do|aspx)',re.I)
NEXT_WORDS = {'next', 'older', 'next page', 'load more', 'more news', 'older posts', '>'}

def parse_date(text):
    if not text: return None
    if isinstance(text,str) and re.match(r'^20\d{2}-\d{2}-\d{2}T',text):
        try:return date.fromisoformat(text[:10]).isoformat()
        except ValueError:pass
    text=str(text)
    # CJK official listings: 2026年11月25日, 2026. 11. 25
    text=re.sub(r'(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日',r'\1-\2-\3',text)
    text=re.sub(r'(20\d{2})\s*\.\s*(\d{1,2})\s*\.\s*(\d{1,2})',r'\1-\2-\3',text)
    m=DATE_RE.search(text)
    if not m:return None
    sample=m.group(0)
    try:
        d=dateparser.parse(sample,dayfirst=bool(re.match(r'^\d{1,2}\s+[A-Za-z]',sample)),fuzzy=False)
        if d and 2018<=d.year<=datetime.now().year+1:return d.date().isoformat()
    except (ValueError,OverflowError,TypeError):pass
    return None

def host_matches(index_url, article_url):
    """Keep links at same registered domain or subdomains, not third-party ads."""
    a=urlparse(index_url).hostname or ''; b=urlparse(article_url).hostname or ''
    a=a.lower().removeprefix('www.');b=b.lower().removeprefix('www.')
    if a==b:return True
    # permit host subdomains only when registrable tail has >= 2 tokens
    return len(a.split('.'))>=2 and (b.endswith('.'+a) or a.endswith('.'+b))

def canonical(url):
    """Avoid an accidental query collapse for valid pagination, strip only fragments."""
    return url.split('#',1)[0]

def _closest_date(anchor):
    # If the anchor itself has a date, accept; else only bounded nearby text
    for node in [anchor, anchor.parent, anchor.parent.parent if anchor.parent else None,
                 anchor.parent.parent.parent if anchor.parent and anchor.parent.parent else None]:
        if node is None:continue
        # A whole list container can contain multiple dates: refuse that as evidence
        node_text=node.get_text(' ',strip=True)
        if len(node_text)>700:continue
        node_text=re.sub(r'(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日',r'\1-\2-\3',node_text)
        node_text=re.sub(r'(20\d{2})\s*\.\s*(\d{1,2})\s*\.\s*(\d{1,2})',r'\1-\2-\3',node_text)
        for time_node in node.select('time[datetime],time'):
            parsed=parse_date(time_node.get('datetime') or time_node.get_text(' ',strip=True))
            if parsed:return parsed
        dates=DATE_RE.findall(node_text)
        if len(dates)==1:
            return parse_date(dates[0])
    return None


# Site-scoped row selectors derived from captured official HTML in run 45913588099.
# Never use dates mentioned in headlines or unrelated tabs as publication dates.
def _sanofi_archive(page_url, soup):
    releases = {}
    for link in soup.select('a[href]'):
        url = canonical(urljoin(page_url, link['href']))
        loc = urlparse(url)
        if loc.path.rstrip('/') == '/en/media-room/press-releases/library':
            continue  # The archive index links to a separate document library.
        if not loc.path.startswith('/en/media-room/press-releases/'):
            continue
        match = re.fullmatch(r'/en/media-room/press-releases/(20\d{2})/(20\d{2}-\d{2}-\d{2})-\d{2}-\d{2}-\d{2}-\d+/?', loc.path)
        if not match or loc.hostname != 'www.sanofi.com' or loc.scheme != 'https':
            return []
        card = link
        for _ in range(3):
            card = card.parent
            if card is None:
                return []
        titles = card.select('div.MuiTypography-h3')
        dates = card.select('div.MuiTypography-body2')
        if len(titles) != 1 or len(dates) != 1 or len(card.select('a[href]')) != 1:
            return []
        title = ' '.join(titles[0].get_text(' ', strip=True).split())
        day = parse_date(dates[0].get_text(' ', strip=True))
        if (day != match[2] or day[:4] != match[1] or len(title) < 16
                or title.lower() == 'read the press release' or url in releases):
            return []
        releases[url] = {'url': url, 'title': title[:500], 'listing_date': day}
    return list(releases.values())


def zealand_wire(url, published, title):
    """Only dated issuer links on the dedicated archive, never generic wire results."""
    match = re.fullmatch(
        r'https://www\.globenewswire\.com/news-release/(20\d\d/\d\d/\d\d)/\d+/0/en/'
        r'([a-z0-9-]+)\.html', url)
    return bool(match and match[1].replace('/', '-') == published
                and re.search(r'(?:^|-)zealand-pharma(?:-|$)', match[2])
                and re.search(r'\bZealand\s+Pharma\b', title, re.I))


def _novo_detail(url, soup):
    root = soup.select('.investornews-wrapper')
    empty = dict(url=url, title='', published_date=None, body='', body_confirmed=False)
    if len(root) != 1:
        return empty
    def field(selector):
        nodes = root[0].select(selector)
        return ' '.join(nodes[0].get_text(' ', strip=True).split()) if len(nodes) == 1 else ''
    title = field('h2#sectionHeading')
    stamp = field('p#news_date')
    if not stamp or stamp != field('p#news_time'):
        return empty
    try:
        published = datetime.strptime(stamp, '%Y-%m-%dT%H:%M:%SZ').date().isoformat()
    except ValueError:
        return empty
    body = field('.news-content section')
    return dict(url=url, title=title[:500], published_date=published, body=body[:15000],
                body_confirmed=len(title) > 12 and len(body) > 180)


def _row_listing(page_url,soup):
    host=(urlparse(page_url).hostname or '').lower()
    path=urlparse(page_url).path
    spec=None
    strict_ir = False
    if host=='www.gsk.com' and path.rstrip('/')=='/en-gb/media/press-releases':
        spec=('#latest-releases li.simple-listing__item','a.simple-listing__link[href]','a.simple-listing__link time[datetime]','a.simple-listing__link h2','mdy')
    elif host in ('ir.orukatx.com','ir.veratx.com') and path.rstrip('/')=='/news-events/press-releases':
        # VERA's December 2026 cards include a future PDUFA date in the teaser.
        # Only the adjacent dedicated NIR publication date is evidence (M036).
        spec=('article.nir-widget-article','.nir-widget--news--headline a[href*="/news-releases/news-release-details/"]','.nir-widget--news--date-time','.nir-widget--news--headline','mdy')
    elif host=='investor.regeneron.com' and path.rstrip('/')=='/news/press-releases':
        spec=('div.pressReleaseItem','a[href*="/news-releases/news-release-details/"]','p.small','h2','mdy')
    elif host=='ir.revmed.com' and path.rstrip('/')=='/press-releases':
        spec=('div.single-release','.right-area a[href*="/news-releases/news-release-details/"]','.left-area .date','.left-area .title','mdy')
    elif host=='samsungbiologics.com' and path.rstrip('/') in ('/media/company-news','/front/en/mediaCenter/pressReleasesList.do'):
        spec=('ul.ajaxlist li.tagClass','a.tr[href*="/media/company-news/"]','span.date','dt.tit-box p','mdy')
    if spec is not None:
        strict_ir = True
    elif host=='news.abbvie.com':
        spec=('.wd_item_wrapper','.wd_title a[href]','.wd_date',None,'mdy')
    elif host=='www.jnj.com' and path.rstrip('/')=='/media-center/press-releases':
        # Captured official search-results cards, Dec 2 run 46726185184.
        # The PagePromo-category and CTA links are not release headlines.
        spec=('li.SearchResultsModule-results-item','.PagePromo-title a[href]','.PagePromo-date',None,'mdy')
    elif host=='ir.vikingtherapeutics.com':
        spec=('li.wd_item','.wd_title a[href]','.wd_date',None,'mdy')
    elif host=='www.novartis.com' and path.rstrip('/')=='/news':
        spec=('#tab-all li.each-item','a[href]','time','h3','mdy')
    elif host in ('www.galderma.com','galderma.com') and path.rstrip('/') in ('/news','/newsroom'):
        spec=('a.news-teaser',None,'.header p','h2.title','mdy')
    elif host in ('news.bms.com','investors.hims.com','smmttx.com','ir.tevapharm.com'):
        spec=('.module_item:has(.module_headline-link)','.module_headline-link[href]','.module_date-time',None,'mdy')
    elif host=='www.biomarin.com' and '/news/press-releases' in path:
        spec=('article.press-release','h3 a[href]','p.date',None,'mdy')
    elif host=='c2n.com' and '/news-releases' in path:
        spec=('article.blog-item','.blog-title a[href]','time.blog-date',None,'short_mdy')
    elif host=='www.sumitomo-pharma.com' and path.rstrip('/')=='/news':
        spec=('li:has(.date-container)','.text a[href], .pdf-link a[href]','.date-container .date','.text','mdy')
    elif host=='www.daiichisankyo.com' and '/media/press_release' in path:
        spec=('li.active:has(.newsDate)','.newsTitle a[href]','.newsDate','.newsTitle','mdy')
    elif host=='investors.immunome.com' and path.startswith('/news-releases'):
        spec=('.content-wrapper','h3 a[href]','div.dynamic','h3','mdy')
    elif host=='www.grifols.com' and path.rstrip('/')=='/en/newsroom':
        spec=('.card-content:has(a[href*="/en/view-news/-/news/"])','.button-row a[href]','.card-metadata','p.text-lg.text-bold','mdy')
    elif host=='www.alkermes.com' and path.rstrip('/')=='/news':
        spec=('div','p a[href*="investor.alkermes.com/news-releases/news-release-details/"]','p strong span','p','mdy')
    elif host=='www.zealandpharma.com' and path.rstrip('/')=='/news-media':
        spec=('.card.card-list.card-article','.card-list__cta a[href]','.card__meta time','.card-list__main h2','mdy')
    elif host=='investors.biogen.com' and path.rstrip('/')=='/news/news-releases':
        spec=('.card.cmp-card-tile','.card-body a[href*="/news-releases/news-release-details/"]','.news-date','.card-title','mdy')
    elif host=='ir.ionis.com' and path.rstrip('/') in ('/news-releases','/investor-news/press-releases'):
        spec=('.llf-row:has(.nir-widget--news--date-time)','.nir-widget--news--headline a[href]','.nir-widget--news--date-time','.nir-widget--news--headline','mdy')
    elif host=='neurocrine.gcs-web.com' and path.rstrip('/')=='/investors/news-releases':
        spec=('div.py-5.border-b.border-brand-green-deep','.nir-widget--news--read-more a[href]','.investor-news-date','.investor-event-title','short_mdy')
    elif host=='en.innoventbio.com' and path.rstrip('/')=='/InvestorsAndMedia/PressRelease':
        spec=('.data_list .data_row','a.neibujump[href]','.data_title','.div_content','mdy')
    elif host=='www.catalent.com' and path.rstrip('/')=='/news':
        spec=('#tabpanel-news-listing article','a[href]','p','h2','mdy')
    elif host in ('www.kelun-biotech.com','en.kelun-biotech.com') and path.lower()=='/newscenter.aspx':
        # Official archive provides the actual publisher link in a hidden input;
        # do not confuse the javascript "More" control with an article.
        nodes=soup.select('.text-box:has(p.time)')
        if not nodes:return []
        entries={}
        for row in nodes:
            dn=row.select_one('p.time');tn=row.select_one('h3.title');a=row.select_one('input.otherlinks[value]')
            if not (dn and tn and a):return []
            url=a['value'];u=urlparse(url)
            valid=(u.scheme=='https' and ((host=='www.kelun-biotech.com' and u.hostname=='mp.weixin.qq.com' and u.path.startswith('/s/'))
                   or (host=='en.kelun-biotech.com' and u.hostname=='www.prnewswire.com' and '/news-releases/' in u.path)))
            dt=parse_date(dn.get_text(' ',strip=True));title=tn.get_text(' ',strip=True)
            if not valid or not dt or not title or url in entries:return []
            entries[url]={'url':url,'title':title[:500],'listing_date':dt}
        # This recognizes only directly linked listing entries. The engine still
        # requires original verification for every release in the window.
        return list(entries.values())
    if spec is None:return None
    rows,anchor_sel,date_sel,title_sel,date_kind=spec
    # Avoid nested :has() selectors: SoupSieve strict-mode rejects them.
    if host=='investors.immunome.com' and path.startswith('/news-releases'):
        nodes=[row for row in soup.select('.content-wrapper')
               if row.select_one('h3 a[href]')]
    elif host=='www.alkermes.com' and path.rstrip('/')=='/news':
        nodes=[]
        for link in soup.select(anchor_sel):
            p=link.parent
            row=p.parent if p and p.name=='p' else None
            if row is None or row.name!='div':return []
            if not any(row is candidate for candidate in nodes):nodes.append(row)
    else:
        nodes=soup.select(rows)
    if not nodes:
        if strict_ir:return []
        if host=='www.jnj.com' and path.rstrip('/')=='/media-center/press-releases':
            return []  # do not fall back to category/adjacent-date guessing
        return None if soup.select('main article time[datetime]') else []
    result={}
    for row in nodes:
        if (strict_ir or host == "www.zealandpharma.com") and any(len(row.select(sel)) != 1 for sel in (anchor_sel,date_sel,title_sel)):
            return []
        a=row.select_one(anchor_sel) if anchor_sel else row
        dn=row.select_one(date_sel)
        tn=row.select_one(title_sel) if title_sel else a
        if host=='www.alkermes.com':
            dated=[p for p in row.find_all('p',recursive=False) if p.select_one('strong span')]
            if len(dated)!=1:return []
            tn=dated[0]
            dn=tn.select_one('strong span')
        if a is None or dn is None or tn is None or not a.get('href'):return []
        url=canonical(urljoin(page_url,a['href']))
        if strict_ir:
            loc=urlparse(url)
            prefix='/media/company-news/' if host=='samsungbiologics.com' else '/news-releases/news-release-details/'
            if host=='www.gsk.com':prefix='/en-gb/media/press-releases/'
            if (loc.scheme!='https' or loc.hostname!=host or not loc.path.startswith(prefix)
                    or not loc.path[len(prefix):].strip('/') or url in result):
                return []
        if host=='www.jnj.com' and path.rstrip('/')=='/media-center/press-releases':
            release_path=urlparse(url).path.rstrip('/')
            slug=release_path.removeprefix('/media-center/press-releases/')
            if (not release_path.startswith('/media-center/press-releases/')
                    or not slug or '/' in slug
                    or slug in {'corporate','financial','innovative-medicine','medical-technologies'}):
                return []
        external_zealand = host == 'www.zealandpharma.com' and path.rstrip('/') == '/news-media' and not host_matches(page_url, url)
        if (not host_matches(page_url,url) and not external_zealand) or url==canonical(page_url):return []
        date_text=dn.get('datetime') or dn.get_text(' ',strip=True)
        if host=='ir.veratx.com' and strict_ir:
            # Accept the observed detail slug only; do not count tracking aliases.
            if loc.query or not re.fullmatch(r'/news-releases/news-release-details/[a-z0-9-]+',loc.path):return []
            # Captured VERA archive uses one visible month/day/year field.
            # Reject malformed or conflicting metadata rather than guessing a date.
            visible=' '.join(dn.get_text(' ',strip=True).split())
            if not re.fullmatch(r'[A-Za-z]{3} \d{1,2}, 20\d{2}',visible):return []
            if dn.has_attr('datetime'):
                machine=dn['datetime']
                # This is a day-only list field; any metadata must be an exact ISO day.
                if not MONTH_DATE_RE.fullmatch(machine) or parse_date(machine)!=parse_date(visible):return []
            date_text=visible
        # Only this dedicated date field can supply the two-digit or spaced year.
        compact=re.sub(r'\s*([./-])\s*',r'\1',date_text)
        if date_kind=='short_mdy' and re.fullmatch(r'\d{1,2}/\d{1,2}/\d{2}',compact):
            m,d,y=map(int,compact.split('/'))
            try:published=date(2000+y,m,d).isoformat()
            except ValueError:return []
        elif re.fullmatch(r'\d{1,2}[./-]\d{1,2}[./-]20\d{2}',compact):
            m,d,y=map(int,re.split(r'[./-]',compact))
            try:published=date(y,m,d).isoformat()
            except ValueError:return []
        else:published=parse_date(date_text)
        title=' '.join(tn.get_text(' ',strip=True).split())
        if host=='www.alkermes.com':
            title=title.removeprefix(' '.join(dn.get_text(' ',strip=True).split())).strip()
        if not published or not title:return []
        if external_zealand and not zealand_wire(url, published, title):return []
        if url in result and result[url]['listing_date']!=published:
            return []  # inconsistent duplicated row is not coverage evidence
        result.setdefault(url,{'url':url,'title':title[:500],'listing_date':published})
    return list(result.values())

def _corporate_cards(page_url,soup):
    p=urlparse(page_url)
    spec={
        ('www.biogen.com','/home.html'):('.news-feed-item','.news-feed-date','.news-feed-title'),
        ('www.biogen.com',''):('.news-feed-item','.news-feed-date','.news-feed-title'),
        ('www.erasca.com',''):('.announce','p.date','a[href]'),
        ('erasca.com',''):('.announce','p.date','a[href]'),
        ('www.harmonybiosciences.com','/newsroom'):('article.post','.post__meta','.post__title'),
        ('kuraoncology.com','/newsroom'):('.pr_post_listing','.pr_post_date','.pr_post_title')
    }.get((p.hostname,p.path.rstrip('/')))
    if not spec:return None
    rows={}
    for box in soup.select(spec[0]):
        a=box.select_one('a[href*="/news-release-details/"]')
        if not a:continue
        dn=box.select_one(spec[1]);tn=box.select_one(spec[2])
        if not dn or not tn:return []
        raw=dn.get_text(' ',strip=True)
        if spec[0]=='.announce':raw=re.sub(r'\.\s*','.',raw)
        if len(DATE_RE.findall(raw))!=1:return []
        day=parse_date(raw)
        url=canonical(urljoin(page_url,a['href'].strip()))
        title=' '.join(tn.get_text(' ',strip=True).split())
        if not day or len(title)<16 or not host_matches(page_url,url):return []
        if url in rows and rows[url]['listing_date']!=day:return []
        rows[url]=dict(url=url,listing_date=day,title=title[:500])
    return list(rows.values())


def listing_entries(page_url, html, preserve_order=False):
    soup=BeautifulSoup(html,'html.parser')
    for el in soup.select('header,footer,nav,[role="navigation"]'):
        el.decompose()
    loc = urlparse(page_url)
    if loc.hostname == 'www.sanofi.com' and loc.path.rstrip('/') == '/en/media-room/press-releases':
        scoped = _sanofi_archive(page_url, soup)
    else:
        scoped = _corporate_cards(page_url,soup)
        if scoped is None:scoped = _row_listing(page_url,soup)
    if scoped is not None:
        return scoped if preserve_order else sorted(scoped,key=lambda x:(x['listing_date'],x['url']),reverse=True)
    entries={}
    for a in soup.find_all('a',href=True):
        href=a['href'].strip()
        if href.startswith(('javascript:','mailto:','#','data:')):continue
        url=canonical(urljoin(page_url,href))
        if not url.startswith(('https://','http://')) or not host_matches(page_url,url):continue
        if EXCLUDE_RE.search(url):continue
        if not ARTICLE_RE.search(urlparse(url).path):
            # Permit deep-segment date paths, even if the route is different.
            if not re.search(r'/20\d{2}[/\-]\d{2}[/\-]\d{2}',url):continue
        if urlparse(url).path.rstrip('/') == urlparse(page_url).path.rstrip('/') and urlparse(url).query == urlparse(page_url).query:continue
        title=' '.join(a.get_text(' ',strip=True).split())
        if len(title)<16:
            h=a.find(['h2','h3','h4'])
            if h:title=h.get_text(' ',strip=True)
        if len(title)<16 or title.lower().startswith(('read more','read the release','view more')):
            parent=a.parent
            for _ in range(3):
                if parent is None:break
                heading=parent.find(['h2','h3','h4'])
                if heading and 16<=len(heading.get_text(' ',strip=True))<=450:
                    title=heading.get_text(' ',strip=True);break
                parent=parent.parent
        if not (16<=len(title)<=600):continue
        published=_closest_date(a)
        if not published:continue
        if url not in entries or len(title)>len(entries[url]['title']):
            entries[url]={'url':url,'title':title[:500],'listing_date':published}
    if preserve_order:
        return list(entries.values())
    return sorted(entries.values(),key=lambda x:(x['listing_date'],x['url']),reverse=True)

def next_page_urls(page_url,html):
    soup=BeautifulSoup(html,'html.parser');links=[]
    for a in soup.find_all('a',href=True):
        label=' '.join(a.get_text(' ',strip=True).lower().split())
        rel=' '.join(a.get('rel',[])).lower()
        aria=str(a.get('aria-label','')).lower()
        href=a['href']; url=canonical(urljoin(page_url,href))
        if not host_matches(page_url,url) or url==canonical(page_url):continue
        if 'next' in rel or label in NEXT_WORDS or 'next page' in aria:
            links.append(url)
    if urlparse(page_url).hostname=='www.jnj.com' and urlparse(page_url).path=='/media-center/press-releases':
        for n in soup.select('bsp-load-more[data-url]'):
            url=canonical(urljoin(page_url,n['data-url']))
            if (host_matches(page_url,url) and urlparse(url).path==urlparse(page_url).path and
                re.fullmatch(r'p=\d+',urlparse(url).query) and url!=canonical(page_url)):
                links.append(url)
    return list(dict.fromkeys(links))

def page_has_unresolved_load_more(html,page_url=None,found_boundary=False):
    soup=BeautifulSoup(html,'html.parser')
    text=soup.get_text(' ',strip=True).lower()
    present=any(x in text for x in ('load more', 'show more releases', 'load additional', 'view more news'))
    if not present or not page_url:return present
    host=urlparse(page_url).hostname
    # The next page is explicit, not an unresolved JS-only continuation.
    if host=='www.jnj.com' and next_page_urls(page_url,html):
        controls=soup.select('bsp-load-more[data-url]')
        if len(controls)==1:
            controls[0].decompose()
            remaining=soup.get_text(' ',strip=True).lower()
            return any(x in remaining for x in ('load more','show more releases','load additional','view more news'))
    if host=='www.catalent.com' and urlparse(page_url).path.rstrip('/')=='/news' and found_boundary:
        panel=soup.select_one('#tabpanel-news-listing')
        if panel:
            controls=[b for b in panel.select('button') if b.get_text(' ',strip=True).lower()=='load more press releases']
            counts=[re.fullmatch(r'Showing\s+(\d+)\s+of\s+(\d+)\s+Press Releases',p.get_text(' ',strip=True),re.I) for p in panel.select('p')]
            counts={tuple(map(int,m.groups())) for m in counts if m}
            if len(controls)==1 and len(counts)==1:
                visible,total=next(iter(counts))
                articles=panel.select('article')
                scoped=_row_listing(page_url,soup)
                if 0<visible==len(articles)==len(scoped or [])<total:
                    controls[0].decompose()
                    remaining=soup.get_text(' ',strip=True).lower()
                    return any(x in remaining for x in ('load more','show more releases','load additional','view more news'))
    # KURA has a separate interactive News & Perspectives section. In the
    # captured official newsroom, the press panel is a chronological three-card
    # summary with an explicit View All link. The unrelated control must not
    # invalidate an already observed older boundary (M037). The engine still
    # requires the exact previously verified IR anchor and original checks.
    if (host=='kuraoncology.com' and urlparse(page_url).path.rstrip('/')=='/newsroom'
            and found_boundary):
        press=soup.select('#press-releases')
        perspectives=soup.select('#news-perspectives')
        controls=soup.select('#load-more')
        if len(press)==len(perspectives)==len(controls)==1:
            panel=press[0]; other=perspectives[0]; control=controls[0]
            if (not panel.select('#news-perspectives') and not other.select('#press-releases')
                    and not panel.select('#load-more') and len(other.select('#load-more'))==1):
                view_all=[a for a in panel.select('a[href]')
                          if a.get_text(' ',strip=True).lower()=='view all']
                more=control.select('a[aria-label="Load More"]')
                cards=panel.select('.pr_post_listing')
                scoped=_corporate_cards(page_url,soup)
                if (len(view_all)==1 and view_all[0]['href']=='https://ir.kuraoncology.com/press-releases'
                        and len(more)==len(control.select('a[href]'))==1
                        and control.get_text(' ',strip=True).lower()=='load more'
                        and len(cards)==len(soup.select('.pr_post_listing'))==len(scoped or [])==3
                        and all(re.fullmatch(r'https://ir\.kuraoncology\.com/news-releases/news-release-details/[^/?#]+/?',
                                             row['url']) for row in scoped)):
                    control.decompose()
                    remaining=soup.get_text(' ',strip=True).lower()
                    return any(x in remaining for x in ('load more','show more releases','load additional','view more news'))
    # Viking has a declared offset/count on the exact chronological list.
    # Only resolve the continuation after the audited date boundary is reached,
    # with a complete visible page and no other unresolved load-more control.
    if host=='ir.vikingtherapeutics.com' and found_boundary:
        controls=soup.select('button.wd_load_more-trigger[data-limit][data-offset][data-total][data-content]')
        if len(controls)==1:
            control=controls[0]
            try:
                limit,offset,total=(int(control['data-'+k]) for k in ('limit','offset','total'))
                rows=soup.select('.wd_item_list li.wd_item')
                scoped=_row_listing(page_url,soup)
                if control['data-content']=='.wd_item_list' and 0<limit==offset==len(rows)==len(scoped or [])<total:
                    control.decompose()
                    remaining=soup.get_text(' ',strip=True).lower()
                    return any(x in remaining for x in ('load more','show more releases','load additional','view more news'))
            except (ValueError,TypeError):pass
    return present


_USE_GENERIC_DATE = object()


def _issuer_header(url, soup, title):
    """Use only unique release fields on the observed original-page templates."""
    loc = urlparse(url)
    host, path = loc.hostname, loc.path
    if (host in {'investor.regeneron.com','ir.orukatx.com'}
            and re.fullmatch(r'/news-releases/news-release-details/[^/]+/?',path)):
        stamps=soup.select('div.field--name-field-nir-news-date')
        if len(stamps)!=1:
            return title,None
        value=' '.join(stamps[0].get_text(' ',strip=True).split())
        m=re.fullmatch(r'([A-Za-z]+ \d{1,2}, 20\d{2})(?: at \d{1,2}:\d{2} [AP]M [A-Z]{2,5})?',value)
        return title,parse_date(m[1]) if m else None
    if host == 'www.pfizer.com' and path.startswith('/news/press-release/press-release-detail/'):
        headings = soup.select('h1.article-title')
        if len(headings) != 1:
            return '', _USE_GENERIC_DATE
        return headings[0].get_text(' ', strip=True), _USE_GENERIC_DATE
    if host == 'news.bms.com' and path.startswith('/news/corporate-financial/'):
        selector = 'span.module_date-text'
    elif host == 'investors.hims.com' and path.startswith('/news/news-details/'):
        selector = 'span.evergreen-news-date-text'
    elif host == 'www.gsk.com' and path.startswith('/en-gb/media/press-releases/'):
        selector = 'time.bts__date'
    else:
        return title, _USE_GENERIC_DATE
    dates = soup.select(selector)
    if len(dates) != 1:
        return title, None
    node = dates[0]
    visible = node.get_text(' ', strip=True)
    if not DATE_RE.fullmatch(visible):
        return title, None
    day = parse_date(visible)
    if selector == 'time.bts__date':
        try:
            machine = datetime.strptime(node.get('datetime') or '', '%d/%m/%Y %H:%M:%S')
        except ValueError:
            return title, None
        if machine.date().isoformat() != day:
            return title, None
    return title, day

def _rvmd_original(url, soup):
    invalid = {'url':url, 'title':'', 'published_date':None, 'body':'', 'body_confirmed':False}
    articles = soup.select('article.single-news-article')
    if len(articles) != 1:
        return invalid
    fields = [articles[0].select(selector) for selector in
              (':scope > header.single-news-header > h1',
               ':scope > header.single-news-header > time[datetime]',
               ':scope > div.single-news-body')]
    if any(len(nodes) != 1 for nodes in fields):
        return invalid
    title, visible, body = (' '.join(nodes[0].get_text(' ',strip=True).split()) for nodes in fields)
    try:
        day = datetime.fromisoformat(fields[1][0]['datetime']).date().isoformat()
    except (ValueError,TypeError):
        return invalid
    if not DATE_RE.fullmatch(visible) or parse_date(visible) != day:
        return invalid
    return {'url':url,'title':title[:500],'published_date':day,'body':body[:15000],
            'body_confirmed':len(body)>180 and len(title)>12}


def _release_body(url, soup):
    if re.fullmatch(r'https://www\.revmed\.com/media/news/\d+/[a-z0-9-]+/?', url):
        return _rvmd_original(url, soup)
    if re.fullmatch(r'https://en\.innoventbio\.com/InvestorsAndMedia/PressReleaseDetail\?key=\d+', url):
        selectors = ('div.stp-title-out', 'div.published_at_new', 'div.stp-subtitle-out-html')
        innovent = True
    elif re.fullmatch(r'https://samsungbiologics\.com/media/company-news/[^/?#]+/?', url):
        selectors = ('.press_release_view .board_top h1', '.press_release_view .board_top .board_date',
                     '.press_release_view .board_cont_text .pc.fr-view')
        innovent = False
    else:
        return None
    nodes = [soup.select(selector) for selector in selectors]
    invalid = {'url':url, 'title':'', 'published_date':None, 'body':'', 'body_confirmed':False}
    if any(len(group) != 1 for group in nodes):
        return invalid
    if innovent and not all(group[0].parent is nodes[0][0].parent for group in nodes):
        return invalid
    title, stamp, body = (' '.join(group[0].get_text(' ', strip=True).split()) for group in nodes)
    if innovent:
        match = re.fullmatch(r'Published on:\s*([A-Za-z]+ \d{1,2})\s*(?:st|nd|rd|th)?\s*, (20\d{2})(?: Back)?',stamp)
        day = parse_date(match[1]+', '+match[2]) if match else None
    else:
        day = parse_date(stamp) if len(DATE_RE.findall(stamp)) == 1 else None
        lead = re.search(r'Incheon,\s*S\. Korea,\s*([A-Za-z]+ \d{1,2}, 20\d{2})',body[:500])
        if not lead or day != parse_date(lead[1]):
            return invalid
    return {'url':url,'title':title[:500],'published_date':day,'body':body[:15000],
            'body_confirmed':bool(day and len(body)>180 and len(title)>12)}


def article_details(url,html):
    soup=BeautifulSoup(html,'html.parser')
    if re.fullmatch(r'https://www\.novonordisk\.com/news-and-media/news-and-ir-materials/news-details\.html\?id=\d+', url):
        return _novo_detail(url, soup)
    scoped = _release_body(url, soup)
    if scoped is not None:
        return scoped
    title=(soup.find('meta',attrs={'property':'og:title'}) or {}).get('content')
    if not title:
        h=soup.find('h1')
        title=h.get_text(' ',strip=True) if h else (soup.title.get_text(' ',strip=True) if soup.title else '')
    datev=None
    for attrs in ({'property':'article:published_time'},{'name':'date'},{'name':'pubdate'},
                  {'name':'datePublished'},{'itemprop':'datePublished'}):
        node=soup.find('meta',attrs=attrs)
        if node:datev=parse_date(node.get('content') or node.get('datetime'))
        if datev:break
    if not datev:
        time_node=soup.find('time')
        if time_node:datev=parse_date(time_node.get('datetime') or time_node.get_text(' ',strip=True))
    if not datev:
        for script in soup.find_all('script',type='application/ld+json'):
            try:
                data=json.loads(script.string or script.get_text())
                if isinstance(data,list):nodes=data
                elif isinstance(data,dict) and '@graph' in data:nodes=data['@graph']
                else:nodes=[data]
                for node in nodes:
                    if isinstance(node,dict):
                        datev=parse_date(node.get('datePublished'))
                        if datev:break
                if datev:break
            except (ValueError,TypeError):pass
    title, header_date = _issuer_header(url, soup, title)
    for el in soup.select('nav,header,footer,script,style,aside'):
        el.decompose()
    main=soup.select_one('article') or soup.select_one('main') or soup.select_one('[class*=body]') or soup.body
    body=' '.join(main.get_text(' ',strip=True).split()) if main else ''
    # A missing or ambiguous issuer date cannot be rescued by a date in the body.
    if header_date is not _USE_GENERIC_DATE:
        datev = header_date
    elif not datev and not (urlparse(url).hostname == 'www.globenewswire.com'
                            and 'zealand-pharma' in urlparse(url).path.lower()):
        datev = parse_date(body[:750])
    return {'url':url,'title':str(title)[:500],'published_date':datev,'body':body[:15000],
            'body_confirmed':bool(datev and len(body)>180 and len(title)>12)}
