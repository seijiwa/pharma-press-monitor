"""KURA independent press panel and unrelated News & Perspectives controls."""
import unittest
from pharma46.extract import page_has_unresolved_load_more, listing_entries

URL='https://kuraoncology.com/newsroom/'
IR='https://ir.kuraoncology.com/'
WORDS='Issuer announces an important clinical update'


def card(i):
    return f'''<div class="pr_post_listing"><a href="{IR}news-releases/news-release-details/item-{i}">
      <span class="pr_post_date">12-{17-i}-2026</span><span class="pr_post_title">{WORDS} {i}</span>
      </a></div>'''


def page(press_extra='', perspectives_extra='', cards=None, view=IR+'press-releases'):
    if cards is None:cards=''.join(card(i) for i in range(3))
    return f'''<main><section id="press-releases">{cards}<a href="{view}">VIEW ALL</a>{press_extra}</section>
      <section id="news-perspectives"><div id="load-more"><a href="" aria-label="Load More">Load More</a></div>
      {perspectives_extra}</section></main>'''


class KuraPagination(unittest.TestCase):
    def unresolved(self, html, boundary=True, url=URL):
        return page_has_unresolved_load_more(html,url,boundary)

    def test_unrelated_control_after_boundary(self):
        html=page()
        self.assertEqual(len(listing_entries(URL,html,preserve_order=True)),3)
        self.assertFalse(self.unresolved(html))

    def test_no_boundary(self):
        self.assertTrue(self.unresolved(page(),False))

    def test_actual_press_control(self):
        self.assertTrue(self.unresolved(page(press_extra='<button>Load More</button>')))

    def test_second_control(self):
        self.assertTrue(self.unresolved(page(perspectives_extra='<button>Load More</button>')))

    def test_wrong_archive(self):
        self.assertTrue(self.unresolved(page(view='https://example.org/press-releases')))

    def test_missing_card(self):
        self.assertTrue(self.unresolved(page(cards=card(0)+card(1))))

    def test_missing_date(self):
        self.assertTrue(self.unresolved(page(cards=card(0)+card(1)+card(2).replace('pr_post_date','undated'))))

    def test_duplicate_card(self):
        self.assertTrue(self.unresolved(page(cards=card(0)+card(1)+card(0))))

    def test_duplicate_control_id(self):
        self.assertTrue(self.unresolved(page(press_extra='<div id="load-more">Load More</div>')))

    def test_unrelated_host(self):
        self.assertTrue(self.unresolved(page(),url='https://example.org/newsroom/'))

    def test_ambiguous_panel_structure(self):
        html=page().replace('</section></main>','</section><section id="press-releases"></section></main>')
        self.assertTrue(self.unresolved(html))

    def test_control_with_other_content(self):
        html=page().replace('>Load More</a>','>Load More</a><a href="/news/other">Other item</a>')
        self.assertTrue(self.unresolved(html))


if __name__=='__main__':
    unittest.main()
