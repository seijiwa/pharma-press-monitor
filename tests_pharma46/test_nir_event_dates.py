from pharma46.extract import article_details, listing_entries

PATH = '/news-releases/news-release-details/event'
DATE = '<div class="field field--name-field-nir-news-date">December 17, 2026 at 4:10 PM EST</div>'
TITLE = 'Financial results conference on January 29, 2027'


def test_announcement_date_instead_of_conference_date():
    for host in ['investor.regeneron.com','ir.orukatx.com']:
        url = 'https://' + host + PATH
        body = '<h1>' + TITLE + '</h1><article>' + TITLE + ' details' * 40 + '</article>'
        assert article_details(url,DATE+body)['published_date'] == '2026-12-17'
        for invalid in ('',DATE*2,DATE.replace('December','Bad')):
            assert not article_details(url,invalid+body)['body_confirmed']


def test_oruka_local_date():
    row = ('<article class="nir-widget-article"><div class="nir-widget--news--headline">'
           f'<a href="{PATH}">{TITLE}</a></div>'
           '<div class="nir-widget--news--date-time">December 11, 2026</div></article>')
    url = 'https://ir.orukatx.com/news-events/press-releases'
    assert listing_entries(url,row)[0]['listing_date'] == '2026-12-11'
    assert not listing_entries(url,row.replace('date-time','unknown'))
