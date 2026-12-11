import copy
import hashlib
import io
import json
import warnings
import zipfile
from datetime import date

import pytest

from pharma46.artifact_handoff import REPO_ID, decode_artifact, find_artifact, stamp

ORDER = 'LLY,ABBV,AMGN,BIIB,BMY,GILD,JNJ,MRK,PFE,REGN,AZN,GSK,NOVN,NOVOB,ROP,SAN,GALD,LONN,VRTX,JAZZ,ALKS,SRPT,VKTX,VERA,CAPR,KURA,SMMT,ZEAL,SUPN,ALMS,HRMY,HIMS,RVMD,SRRK,ORKA,ERAS,CGEM,IMNM,GPCR,ALVO,DNLI,6990 HK,9926 HK,1801 HK,2269 HK,207940 KS'.split(',')
DAY = date(2026, 12, 12)
NOW = stamp('2026-12-12T05:12:00+09:00')
START = '2026-12-12T04:21:05+09:00'
END = '2026-12-12T04:22:41+09:00'
RAW = b'official listing fixture'
HASH = hashlib.sha256(RAW).hexdigest()
PATH = 'data/evidence/2026-12-12/LLY/list.raw'


def example():
    run = dict(id=123, repository={'id': REPO_ID}, head_repository={'id': REPO_ID},
               head_branch='main', head_sha='a'*40, created_at='2026-12-11T19:20:31Z',
               event='workflow_dispatch', path='.github/workflows/pharma46.yml', run_attempt=1)
    meta = dict(id=456, name='pharma46-evidence-123', expired=False, created_at='2026-12-11T19:22:43Z',
                workflow_run=dict(id=123, repository_id=REPO_ID, head_repository_id=REPO_ID,
                                  head_branch='main', head_sha='a'*40))
    jobs = [dict(name='monitor', steps=[dict(name=n, conclusion='success') for n in
            ('Collect all 46 directly (no mail)', 'Upload full raw HTML evidence and reports')])]
    rows = [dict(ticker=t, audit_date_jst=DAY.isoformat(), status='未確認', homepage_visit_status='失敗',
                 attempt_start_jst=START, attempt_end_jst=END,
                 comparison_period=dict(start_jst='2026-12-11T04:00:00+09:00', end_jst=START),
                 index_attempts=[], primary_releases=[]) for t in ORDER]
    receipt = dict(snapshot_path=PATH, sha256=HASH, http_status=200, fetched_jst=END)
    rows[0].update(status='なし', homepage_visit_status='成功', pagination_complete=True,
                   listing_page_urls_checked=['https://issuer.example/news'], latest_publication_date='2026-12-10',
                   oldest_publication_date='2026-12-01', new_success_jst=START, stale_cache_status=None,
                   tool_evidence_ref=HASH, index_attempts=[dict(page_receipts=[receipt])])
    audit = dict(audit_date_jst=DAY.isoformat(), run_id='123', source_scope='pharma46-independent',
                 is_live_direct_http=True, qa_code_executed=True, qa_errors=[], qa_pass=False,
                 start_jst=START, completed_jst=END, expected_tickers=ORDER[:], entries=rows,
                 summary=dict(total=46, direct_attempts=46, period_verified=1, unconfirmed=45,
                              primary_originals=0, qa_errors=0))
    return audit, meta, run, jobs


def pack(audit, meta, raw=RAW, duplicate=False, traversal=False, rows=ORDER):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('pharma_monitor_2026-12-12_audit.json', json.dumps(audit))
        z.writestr('pharma_monitor_2026-12-12_report.md', '\n'.join('|'+t+'|x|' for t in rows))
        z.writestr(PATH.removeprefix('data/'), raw)
        if duplicate:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore')
                z.writestr(PATH.removeprefix('data/'), raw)
        if traversal:
            z.writestr('../unsafe', 'bad')
    blob = buf.getvalue()
    meta.update(size_in_bytes=len(blob), digest='sha256:'+hashlib.sha256(blob).hexdigest())
    return blob


def test_valid_partial_preserved():
    a,m,r,j = example()
    got, proof = decode_artifact(pack(a,m),m,r,j,DAY,NOW,ORDER)
    assert got['summary']['period_verified'] == 1
    assert got['summary']['unconfirmed'] == 45 and not got['qa_pass']
    assert proof['receipt_files_verified'] == 1


