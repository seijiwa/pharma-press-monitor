"""Cloud wake-up for legacy71. No token storage."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import argparse
import csv
import json
import plistlib
import shutil
import subprocess
import sys
import time

JST = timezone(timedelta(hours=9))
ROOT = Path.home() / 'Library' / 'Logs' / 'legacy71'
ENDPOINT = 'repos/seijiwa/pharma-press-monitor/actions/workflows/monitor.yml/'
LABEL = 'local.pharma.legacy71'


def now():
    return datetime.now(JST)


def eligible(stamp, day):
    return stamp.date() == day and 285 <= stamp.hour*60 + stamp.minute < 305


def github(path, post=False, day=None):
    command = ['gh', 'api', '--hostname', 'github.com', ENDPOINT + path]
    payload = None
    if post:
        command += ['--method', 'POST', '--input', '-']
        payload = json.dumps({'ref':'main', 'inputs':{'protected_save':True, 'morning_date':day}})
    raw = subprocess.run(command, input=payload, text=True, capture_output=True,
                         check=True, timeout=20).stdout
    if post:
        return
    rows = json.loads(raw)['workflow_runs']
    if not isinstance(rows, list) or len(rows) >= 100:
        raise ValueError('incomplete listing')
    for row in rows:
        if (type(row['id']) is not int or row['id'] <= 0
                or row['workflow_id'] != 413939042 or not row['status']):
            raise ValueError('unexpected run')
    return rows


def active_run(api):
    path = 'runs?branch=main&per_page=100'
    rows = api(path.replace('per_page=100','per_page=50'))
    if not rows:
        raise ValueError('missing history')
    for item in rows:
        if item['status'] != 'completed':
            return item['id']
    if len(rows) >= 50:
        for state in ('queued','in_progress','pending','waiting','requested'):
            active = api(path + '&status=' + state)
            if active:
                return active[0]['id']
    return None


def saved_status():
    for attempt in range(3):
        try:
            return read_snapshot()
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(2)


def read_snapshot():
    return subprocess.run(
        ['gh','api','--hostname','github.com','-H','Accept: application/vnd.github.raw+json',
         'repos/seijiwa/pharma-press-monitor/contents/docs/status.json?ref=main'],
        capture_output=True, text=True, check=True, timeout=20).stdout


def check(api, clock):
    existing = active_run(api)
    if existing:
        return f'active main run {existing}'
    # A collection can fail health checks after saving, or fail before saving.
    # The validated main snapshot is the evidence for a completed collection.
    raw = saved_status()
    stamp = clock()
    oldest = oldest_check(raw, stamp)
    if oldest >= stamp - timedelta(minutes=20):
        return f'recent main snapshot {oldest.isoformat()}'
    existing = active_run(api)
    return f'active main run {existing}' if existing else None


def wake(root=ROOT, api=github, clock=now, pause=time.sleep):
    start = clock()
    day = start.date()
    if not eligible(start, day):
        raise RuntimeError('outside 04:45-05:04 JST')
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    reservation = root / (day.isoformat() + '.lock')
    try:
        with reservation.open('x') as output:
            output.write(start.isoformat())
    except FileExistsError:
        return 'already reserved; consult first attempt'
    existing = check(api, clock)
    if existing:
        return f'skipped {existing}'
    if not eligible(clock(), day):
        raise RuntimeError('window expired')
    # One POST only. Leave the reservation intact on every ambiguous result.
    api('dispatches', post=True, day=day.isoformat())
    for _ in range(12):
        pause(5)
        stamp = start.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        rows = api('runs?branch=main&per_page=100&event=workflow_dispatch&created=%3E%3D' + stamp)
        if len(rows) == 1:
            return "observed main dispatch " + str(rows[0]['id'])
        if rows:
            raise RuntimeError('ambiguous dispatch IDs')
    raise RuntimeError('run ID unconfirmed')


def agent():
    gh = shutil.which('gh')
    if not gh or datetime.now().astimezone().utcoffset() != timedelta(hours=9):
        raise RuntimeError('requires gh and a Mac set to Japan time')
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    return dict(Label=LABEL + '.watch', ProgramArguments=[sys.executable, '-I', str(Path(__file__).resolve()), '--watch'],
                EnvironmentVariables={'PATH':str(Path(gh).parent)+':/usr/bin:/bin'},
                StartCalendarInterval={'Hour':5,'Minute':10},
                StandardOutPath=str(ROOT/'wake.log'), StandardErrorPath=str(ROOT/'error.log'))


def should_collect(event, requested, stamp, path):
    # Evaluated after workflow-level concurrency is acquired. Read the latest
    # main output, even if this run was enqueued on an earlier revision.
    if requested:
        if event != 'workflow_dispatch' or requested != stamp.date().isoformat() or not eligible(stamp,stamp.date()):
            raise RuntimeError('expired or invalid morning request')
    elif event != 'schedule' or not 285 <= stamp.hour*60 + stamp.minute < 305:
        return True
    try:
        return oldest_check(path.read_text(encoding='utf-8'), stamp) < stamp - timedelta(minutes=20)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        if event != 'schedule':
            raise
        print('::warning::Previous status unavailable or invalid. Continuing native schedule.')
        return True


def oldest_check(raw, stamp):
    rows = json.loads(raw)
    with (Path(__file__).resolve().parents[1]/'companies.csv').open(encoding='utf-8-sig') as f:
        names = {row['Company'] for row in csv.DictReader(f)}
    if (not isinstance(rows,dict) or len(names) != 71 or set(rows) != names
            or any(row['status'] not in ('OK','RSS_ONLY','FAIL') for row in rows.values())):
        raise ValueError('incomplete previous status')
    times = [datetime.fromisoformat(row['checked_at']) for row in rows.values()]
    if any(not t.tzinfo or t > stamp for t in times):
        raise ValueError('invalid publication time')
    return min(times)


def watch(stamp):
    # Read saved main output only. Never dispatch from this check.
    try:
        raw = saved_status()
        oldest = oldest_check(raw, stamp)
        if oldest >= stamp.replace(hour=4,minute=25,second=0,microsecond=0):
            print(stamp.isoformat(), 'saved status observed', oldest.isoformat())
            return True
        message = '71社監視の朝の更新がありません。Actionsを確認してください。'
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, AttributeError):
        message = '71社監視の朝の更新を確認できません。認証とActionsを確認してください。'
    print(stamp.isoformat(), message, file=sys.stderr, flush=True)
    subprocess.run(['/usr/bin/osascript','-e', 'display notification "' + message + '" with title "Pharma71"'],
                   check=True, timeout=10)
    return False


def request_window(stamp, day):
    return stamp.date() == day and 255 <= stamp.hour*60 + stamp.minute < 305


def wait_until(stamp, hour, minute, clock=now, pause=time.sleep):
    target = stamp.replace(hour=hour, minute=minute, second=0, microsecond=0)
    while True:
        current = clock()
        if current.date() != stamp.date():
            raise RuntimeError('date changed')
        remaining = (target-current).total_seconds()
        if remaining <= 0:
            return current
        pause(min(30, remaining))


def timed_launch(stamp):
    wait_until(stamp,4,45)
    return wake()


def deadline():
    start = now()
    if not 255 <= start.hour*60+start.minute < 390:
        raise RuntimeError('deadline task outside expected window')
    stamp = wait_until(start,5,10)
    raw = saved_status()
    oldest = oldest_check(raw,stamp)
    if oldest < stamp.replace(hour=4,minute=25,second=0,microsecond=0):
        raise RuntimeError('Missing morning update for legacy71')
    if all(row['status'] == 'FAIL' for row in json.loads(raw).values()):
        raise RuntimeError('Morning result saved but all 71 sources failed')
    print('Saved all checks since', oldest.isoformat())


def cloud(event, stamp, attempt, listing, launch):
    day = stamp.date()
    command = '/legacy71-wake ' + day.isoformat()
    comment = event['comment']
    issue = event['issue']
    if (attempt != '1' or event['action'] != 'created'
            or event['repository']['full_name'] != 'seijiwa/pharma-press-monitor'
            or issue['number'] != 231 or 'pull_request' in issue
            or comment['user']['login'] != 'seijiwa' or comment['author_association'] != 'OWNER'
            or comment['body'].rstrip() != command or not request_window(stamp, day)):
        raise ValueError('unauthorized or expired request')
    def valid_time(value):
        instant = datetime.fromisoformat(value.replace('Z','+00:00'))
        return instant.tzinfo and instant <= stamp and request_window(instant.astimezone(JST), day)
    if not valid_time(comment['created_at']):
        raise ValueError('invalid request timestamp')
    ids = [row['id'] for row in listing() if row['user']['login'] == 'seijiwa'
           and row['body'].rstrip() == command and valid_time(row['created_at'])]
    if not ids or min(ids) != comment['id']:
        raise ValueError('duplicate or missing command')
    return launch()


def comments():
    raw = subprocess.run(['gh','api','--hostname','github.com','--paginate','--slurp',
        'repos/seijiwa/pharma-press-monitor/issues/231/comments?per_page=100'],
        capture_output=True, text=True, check=True, timeout=40).stdout
    return [row for page in json.loads(raw) for row in page]


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--deadline', action='store_true')
    mode.add_argument('--cloud', action='store_true')
    mode.add_argument('--watch', action='store_true')
    mode.add_argument('--watch-plist', action='store_true')
    mode.add_argument('--probe', action='store_true')
    mode.add_argument('--guard', action='store_true')
    args = parser.parse_args()
    if args.deadline:
        deadline()
    elif args.cloud:
        import os
        event = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text())
        print(cloud(event, now(), os.environ['GITHUB_RUN_ATTEMPT'], comments, lambda: timed_launch(now())))
    elif args.guard:
        import os
        run = should_collect(os.environ['GITHUB_EVENT_NAME'],os.environ['MORNING_DATE'],
                             now(), Path('latest/docs/status.json'))
        print('collect:', run)
        with open(os.environ['GITHUB_OUTPUT'], 'a') as out:
            print('collect=' + str(run).lower(), file=out)
    elif args.watch:
        sys.exit(0 if watch(now()) else 1)
    elif args.watch_plist:
        sys.stdout.buffer.write(plistlib.dumps(agent()))
    elif args.probe:
        print('read-only active/recent run:', check(github, now))
