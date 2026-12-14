"""Regression fixtures derived from the observed issuer DOM field structure.

No raw issuer HTML is redistributed. The independent archive replay is recorded
in the maintenance ledger; these reduced fixtures only test the parser.
"""
import pytest

from pharma46.extract import article_details
from pharma46.engine import title_matches

BMY = 'https://news.bms.com/news/corporate-financial/2026/example/default.aspx'
PFE = 'https://www.pfizer.com/news/press-release/press-release-detail/example'
TITLE = 'Company announces material clinical development'
BODY = 'The issuer describes results from a clinical trial and its regulatory plans. ' * 5


def bmy(date='December 10, 2026', title=TITLE, body=BODY):
    return (f'<html><head><title>News</title></head><body><h1>Corporate news details</h1>'
            f'<div class="module_date-text">{date}</div>'
            f'<div class="module-news-details"><h2 class="module-details_title">{title}</h2>'
            f'<div class="module_body">{body} February 01, 2027</div></div></body></html>')


def pfe(date='Tuesday, December 08, 2026 - 10:00am | 4 min read', title=TITLE, body=BODY):
    return (f'<html><head><meta property="og:title" content="Article"></head><body>'
            f'<h1>Article</h1><div class="article-title">{title}</div>'
            f'<div class="article-date">{date}</div><div class="article-body copy-clipboard">{body}</div>'
            f'<div class="article-body social-share-primary-icon">Share</div></body></html>')


@pytest.mark.parametrize('url,markup,expected', [(BMY,bmy(),'2026-12-10'), (PFE,pfe(),'2026-12-08')])
def test_observed_fields_override_generic_page_metadata(url, markup, expected):
    d = article_details(url, markup)
    assert d['body_confirmed'] and d['published_date'] == expected
    assert d['title'] == TITLE and title_matches(TITLE, d['title'])
    assert 'Share' not in d['body']


@pytest.mark.parametrize('url,markup', [
    (BMY,bmy(date='')),
    (BMY,bmy(date='Not available')),
    (BMY,bmy(date='December 10, 2026 and February 01, 2027')),
    (BMY,bmy(body='')),
    (PFE,pfe(title='Article')),
    (PFE,pfe(date='December 08, 2026 and December 09, 2026')),
    (PFE,pfe(body='Short')),
    (PFE,pfe().replace('article-title','unrelated-title')),
    (PFE,pfe().replace('copy-clipboard','social-share-primary-icon')),
    (BMY,bmy().replace('</body>','<div class="module_date-text">December 11, 2026</div></body>')),
    (PFE,pfe().replace('</body>','<div class="article-title">Unrelated headline</div></body>')),
])
def test_incomplete_or_ambiguous_release_fails_closed(url, markup):
    assert not article_details(url, markup)['body_confirmed']


@pytest.mark.parametrize('url', [
    'https://www.pfizer.com/news',
    'https://pfizer.com.example.org/news/press-release/press-release-detail/example',
    'https://news.bms.com/news/default.aspx',
    'https://news.bms.com.example.org/news/corporate-financial/2026/example/default.aspx',
    'https://example.org/news/press-release/press-release-detail/example',
])
def test_issuer_route_does_not_apply_to_other_hosts_or_listing_paths(url):
    from bs4 import BeautifulSoup
    from pharma46.extract import issuer_original_fields
    assert issuer_original_fields(url, BeautifulSoup(pfe(), 'html.parser')) is None
