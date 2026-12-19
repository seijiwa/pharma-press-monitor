from pharma46.extract import article_details

URL = 'https://www.revmed.com/media/news/13776/revolution-medicines-announces-availability-of-rasonque-dara'
BANNER = '<meta property="og:title" content="Media - Revolution Medicines"><h1>Press Releases</h1>'
CARD = ('<article class="single-news-article"><header class="single-news-header">'
        '<time datetime="2026-12-04T13:00:32">December 4, 2026</time>'
        '<h1>Revolution Medicines Announces Availability</h1></header>'
        '<div class="single-news-body">' + 'Release body. ' * 30 + '</div></article>')


def test_original_overrides_generic_banner():
    result = article_details(URL,BANNER + CARD)
    assert result['title'] == 'Revolution Medicines Announces Availability'
    assert result['published_date'] == '2026-12-04'
    assert result['body_confirmed']


def test_shell_duplicate_and_date_conflict():
    for page in ('', CARD * 2, CARD.replace('December 4','December 5'),
                 CARD.replace('single-news-body','footer'), CARD.replace('2026-12-04','invalid')):
        assert not article_details(URL,BANNER + page)['body_confirmed']
