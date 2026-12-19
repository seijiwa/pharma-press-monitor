from pharma46.extract import listing_entries

URL = 'https://www.gsk.com/en-gb/media/press-releases/'
ROW = ('<li class="simple-listing__item"><a class="simple-listing__link" href="/en-gb/media/press-releases/live/">'
       '<time datetime="2026-12-09T14:30:00">09 December 2026</time><h2>Clinical results for GSK</h2></a></li>')


def test_gsk_only_current_tab():
    body = '<ul id="latest-releases">' + ROW + '</ul><ul id="archive">' + ROW.replace('live/', 'archive/') + '</ul>'
    assert listing_entries(URL, body) == [{'url': URL + 'live/', 'title': 'Clinical results for GSK',
                                           'listing_date': '2026-12-09'}]


def test_gsk_incomplete_tabs():
    for row in ('', ROW.replace('datetime=', 'other='), ROW.replace('<h2>', '<h2>extra</h2><h2>')):
        assert not listing_entries(URL, '<ul id="latest-releases">' + row + '</ul>' + ROW)
