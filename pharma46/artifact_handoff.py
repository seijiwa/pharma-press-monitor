"""Read-only, digest-checked handoff from independent main collector artifacts."""
import gzip
import hashlib
import io
import json
import os
import re
import time
import zipfile
from datetime import datetime, timezone
from pathlib import PurePosixPath
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

JST = ZoneInfo('Asia/Tokyo')
REPO = 'seijiwa/pharma-press-monitor'
REPO_ID = 1453282040
MAX_ARCHIVE = 32 * 1024 * 1024
MAX_MEMBER = 16 * 1024 * 1024
MAX_RAW = 96 * 1024 * 1024
SHA = re.compile(r'[0-9a-f]{64}')


def stamp(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.utcoffset() is None:
        raise ValueError('unzoned timestamp')
    return result.astimezone(JST)


def check(ok, message):
    if not ok:
        raise ValueError(message)


def verify_run(run, jobs, day, now):
    check(run['repository']['id'] == REPO_ID and run['head_repository']['id'] == REPO_ID,
          'wrong repository')
    check(run['path'] == '.github/workflows/pharma46.yml' and run['head_branch'] == 'main'
          and run['event'] in ('schedule', 'workflow_dispatch', 'push'), 'wrong collector provenance')
    check(stamp(run['created_at']).date() == day and stamp(run['created_at']) <= now,
          'wrong run date')
    monitors = [j for j in jobs if j['name'] == 'monitor']
    check(len(monitors) == 1, 'ambiguous collector job')
    steps = monitors[0]['steps']
    for name in ('Collect all 46 directly (no mail)', 'Upload full raw HTML evidence and reports'):
        check(sum(s['name'] == name and s['conclusion'] == 'success' for s in steps) == 1,
              'collector or upload not successful')


def verify_metadata(meta, run, now):
    link = meta['workflow_run']
    check(meta['name'] == f"pharma46-evidence-{run['id']}" and meta['expired'] is False,
          'wrong or expired artifact')
    check(link['id'] == run['id'] and link['repository_id'] == REPO_ID
          and link['head_repository_id'] == REPO_ID and link['head_branch'] == 'main'
          and link['head_sha'] == run['head_sha'], 'artifact/run mismatch')
    check(stamp(run['created_at']) <= stamp(meta['created_at']) <= now, 'wrong artifact time')
    check(isinstance(meta['id'], int) and 0 < meta['size_in_bytes'] <= MAX_ARCHIVE,
          'artifact size or ID invalid')
    check(re.fullmatch(r'sha256:[0-9a-f]{64}', meta['digest']) is not None, 'missing digest')


def decode_artifact(blob, meta, run, jobs, day, now, order):
    """No filesystem extraction or writes; fail closed on any bad evidence."""
    verify_run(run, jobs, day, now)
    verify_metadata(meta, run, now)
    check(len(blob) == meta['size_in_bytes'] and len(blob) <= MAX_ARCHIVE, 'ZIP size mismatch')
    check('sha256:' + hashlib.sha256(blob).hexdigest() == meta['digest'], 'ZIP digest mismatch')
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        infos = archive.infolist()
        names = [x.filename for x in infos]
        check(len(names) <= 5000 and len(names) == len(set(names)), 'duplicate or excessive ZIP members')
        check(all(not n.startswith('/') and '\\' not in n and '..' not in PurePosixPath(n).parts
                  for n in names), 'unsafe ZIP member')
        def read(name):
            member = archive.getinfo(name)
            check(0 < member.file_size <= MAX_MEMBER and not member.is_dir(), 'invalid ZIP member size')
            return archive.read(member)
        audit_name = f'pharma_monitor_{day.isoformat()}_audit.json'
        report_name = f'pharma_monitor_{day.isoformat()}_report.md'
        audit = json.loads(read(audit_name))
        report = read(report_name).decode('utf-8')
        check(audit['audit_date_jst'] == day.isoformat() and str(audit['run_id']) == str(run['id'])
              and audit['source_scope'] == 'pharma46-independent' and audit['is_live_direct_http'] is True
              and audit['qa_code_executed'] is True and audit['qa_errors'] == [], 'invalid audit provenance/QA')
        started, completed = stamp(audit['start_jst']), stamp(audit['completed_jst'])
        check(stamp(run['created_at']) <= started <= completed <= stamp(meta['created_at']) <= now
              and started.date() == completed.date() == day, 'invalid collection timestamps')
        rows = audit['entries']
        check(audit['expected_tickers'] == order and [e['ticker'] for e in rows] == order
              and len(order) == len(set(order)) == 46, 'invalid fixed order')
        checked = set()
        raw_total = 0
        def receipt(r):
            nonlocal raw_total
            path = r['snapshot_path']
            check(path.startswith(f'data/evidence/{day.isoformat()}/') and SHA.fullmatch(r['sha256'])
                  and r['http_status'] == 200 and started <= stamp(r['fetched_jst']) <= completed,
                  'invalid receipt')
            name = path.removeprefix('data/')
            key = (name, r['sha256'])
            if key not in checked:
                raw = read(name)
                if name.endswith('.gz'):
                    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as gz:
                        raw = gz.read(MAX_MEMBER + 1)
                raw_total += len(raw)
                check(len(raw) <= MAX_MEMBER and raw_total <= MAX_RAW, 'evidence exceeds size limit')
                check(hashlib.sha256(raw).hexdigest() == r['sha256'], 'receipt digest mismatch')
                checked.add(key)
        originals = set()
        verified = 0
        for e in rows:
            check(e['audit_date_jst'] == day.isoformat() and e['status'] in ('あり', 'なし', '未確認'),
                  'invalid row')
            check(e['homepage_visit_status'] != '未訪問' and
                  started <= stamp(e['attempt_start_jst']) <= stamp(e['attempt_end_jst']) <= completed,
                  'invalid attempt')
            interval = e['comparison_period']
            check(stamp(interval['start_jst']) <= stamp(interval['end_jst']) == started, 'invalid interval')
            listings = [r for a in e['index_attempts'] for r in a['page_receipts']]
            for r in listings:
                receipt(r)
            confirmed = [p for p in e['primary_releases'] if p['original_confirmed'] is True]
            for p in confirmed:
                check(p['ticker'] == e['ticker'] and p['url'].startswith('https://'), 'invalid original')
                receipt(p['receipt'])
                originals.add(p['url'])
            if e['status'] != '未確認':
                check(e['pagination_complete'] is True and e['listing_page_urls_checked']
                      and e['latest_publication_date'] and e['oldest_publication_date']
                      and e['new_success_jst'] and not e['stale_cache_status']
                      and e['tool_evidence_ref'] in {r['sha256'] for r in listings}
                      and (e['status'] != 'あり' or confirmed), 'coverage without evidence')
                verified += 1
        expected = dict(total=46, direct_attempts=46, period_verified=verified, unconfirmed=46-verified,
                        primary_originals=len(originals), qa_errors=0)
        check(audit['summary'] == expected and audit['qa_pass'] is (verified == 46), 'summary mismatch')
        report_rows = [l.split('|')[1] for l in report.splitlines() if l.startswith('|') and
                       l.split('|')[1] in order]
        check(report_rows == order, 'report order mismatch')
    return audit, {'run_id': run['id'], 'artifact_id': meta['id'], 'digest': meta['digest'],
                   'receipt_files_verified': len(checked)}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class GitHubReadOnly:
    """Token is sent only to api.github.com, never to the artifact storage host."""
    def __init__(self, token, budget=35):
        self.token = token
        self.until = time.monotonic() + budget
        self.opener = build_opener(NoRedirect())

    def read(self, path, limit=4*1024*1024, archive=False):
        def open_one(url, headers):
            remaining = self.until - time.monotonic()
            check(remaining > 0, 'artifact lookup budget expired')
            return self.opener.open(Request(url, headers=headers), timeout=min(8, remaining))
        url = f'https://api.github.com/repos/{REPO}/{path}'
        headers = {'Authorization': 'Bearer ' + self.token, 'Accept': 'application/vnd.github+json',
                   'X-GitHub-Api-Version': '2022-11-28', 'User-Agent': 'pharma46-artifact-handoff'}
        try:
            response = open_one(url, headers)
        except HTTPError as exc:
            if not archive or exc.code not in (302, 303, 307, 308):
                raise
            target = exc.headers['Location']
            exc.close()
            parsed = urlsplit(target)
            check(parsed.scheme == 'https' and parsed.hostname and not parsed.username and
                  not parsed.password, 'unsafe artifact redirect')
            response = open_one(target, {})
        with response:
            data = response.read(limit + 1)
        check(len(data) <= limit, 'GitHub response exceeds limit')
        return data if archive else json.loads(data)


def find_artifact(day, now, order, client=None):
    """Select newest valid current independent artifact; leave main untouched."""
    if client is None:
        token = os.getenv('GH_TOKEN')
        if not token:
            return None, 'artifact reader token not available'
        client = GitHubReadOnly(token)
    errors = []
    try:
        midnight = datetime.combine(day, datetime.min.time(), JST)
        query = urlencode({'branch': 'main', 'created': '>=' + midnight.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z'), 'per_page': 100})
        result = client.read('actions/workflows/pharma46.yml/runs?' + query)
        runs = result['workflow_runs']
        check(result['total_count'] <= len(runs), 'incomplete run listing')
        candidates = []
        for run in sorted(runs, key=lambda r: r['created_at'], reverse=True)[:3]:
            try:
                rid = int(run['id'])
                attempt = int(run['run_attempt'])
                jobdata = client.read(f'actions/runs/{rid}/attempts/{attempt}/jobs?per_page=100')
                check(jobdata['total_count'] <= len(jobdata['jobs']), 'incomplete job listing')
                verify_run(run, jobdata['jobs'], day, now)
                data = client.read(f'actions/runs/{rid}/artifacts?per_page=100')
                check(data['total_count'] <= len(data['artifacts']), 'incomplete artifact listing')
                matches = [a for a in data['artifacts'] if a['name'] == f'pharma46-evidence-{rid}']
                check(len(matches) == 1, 'missing or ambiguous artifact')
                meta = matches[0]
                verify_metadata(meta, run, now)
                blob = client.read(f"actions/artifacts/{meta['id']}/zip", MAX_ARCHIVE, archive=True)
                candidates.append(decode_artifact(blob, meta, run, jobdata['jobs'], day, now, order))
            except Exception as exc:
                errors.append(f"run {run.get('id')}: {type(exc).__name__}")
        if candidates:
            return max(candidates, key=lambda x: stamp(x[0]['completed_jst'])), 'validated artifact'
        return None, '; '.join(errors) or 'no current independent run'
    except Exception as exc:
        return None, f'artifact lookup failed: {type(exc).__name__}'
