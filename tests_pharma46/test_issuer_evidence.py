from datetime import datetime, timezone
from types import SimpleNamespace

from pharma46.extract import article_details, listing_entries, zealand_wire
from pharma46.engine import zealand_original

NOVO = 'https://www.novonordisk.com/news-and-media/news-and-ir-materials/news-details.html?id=123456'
ARCHIVE = 'https://www.zealandpharma.com/news-media/'
WIRE = 'https://www.globenewswire.com/news-release/2026/12/18/123/0/en/transactions-in-zealand-pharma-shares.html'
TITLE = 'Transactions in Zealand Pharma shares'
DATE = '2026-12-18'


def test_novo_detail():
    page = ('<div class="investornews-wrapper"><h1>Press release</h1>'
            '<p id="news_time">2026-12-18T23:00:00Z</p><p id="news_date">2026-12-18T23:00:00Z</p>'
            '<div class="news-content"><h2 id="sectionHeading">Original company update</h2>'
            '<section>' + 'Report text. ' * 30 + '</section></div></div>')
    result = article_details(NOVO, page)
    assert result['body_confirmed'] and result['title'] == 'Original company update'
    assert result['published_date'] == DATE
    for bad in [page + page, page.replace('news_date', 'missing'),
                page.replace('23:00', '21:00', 1), page.replace('sectionHeading', 'missing'),
                page.replace('Report text. ', '')]:
        assert not article_details(NOVO, bad)['body_confirmed']


def test_zealand_card():
    page = ('<div class="card card-list card-article"><div class="card__meta"><time>18 Dec 2026</time></div>'
            f'<div class="card-list__main"><h2>{TITLE}</h2></div>'
            f'<div class="card-list__cta"><a href="{WIRE}">READ MORE</a></div></div>')
    assert listing_entries(ARCHIVE, page) == [dict(url=WIRE, listing_date=DATE, title=TITLE)]
    for bad in [page.replace('18 Dec', '19 Dec'), page.replace('zealand-pharma', 'unrelated'),
                page.replace(TITLE, 'Other issuer'), page.replace('wire.com', 'wire.com.invalid')]:
        assert not listing_entries(ARCHIVE, bad)


def test_zealand_identity():
    row = dict(url=WIRE, listing_date=DATE, title=TITLE)
    now = datetime.now(timezone.utc)
    detail = dict(title=TITLE, published_date=DATE, body='Zealand Pharma announcement')
    article = SimpleNamespace(final_url=WIRE, http_status=200, age_seconds=0, response_date=None)
    assert zealand_original(ARCHIVE, row, article, detail, now)
    for bad in [dict(title='Other'), dict(body='No issuer'), dict(published_date='2026-12-17')]:
        assert not zealand_original(ARCHIVE, row, article, {**detail, **bad}, now)
    for bad in [dict(final_url=WIRE+'?redirect'), dict(age_seconds=200000), dict(http_status=403)]:
        assert not zealand_original(ARCHIVE, row, SimpleNamespace(**{**vars(article), **bad}), detail, now)
    assert not zealand_wire(WIRE.replace('https:', 'http:'), DATE, TITLE)
