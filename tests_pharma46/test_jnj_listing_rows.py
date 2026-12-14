import pytest
from pharma46.extract import listing_entries

URL='https://www.jnj.com/media-center/press-releases'

def card(slug, title, published, category='innovative-medicine'):
    return f'''<li class="SearchResultsModule-results-item">
      <bsp-pagepromo class="PagePromoSearch">
        <a class="PagePromo-itemLink" href="{URL}/{slug}"></a>
        <div class="PagePromo-content"><div class="PagePromo-byline">
          <div class="PagePromo-category"><a href="{URL}/{category}">Innovative Medicine</a></div>
          <div class="PagePromo-date">{published}</div></div>
          <h2 class="PagePromo-title"><a href="{URL}/{slug}">{title}</a></h2>
          <div class="PagePromo-ctaLink"><a href="{URL}/{slug}">Read more</a></div>
        </div>
      </bsp-pagepromo>
    </li>'''

def test_jnj_title_card_excludes_category_and_cta():
    first='johnson-johnson-announces-icotyde-icotrokinra-study-met-primary-endpoint'
    second='johnson-johnson-announces-new-manufacturing-investments'
    html='<ul>'+card(first,'Johnson & Johnson Announces ICOTYDE Study Met Primary Endpoint','December 1, 2026')+card(second,'Johnson & Johnson Announces New Manufacturing Investments','November 30, 2026','corporate')+'</ul>'
    rows=listing_entries(URL,html,preserve_order=True)
    assert [r['url'] for r in rows]==[URL+'/'+first,URL+'/'+second]
    assert [r['listing_date'] for r in rows]==['2026-12-01','2026-11-30']

def test_jnj_missing_date_is_unverified():
    html=card('real-release','Actual company release headline','')
    assert listing_entries(URL,html)==[]

def test_jnj_category_in_title_is_not_release():
    html=card('corporate','Corporate press releases and other information','December 1, 2026')
    assert listing_entries(URL,html)==[]

def test_jnj_generic_category_adjacent_to_date_does_not_fallback():
    html='<main><article><time datetime="2026-12-01"></time><a href="'+URL+'/corporate">Corporate company press releases</a></article></main>'
    assert listing_entries(URL,html)==[]


@pytest.mark.parametrize('category',['financial','corporate','innovative-medicine','medical-technologies'])
def test_observed_category_routes_fail_closed(category):
    html=card(category,'Company release-looking category title','December 13, 2026',category)
    assert listing_entries(URL,html)==[]
    genuine=card('johnson-johnson-announces-real-release','Company publishes actual clinical trial results','December 13, 2026',category)
    assert [r['url'] for r in listing_entries(URL,genuine)]==[URL+'/johnson-johnson-announces-real-release']
