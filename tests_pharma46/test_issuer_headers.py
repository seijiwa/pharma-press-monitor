from pharma46.extract import article_details

BMS = 'https://news.bms.com/news/corporate-financial/2026/example/default.aspx'
HIMS = 'https://investors.hims.com/news/news-details/2026/example/default.aspx'
GSK = 'https://www.gsk.com/en-gb/media/press-releases/example/'
PFE = 'https://www.pfizer.com/news/press-release/press-release-detail/example'


def page(fields):
    return ('<html><body><h1>Release headline for investors</h1><main>' + fields
            + '<p>Next event on February 2, 2027. ' + 'Official release body. ' * 20
            + '</p></main></body></html>')


def test_issuer_dates_not_event_dates():
    for url, cls in [(BMS, 'module_date-text'), (HIMS, 'evergreen-news-date-text')]:
        field = f'<span class="{cls}">December 17, 2026</span>'
        result = article_details(url, page(field))
        assert result['body_confirmed'] and result['published_date'] == '2026-12-17'
        for invalid in ('', field * 2, field.replace('17,', '45,')):
            assert not article_details(url, page(invalid))['body_confirmed']


def test_gsk_day_month_and_crosscheck():
    field = '<time class="bts__date" datetime="09/12/2026 00:00:00">09 December 2026</time>'
    assert article_details(GSK, page(field))['published_date'] == '2026-12-09'
    for invalid in (field.replace('09/12', '12/09'), field.replace('09/12', 'bad'), field * 2, ''):
        assert not article_details(GSK, page(invalid))['body_confirmed']


def test_pfizer_banner_is_not_article_title():
    field = '<h1 class="article-title copy-clipboard">Actual pharmaceutical news headline</h1>'
    stamp = '<time datetime="2026-12-17">December 17, 2026</time>'
    assert article_details(PFE, page(field + stamp))['title'] == 'Actual pharmaceutical news headline'
    for bad in ('', field * 2):
        assert not article_details(PFE, page(stamp + bad))['body_confirmed']
    assert article_details('https://example.org/', page(field + stamp))['title'] == 'Release headline for investors'
