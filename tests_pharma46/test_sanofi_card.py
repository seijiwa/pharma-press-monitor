from pharma46.extract import listing_entries

URL = 'https://www.sanofi.com/en/media-room/press-releases'
HEAD = '<div class="MuiTypography-h3">Sanofi issues a new announcement</div>'
CARD = ('<div><div class="MuiTypography-body2">December 18, 2026</div>' + HEAD +
        '<div><div><a href="/en/media-room/press-releases/2026/2026-12-18-06-00-00-3424171">'
        'Read the Press Release</a></div></div></div>')


def test_sanofi_local_title_and_date():
    rows = listing_entries(URL, '<a href="/en/media-room/press-releases/library">Library</a>' + CARD)
    assert len(rows) == 1 and rows[0]['listing_date'] == '2026-12-18'
    assert rows[0]['title'] == 'Sanofi issues a new announcement'


def test_sanofi_ambiguous_inconsistent_or_foreign():
    for bad in (CARD.replace(HEAD, HEAD * 2), CARD.replace(HEAD, ''),
                CARD.replace('18,', '17,'), CARD * 2,
                CARD.replace('href="/', 'href="https://example.org/')):
        assert listing_entries(URL, bad) == []
