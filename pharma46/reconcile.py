"""Disjoint evidence: issuer originals, unresolved links and supplemental SEC notices."""
import hashlib
import re
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit, unquote_plus
import requests
from .fetch import UA

US = frozenset('BIIB REGN VRTX KURA SUPN HRMY ERAS CGEM GPCR DNLI'.split())
INDEX = 'https://www.sec.gov/files/company_tickers.json'


def identity(url):
    """Ignore fragments and tracking only. Preserve release IDs and query order."""
    parts = urlsplit(url)
    query = '&'.join(q for q in parts.query.split('&')
                     if not unquote_plus(q.partition('=')[0]).lower().startswith('utm_'))
    return parts._replace(fragment='', query=query).geturl()


def reconcile(entry):
    confirmed = {identity(p['url']) for p in entry['primary_releases'] if p['original_confirmed']}
    candidates = {}
    for item in entry['primary_releases']:
        key = identity(item['url'])
        if key not in confirmed:
            candidates.setdefault(key, item)
    for attempt in entry.get('alternative_attempts', []):
        for row in attempt.get('in_window_candidates', []):
            key = identity(row['url'])
            if key not in confirmed:
                candidates.setdefault(key, dict(url=row['url'], listing_title=row['title'],
                                                listing_date=row['listing_date'], original_confirmed=False))
    entry['unresolved_candidates'] = list(candidates.values())
    if entry['status'] != '未確認' and (candidates or (entry['status'] == 'なし' and confirmed)):
        entry.update(status='未確認', new_success_jst=None, pagination_complete=False,
                     reason='CONFLICTING_OFFICIAL_RELEASE_EVIDENCE', source_classification='UNVERIFIED')


def filings(payload, ticker, cik, start, end):
    if int(payload['cik']) != cik or ticker not in payload['tickers']:
        raise ValueError('issuer mismatch')
    table = payload['filings']['recent']
    fields = ('form', 'accessionNumber', 'acceptanceDateTime')
    if len({len(table[k]) for k in fields}) != 1 or not table['form']:
        raise ValueError('incomplete SEC table')
    rows = {}
    for form, accession, accepted in zip(*(table[k] for k in fields)):
        if form not in ('8-K', '6-K', '8-K/A', '6-K/A'):
            continue
        stamp = datetime.fromisoformat(accepted.replace('Z', '+00:00'))
        if not stamp.tzinfo or not re.fullmatch(r'\d{10}-\d{2}-\d{6}', accession):
            raise ValueError('invalid SEC row')
        if start <= stamp <= end:
            url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{accession}-index.html"
            rows[url] = dict(form=form, accepted=stamp.astimezone(timezone.utc).isoformat(), url=url)
    return list(rows.values())


def observe_sec(entries, now, get=requests.get, budget=25):
    """Best effort only. No new_success_jst, no coverage credit, no private fields."""
    targets = [e for e in entries if e['ticker'] in US and e['status'] == '未確認']
    if not targets:
        return
    stop = time.monotonic() + budget
    def read(url):
        left = stop - time.monotonic()
        if left < 1:
            raise TimeoutError
        time.sleep(0.22)
        r = get(url, timeout=min(4, left), headers={'User-Agent': UA}, allow_redirects=False)
        if r.status_code in (401, 403, 429):
            raise PermissionError(str(r.status_code))
        if r.status_code != 200:
            raise ValueError('HTTP_'+str(r.status_code))
        return r.json(), hashlib.sha256(r.content).hexdigest()
    halt = None
    try:
        directory, digest = read(INDEX)
        if not isinstance(directory, dict):
            raise ValueError
    except Exception as exc:
        halt = 'directory:' + type(exc).__name__ + (str(exc) if isinstance(exc, PermissionError) else '')
    for e in targets:
        attempt = dict(method='SEC_SUPPLEMENT', coverage_credit=False, url=INDEX, filings=[])
        e['alternative_attempts'].append(attempt)
        if halt:
            attempt['error'] = halt
            continue
        try:
            ticker = e['ticker']
            cik, = {int(row['cik_str']) for row in directory.values() if row['ticker'] == ticker}
            url = f'https://data.sec.gov/submissions/CIK{cik:010d}.json'
            attempt.update(url=url, directory_sha256=digest)
            payload, source_hash = read(url)
            start = datetime.fromisoformat(e['comparison_period']['start_jst'])
            attempt.update(source_sha256=source_hash, filings=filings(payload, ticker, cik, start, now))
        except (PermissionError, TimeoutError) as exc:
            halt = type(exc).__name__ + str(exc)
            attempt['error'] = halt
        except Exception as exc:
            attempt['error'] = type(exc).__name__


def append_evidence(lines, results):
    seen = {identity(p['url']) for e in results for p in e['primary_releases'] if p['original_confirmed']}
    unverified, supplemental, unavailable = [], [], []
    for e in results:
        ticker = e['ticker']
        for item in e.get('unresolved_candidates', []):
            key = identity(item['url'])
            if key in seen:
                continue
            seen.add(key)
            title = ' '.join(str(item.get('listing_title') or '').split())
            unverified.append(f"- {ticker} | {item.get('listing_date')} | {title} | {item['url']}")
        for a in e.get('alternative_attempts', []):
            if a.get('method') != 'SEC_SUPPLEMENT':
                continue
            if a.get('error'):
                unavailable.append(ticker+' ('+a['error']+')')
            for row in a['filings']:
                if row['url'] not in seen:
                    seen.add(row['url'])
                    supplemental.append(f"- {ticker} | {row['accepted']} | {row['form']} | {row['url']}")
    if unverified:
        lines.extend(['', '## 公式一覧の候補 (原文未確認・件数対象外)', *unverified])
    if supplemental or unavailable:
        lines.extend(['', '## SEC補足 (期間網羅・原文件数の対象外)', *supplemental])
        if unavailable:
            lines.append('- SEC取得未確認 ' + ', '.join(unavailable))
