"""Independent read-only pairs for the morning deadline, separate from rolling daily output."""
import base64
import gzip
import hashlib
import json
import os
import re
import subprocess
import tempfile
import zlib
from datetime import datetime, time
from pathlib import Path

from .engine import JST, ORDER, validate_report

# Original protected merges for the historical trial. No scoring or retroactive sends.
HISTORY = {
    '2026-12-15': ('b4030b9f9ec026a0a1f26d19b7f123ee4c4a70f1', '49372586129'),
    '2026-12-16': ('7023726ba6123a7146bba837ca23b8defdf449e4', '49626562080'),
    '2026-12-17': ('53d502f2ea411b52405c63bf7ac46fef942ee4e2', '49882528338'),
    '2026-12-18': ('426aafe43ac3fe4848fcee43791f362c3d6fa771', '50136132871'),
    '2026-12-19': ('639ad1b108bafbbd353cee9a6e7f25c61f405563', '50370602241'),
    '2026-12-20': ('f809856ca054a34f5c11a49331b178ce7e9969be', '50528697264'),
    '2026-12-21': ('9b3f1d4fd9dbf7e5ce7719034eac2ffa276d9092', '50668497134'),
    '2026-12-22': ('6448020c3b049ce72cf645d41abb37499817d3da', '50879392636'),
    '2026-12-23': ('d641e5f989ec124d71c4e68d42dacc86e84f3e3e', '51148247536'),
    '2026-12-24': ('40f78061c257954e5ead71d9f108a5b7bf1c5849', '51418479092'),
}
INVALID = (zlib.error, OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError)


def stamp(s):
    d = datetime.fromisoformat(s.replace('Z', '+00:00'))
    if d.utcoffset() is None:
        raise ValueError('Missing audit offset')
    return d.astimezone(JST)


def valid(a, registry, day, latest):
    start, end = stamp(a['start_jst']), stamp(a['completed_jst'])
    return (a['audit_date_jst'] == day.isoformat() and start.date() == day
            and start <= end <= latest and a['expected_tickers'] == ORDER
            and a['source_scope'] == 'pharma46-independent'
            and a['is_live_direct_http'] is True and a['qa_errors'] == []
            and not validate_report(registry, a['entries']))


def checked(raw, report, registry, day, latest):
    a = json.loads(raw)
    if not valid(a, registry, day, min(latest, datetime.combine(day, time(5,30), JST))):
        raise ValueError('Ineligible morning audit')
    entries = a['entries']
    md = report.decode('utf-8')
    rows = [line.split('|')[1:3] for line in md.splitlines() if line.startswith('|')][2:]
    urls = {p['url'] for e in entries for p in e['primary_releases'] if p['original_confirmed']}
    n = sum(e['status'] != '未確認' for e in entries)
    if (not re.fullmatch('[1-9][0-9]*', str(a['run_id'])) or not a['qa_code_executed']
            or a['engine_status'] != 'EXECUTED' or day.isoformat() not in md
            or rows != [[e['ticker'],e['status']] for e in entries]
            or any(e['homepage_visit_status']=='未訪問' for e in entries)
            or any(url not in md for url in urls)
            or a['summary'] != dict(total=46, direct_attempts=46, period_verified=n,
                                    unconfirmed=46-n, primary_originals=len(urls), qa_errors=0)):
        raise ValueError('Morning audit/report mismatch')
    return a


def manifest(raw, report, key, revision):
    return dict(key=key, revision=revision, audit_sha256=hashlib.sha256(raw).hexdigest(),
                report_sha256=hashlib.sha256(report).hexdigest())


def archive(data, registry, day, raw, report, attempt, revision, now):
    a = checked(raw, report, registry, day, now)
    key = f"{a['run_id']}-{attempt}"
    if (not re.fullmatch('[1-9][0-9]*-([1-9][0-9]*|legacy)',key)
            or not re.fullmatch('[a-f0-9]{40}',revision)):
        raise ValueError('Invalid provenance')
    base = data/'evidence'/'morning'/day.isoformat()
    base.mkdir(parents=True,exist_ok=True)
    dest = base/key
    files = {'audit.json':raw, 'report.md':report,
             'manifest.json':(json.dumps(manifest(raw,report,key,revision),sort_keys=True)+'\n').encode()}
    if dest.exists():
        if not all((dest/name).read_bytes()==value for name,value in files.items()):
            raise ValueError('Refusing to replace a morning snapshot')
        return dest
    with tempfile.TemporaryDirectory(dir=base) as work:
        for name,value in files.items():
            (Path(work)/name).write_bytes(value)
        Path(work).rename(dest)
    return dest


def read_pair(folder, registry, day, latest):
    raw = (folder/'audit.json').read_bytes()
    report = (folder/'report.md').read_bytes()
    meta = json.loads((folder/'manifest.json').read_bytes())
    revision = meta['revision']
    if (not re.fullmatch('[a-f0-9]{40}',revision)
            or meta != manifest(raw,report,folder.name,revision)):
        raise ValueError('Morning snapshot integrity failure')
    a = checked(raw, report, registry, day, latest)
    run, attempt = folder.name.split('-')
    if run != str(a['run_id']):
        raise ValueError('Run mismatch')
    if attempt == 'legacy':
        if HISTORY.get(day.isoformat()) != (revision,run):
            raise ValueError('Unexpected historical source')
    elif not re.fullmatch('[1-9][0-9]*',attempt) or str(a['run_attempt'])!=attempt:
        raise ValueError('Attempt mismatch')
    return a


def unpack(value):
    import io
    with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(value,validate=True))) as stream:
        result = stream.read(8_000_001)
    if len(result)>8_000_000:
        raise ValueError('Oversized morning data')
    return result


