from pharma46.extract import listing_entries
from pharma46.engine import innovent_detail

PREFIX = '/news-releases/news-release-details/'
REGN = 'https://investor.regeneron.com/news/press-releases'
ROW = ('<div class="pressReleaseItem"><p class="small">December 17, 2026 4:10 PM EST</p>'
       '<h2>Financial results on January 29, 2027</h2>'
       f'<a href="{PREFIX}results">Read press release</a></div>')


def test_regn_event_date_is_not_publication_date():
    rows = listing_entries(REGN, ROW)
    assert len(rows) == 1 and rows[0]['listing_date'] == '2026-12-17'
    assert rows[0]['title'].startswith('Financial')
    for bad in (ROW + ROW, ROW.replace('small', 'unknown'), ROW.replace('<h2>', '<h2>Other</h2><h2>'),
                ROW.replace(PREFIX, 'https://example.org' + PREFIX)):
        assert not listing_entries(REGN, bad)


def test_icon_anchor_and_separate_title():
    row = ('<div class="single-release"><div class="left-area"><div class="date">December 4, 2026</div>'
           '<div class="title">Revolution Medicines announcement</div></div>'
           f'<div class="right-area"><a href="{PREFIX}release"><img></a></div></div>')
    rows = listing_entries('https://ir.revmed.com/press-releases', row)
    assert rows[0]['title'] == 'Revolution Medicines announcement'
    assert rows[0]['listing_date'] == '2026-12-04'


def test_samsung_only_local_headline():
    row = ('<ul class="ajaxlist"><li class="tagClass"><a class="tr" href="/media/company-news/cdp">'
           '<dt class="tit-box"><strong>Press Releases</strong><p>Samsung Biologics receives rating</p>'
           '<span class="date">Dec 2, 2026</span></dt></a><a href="/other">Keyword</a></li></ul>')
    rows = listing_entries('https://samsungbiologics.com/media/company-news', row)
    assert rows[0]['title'] == 'Samsung Biologics receives rating'
    assert rows[0]['listing_date'] == '2026-12-02'


def test_innovent_exact_detail():
    url = 'https://en.innoventbio.com/InvestorsAndMedia/PressReleaseDetail?key=630'
    assert innovent_detail(url)
    assert not innovent_detail(url + '&other=1')
    assert not innovent_detail(url.replace('en.', 'www.'))
