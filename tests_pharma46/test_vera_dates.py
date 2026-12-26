"""VERA regressions based on the NIR archive captured in run 51477225270."""
import unittest
from pharma46.extract import listing_entries

VERA = 'https://ir.veratx.com/news-events/press-releases'
ORUKA = 'https://ir.orukatx.com/news-events/press-releases'
PREFIX = '/news-releases/news-release-details/'


def card(slug='review', stamp='Dec 23, 2026', *, title=None, href=None):
    date = f'<div class="nir-widget--news--date-time">{stamp}</div>' if stamp is not None else ''
    href = href if href is not None else PREFIX + slug
    title = title if title is not None else 'Issuer announces clinical regulatory milestone'
    return f'''<article class="nir-widget-article">
      {date}<div class="nir-widget--news--headline"><a href="{href}">{title}</a></div>
      <div class="nir-widget--news--teaser">PDUFA target action date May 3, 2027.</div>
    </article>'''


class VeraDates(unittest.TestCase):
    def test_publication_not_pdufa_or_conference_date(self):
        html = card() + card('conference', 'Dec 22, 2026',
                            title='Issuer participates in conference January 11, 2027')
        rows = listing_entries(VERA, html, preserve_order=True)
        self.assertEqual([r['listing_date'] for r in rows], ['2026-12-23', '2026-12-22'])
        self.assertEqual([r['url'] for r in rows], [VERA.split('/news-events')[0]+PREFIX+slug
                                                   for slug in ('review','conference')])

    def test_query_and_trailing_slash(self):
        self.assertEqual(listing_entries(VERA+'/?page=1',card())[0]['listing_date'],'2026-12-23')

    def test_missing_date_never_falls_back(self):
        self.assertEqual(listing_entries(VERA,card(stamp=None)),[])

    def test_duplicate_date_fields(self):
        html = card().replace('</article>', '<div class="nir-widget--news--date-time">Dec 22, 2026</div></article>')
        self.assertEqual(listing_entries(VERA,html),[])

    def test_multiple_dates_in_one_field(self):
        self.assertEqual(listing_entries(VERA,card(stamp='Dec 23, 2026 May 3, 2027')),[])

    def test_invalid_date(self):
        self.assertEqual(listing_entries(VERA,card(stamp='Feb 30, 2026')),[])

    def test_conflicting_date_metadata(self):
        html = card().replace('class="nir-widget--news--date-time"','class="nir-widget--news--date-time" datetime="2027-05-03"')
        self.assertEqual(listing_entries(VERA,html),[])

    def test_ambiguous_machine_date(self):
        html = card().replace('class="nir-widget--news--date-time"','class="nir-widget--news--date-time" datetime="2026-12-23 2027-05-03"')
        self.assertEqual(listing_entries(VERA,html),[])

    def test_tracking_alias_rejected(self):
        self.assertEqual(listing_entries(VERA,card()+card(href=PREFIX+'review?utm_source=archive')),[])

    def test_duplicate_headline_rejected(self):
        html = card().replace('</article>', '<div class="nir-widget--news--headline"><a href="'+PREFIX+'other">Another title</a></div></article>')
        self.assertEqual(listing_entries(VERA,html),[])

    def test_offsite_link_rejected(self):
        self.assertEqual(listing_entries(VERA,card(href='https://example.org'+PREFIX+'review')),[])

    def test_duplicate_urls_rejected(self):
        self.assertEqual(listing_entries(VERA,card()+card()),[])

    def test_bad_row_rejects_whole_listing(self):
        self.assertEqual(listing_entries(VERA,card()+card('second',stamp=None)),[])

    def test_real_future_publication_not_rewritten(self):
        # Future-publication exclusion belongs to the engine, not date extraction.
        self.assertEqual(listing_entries(VERA,card(stamp='May 3, 2027'))[0]['listing_date'],'2027-05-03')

    def test_oruka_still_works(self):
        self.assertEqual(listing_entries(ORUKA,card())[0]['listing_date'],'2026-12-23')


if __name__ == '__main__':
    unittest.main()
