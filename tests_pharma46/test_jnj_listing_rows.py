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


def test_financial_category_is_not_a_headline():
    assert listing_entries(URL, card('financial', 'Financial press releases', 'December 8, 2026')) == []


def test_budget_only_for_jnj_archive():
    from pharma46.engine import original_budget
    assert original_budget('JNJ', URL) == 30
    assert original_budget('JNJ', URL + '/financial') == 15
    assert original_budget('BMY', URL) == 15
    assert original_budget('JNJ', 'https://example.org/media-center/press-releases') == 15
