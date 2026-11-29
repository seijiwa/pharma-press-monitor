"""Observation-only branch fixture. Do not merge into the normal test suite."""
import concurrent.futures
import json

import requests
from bs4 import BeautifulSoup

from pharma46.fetch import UA

URLS = {
    "official_archive": "https://www.lonza.com/news-and-media/news-archive",
    "official_short": "https://www.lonza.com/news",
    "official_advisories": "https://www.lonza.com/media-advisories",
    "eqs_publisher": "https://www.eqs-news.com/company/lonza-group-ag/news/5b71ace0-ea7c-11e8-902f-2c44fd856d8c",
}
MARKERS = {
    "nov12_hr_release": "appoints bertha steinmetz vilela",
    "nov03_acquisition": "agreement to acquire us cdmo network",
    "nov16_advisory": "lonza and cms sign license agreement",
    "issuer_isin": "ch0013841017",
}


def observe(item):
    name, url = item
    try:
        response = requests.get(
            url, timeout=10, headers={"User-Agent": UA, "Cache-Control": "no-cache, no-store", "Pragma": "no-cache"}
        )
    except requests.RequestException as error:
        return {"route": name, "error": type(error).__name__}
    page = " ".join(BeautifulSoup(response.content, "html.parser").stripped_strings).casefold() if response.ok else ""
    return {"route": name, "http": response.status_code, "age": response.headers.get("Age"),
            "markers": {key: match in page for key, match in MARKERS.items()}}


def test_record_lonza_route_observation(capsys):
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(URLS)) as pool:
        observed = list(pool.map(observe, URLS.items()))
    with capsys.disabled():
        print("\nLONZA_ROUTE_OBSERVATION=" + json.dumps(observed, sort_keys=True), flush=True)
    assert len(observed) == len(URLS)