def from_index(record, registry, day, latest, key):
    meta = record['manifest']
    if 'pair' in record:
        raw,report = map(unpack,record['pair'])
    else:
        rev = record['protected_revision']
        if not re.fullmatch('[a-f0-9]{40}',rev):
            raise ValueError('Unbound historical revision')
        prefix = rev+':data/pharma_monitor_'+day.isoformat()+'_'
        raw,report = (subprocess.check_output(['git','show',prefix+s],stderr=subprocess.DEVNULL)
                      for s in ('audit.json','report.md'))
    if manifest(raw,report,key,meta['revision'])!=meta:
        raise ValueError('Index digest mismatch')
    a = checked(raw,report,registry,day,latest)
    run,attempt=key.split('-')
    if run!=str(a['run_id']) or not re.fullmatch('[a-f0-9]{40}',meta['revision']):
        raise ValueError('Invalid index source')
    if attempt=='legacy':
        if (meta['revision'],run)!=HISTORY.get(day.isoformat()):
            raise ValueError('Invalid historical binding')
    elif not re.fullmatch('[1-9][0-9]*',attempt) or str(a['run_attempt'])!=attempt:
        raise ValueError('Invalid attempt')
    return a


def select(data, registry, day, latest):
    choices = []
    base = data/'evidence'/'morning'/day.isoformat()
    for folder in sorted(base.glob('*')):
        try:
            a = read_pair(folder,registry,day,latest)
            choices.append((stamp(a['completed_jst']),folder.name,a))
        except INVALID as exc:
            print('MORNING_PAIR_EXCLUDED',folder.name,type(exc).__name__)
    try:
        state=json.loads((data/'pharma46_state.json').read_bytes())
        records=state.get('morning_archive',{}).get(day.isoformat(),{})
        for key,record in records.items():
            try:
                a=from_index(record,registry,day,latest,key)
                choices.append((stamp(a['completed_jst']),key,a))
            except INVALID+(EOFError,subprocess.CalledProcessError):
                print('MORNING_INDEX_EXCLUDED',key)
    except INVALID:
        pass
    if choices:
        return max(choices,key=lambda x:x[:2])[2]
    return None


def restore_history(data, registry, now):
    for label,(rev,run) in HISTORY.items():
        day = datetime.fromisoformat(label).date()
        if day >= now.date() and (day != now.date() or now.hour < 6):
            continue
        dest = data/'evidence'/'morning'/label/(run+'-legacy')
        if dest.exists():
            continue
        prefix = rev+':data/pharma_monitor_'+label+'_'
        raw,report = (subprocess.check_output(['git','show',prefix+s]) for s in ('audit.json','report.md'))
        if str(json.loads(raw)['run_id']) != run:
            raise ValueError('Historical run mismatch')
        archive(data,registry,day,raw,report,'legacy',rev,now)


def register(state, dest, day, protected=None):
    items=state.setdefault('morning_archive',{}).setdefault(day.isoformat(),{})
    key=dest.name
    meta=json.loads((dest/'manifest.json').read_bytes())
    if key in items:
        if items[key]['manifest']!=meta:
            raise ValueError('Conflicting morning identity')
        return
    record={'manifest':meta}
    if protected:
        record['protected_revision']=protected
    if not protected or (datetime.now(JST).date()-day).days<=1:
        record['pair']=[base64.b64encode(gzip.compress((dest/n).read_bytes(),mtime=0)).decode()
                        for n in ('audit.json','report.md')]
    items[key]=record


def pin_previous(state, today, revision):
    # This checkout still contains the previous protected files in HEAD.
    for label,records in state.get('morning_archive',{}).items():
        for key,r in records.items():
            if 'protected_revision' not in r:
                prefix=revision+':data/pharma_monitor_'+label+'_'
                try:
                    raw,md=(subprocess.check_output(['git','show',prefix+s],stderr=subprocess.DEVNULL)
                            for s in ('audit.json','report.md'))
                except subprocess.CalledProcessError:
                    continue
                if manifest(raw,md,key,r['manifest']['revision'])==r['manifest']:
                    r['protected_revision']=revision
            if 'protected_revision' in r and (today-datetime.fromisoformat(label).date()).days>1:
                r.pop('pair',None)


def persist(data, registry, audit, audit_path, report_path, state):
    if (os.getenv('GITHUB_REF')!='refs/heads/main'
            or os.getenv('GITHUB_EVENT_NAME') not in ('schedule','push','workflow_dispatch')):
        return
    now = datetime.now(JST)
    day = stamp(audit['start_jst']).date()
    rev = subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()
    pin_previous(state,day,rev)
    if stamp(audit['completed_jst']) <= datetime.combine(day,time(5,30),JST):
        if audit['qa_errors'] or audit['summary']['direct_attempts'] != 46:
            print('MORNING_ARCHIVE_SKIPPED_INVALID_AUDIT')
            return
        dest = archive(data,registry,day,audit_path.read_bytes(),report_path.read_bytes(),
                       audit['run_attempt'],rev,now)
        read_pair(dest,registry,day,now)
        register(state,dest,day)
        print('MORNING_ARCHIVED',dest)
    if now.hour >= 6 and not set(HISTORY).issubset(state.get('morning_archive',{})):
        restore_history(data,registry,now)
        for label,(revision,run) in HISTORY.items():
            dest=data/'evidence'/'morning'/label/(run+'-legacy')
            if dest.exists():
                date=datetime.fromisoformat(label).date()
                read_pair(dest,registry,date,now)
                register(state,dest,date,revision)
        print('MORNING_HISTORY_RESTORED',len(state.get('morning_archive',{})))
