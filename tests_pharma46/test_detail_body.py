from pharma46.extract import article_details


def test_innovent_uses_publisher_date():
    url = 'https://en.innoventbio.com/InvestorsAndMedia/PressReleaseDetail?key=630'
    page = ('<div><div class="stp-title-out">Innovent announces clinical data</div>'
            '<div class="published_at_new">Published on: Dec 14<sup>th</sup>, 2026 Back</div>'
            '<div class="stp-subtitle-out-html">Dec. 13, 2026 ' + 'article body ' * 20 + '</div></div>')
    assert article_details(url,page)['published_date'] == '2026-12-14'
    assert article_details(url,page)['body_confirmed']
    for bad in (page * 2, page.replace('published_at_new','other'), '<body>Loading...</body>'):
        assert not article_details(url,bad)['body_confirmed']


def test_samsung_requires_consistent_dateline():
    url = 'https://samsungbiologics.com/media/company-news/release'
    page = ('<div class="press_release_view"><div class="board_top"><h1>Company announcement</h1>'
            '<div class="board_date">UPDATE | December 2, 2026</div></div>'
            '<div class="board_cont_text"><div class="pc fr-view">Incheon, S. Korea, December 2, 2026 '
            + 'body content ' * 20 + '</div></div></div>')
    assert article_details(url,page)['body_confirmed']
    assert not article_details(url,page.replace('UPDATE | December 2','UPDATE | December 3'))['body_confirmed']