@pytest.mark.parametrize('fault', ['wrong_repo','wrong_workflow','wrong_scope','wrong_run','future','stale',
                                  'duplicate_order','failed_collect','failed_upload','digest','raw_digest',
                                  'duplicate_zip','traversal','wrong_report_order','summary','no_proof',
                                  'expired','wrong_artifact_run'])
def test_fail_closed(fault):
    a,m,r,j = example()
    if fault == 'wrong_repo': r['head_repository']['id']=1
    if fault == 'wrong_workflow': r['path']='.github/workflows/monitor.yml'
    if fault == 'wrong_scope': a['source_scope']='legacy71'
    if fault == 'wrong_run': a['run_id']='999'
    if fault == 'future': a['completed_jst']='2026-12-12T06:00:00+09:00'
    if fault == 'stale': a['audit_date_jst']='2026-12-11'
    if fault == 'duplicate_order': a['entries'][1]['ticker']=ORDER[0]
    if fault == 'failed_collect': j[0]['steps'][0]['conclusion']='failure'
    if fault == 'failed_upload': j[0]['steps'][1]['conclusion']='failure'
    if fault == 'summary': a['summary']['period_verified']=46
    if fault == 'no_proof': a['entries'][0]['tool_evidence_ref']='0'*64
    if fault == 'expired': m['expired']=True
    if fault == 'wrong_artifact_run': m['workflow_run']['id']=999
    blob=pack(a,m,raw=b'corrupted' if fault=='raw_digest' else RAW,duplicate=fault=='duplicate_zip',
              traversal=fault=='traversal',rows=ORDER[::-1] if fault=='wrong_report_order' else ORDER)
    if fault=='digest': m['digest']='sha256:'+'0'*64
    with pytest.raises(ValueError): decode_artifact(blob,m,r,j,DAY,NOW,ORDER)


class FakeAPI:
    def __init__(self, duplicate=False):
        a,self.meta,self.run,self.jobs=example()
        self.blob=pack(a,self.meta)
        self.duplicate=duplicate
    def read(self,path,*args,**kwargs):
        if path.startswith('actions/workflows/'):return {'total_count':1,'workflow_runs':[self.run]}
        if '/jobs?' in path:return {'total_count':1,'jobs':self.jobs}
        if path.endswith('/artifacts?per_page=100'):
            return {'total_count':2 if self.duplicate else 1,'artifacts':[self.meta]*(2 if self.duplicate else 1)}
        if path.endswith('/zip'):return self.blob
        raise AssertionError(path)


def test_discovery_without_main():
    got, status=find_artifact(DAY,NOW,ORDER,FakeAPI())
    assert status=='validated artifact' and got[0]['summary']['period_verified']==1


def test_ambiguous_artifacts_rejected():
    got,status=find_artifact(DAY,NOW,ORDER,FakeAPI(duplicate=True))
    assert got is None and 'ValueError' in status


def test_api_error_degrades_without_raising():
    class Bad:
        def read(self,*args,**kwargs):raise RuntimeError('unavailable')
    got,status=find_artifact(DAY,NOW,ORDER,Bad())
    assert got is None and 'RuntimeError' in status


def test_deadline_uses_artifact_without_main(tmp_path):
    from pharma46.deadline import build_report
    registry = {'companies': [{'ticker': t} for t in ORDER]}
    client = FakeAPI()
    a, m, r, j = example()
    for row in a['entries']:
        row.setdefault('stale_cache_status', None)
        row.setdefault('tool_evidence_ref', None)
        row.setdefault('pagination_complete', False)
        row.setdefault('reason', 'fixture')
    client.meta, client.run, client.jobs = m, r, j
    client.blob = pack(a,m)
    before = build_report(tmp_path, registry, NOW)
    assert before[2]['period_verified'] == 0
    def lookup(day, now, order):
        return find_artifact(day, now, order, client)
    _, body, summary = build_report(tmp_path, registry, NOW, artifact_lookup=lookup)
    assert summary['period_verified'] == 1 and summary['unconfirmed'] == 45
    assert '独立run 123 の成果物 456' in body
    assert 'mainへの保存・基準更新は行っていません' in body
    assert [line.split('|')[1] for line in body.splitlines()
            if line.startswith('|') and line.split('|')[1] in ORDER] == ORDER
    assert not list(tmp_path.iterdir())
