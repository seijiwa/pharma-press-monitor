"""Request the existing collector only; do not send mail or change monitoring data."""
import json
import os
from datetime import datetime, time, timedelta, timezone
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")
REPO = "seijiwa/pharma-press-monitor"
WORKFLOW = "pharma46.yml"
ISSUE = 32
OWNER = "seijiwa"
OPEN = time(4, 10)
CLOSE = time(4, 30)

def iso(s):
    x = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if x.tzinfo is None:
        raise ValueError("Unzoned timestamp")
    return x.astimezone(JST)

def authorization(event, now):
    issue = event.get("issue", {})
    comment = event.get("comment", {})
    if (event.get("action") != "created" or issue.get("number") != ISSUE
            or "pull_request" in issue
            or event.get("repository", {}).get("full_name") != REPO
            or comment.get("user", {}).get("login") != OWNER
            or comment.get("author_association") != "OWNER"):
        return None
    created = iso(comment["created_at"])
    now = now.astimezone(JST)
    if created.date() != now.date() or not timedelta(0) <= now-created <= timedelta(minutes=10):
        return None
    day = now.date().isoformat()
    if comment.get("body") == "/pharma46-probe " + day:
        return "probe"
    if (comment.get("body") == "/pharma46-collect " + day
            and OPEN <= created.time() <= CLOSE and OPEN <= now.time() <= CLOSE):
        return "collect"
    return None

def api(path, method="GET", payload=None, missing_ok=False, raw=False):
    token = os.environ["GH_TOKEN"]
    req = Request("https://api.github.com/repos/" + REPO + "/" + path,
                  method=method, data=json.dumps(payload).encode() if payload is not None else None,
                  headers={"Authorization":"Bearer " + token,
                           "Accept":"application/vnd.github.raw+json" if raw else "application/vnd.github+json",
                           "X-GitHub-Api-Version":"2022-11-28",
                           "User-Agent":"pharma46-independent-wakeup",
                           "Content-Type":"application/json"})
    try:
        with urlopen(req, timeout=20) as response:
            body = response.read()
            return json.loads(body) if body else None
    except HTTPError as exc:
        if missing_ok and exc.code == 404:
            return None
        raise RuntimeError("GitHub API request failed: HTTP " + str(exc.code)) from None

def has_usable_audit(audit, now):
    if audit is None:
        return False
    if not isinstance(audit, dict):
        raise ValueError("Unexpected audit response")
    # Use actual independent current-date results, never 71-company data.
    if audit.get("audit_date_jst") != now.date().isoformat():
        return False
    if audit.get("source_scope") != "pharma46-independent" or audit.get("is_live_direct_http") is not True:
        return False
    if audit.get("qa_errors") != []:
        return False
    entries = audit.get("entries", [])
    expected = ["LLY","ABBV","AMGN","BIIB","BMY","GILD","JNJ","MRK","PFE","REGN","AZN","GSK","NOVN","NOVOB","ROP","SAN","GALD","LONN","VRTX","JAZZ","ALKS","SRPT","VKTX","VERA","CAPR","KURA","SMMT","ZEAL","SUPN","ALMS","HRMY","HIMS","RVMD","SRRK","ORKA","ERAS","CGEM","IMNM","GPCR","ALVO","DNLI","6990 HK","9926 HK","1801 HK","2269 HK","207940 KS"]
    if audit.get("expected_tickers") != expected or [r.get("ticker") for r in entries] != expected:
        return False
    start, end = iso(audit["start_jst"]), iso(audit["completed_jst"])
    if not (start.date() == now.date() and start <= end <= now):
        return False
    s = audit.get("summary", {})
    # Do not equate a partial audit with full coverage. Avoid another
    # wake-up only if a substantive independent audit already exists.
    return (s.get("total") == 46 and s.get("direct_attempts") == 46
            and (s.get("period_verified", 0) > 0 or s.get("primary_originals", 0) > 0))

def check_runs(data, now):
    if not isinstance(data, dict) or not isinstance(data.get("workflow_runs"), list):
        raise ValueError("Malformed workflow listing")
    rows = data["workflow_runs"]
    if not isinstance(data.get("total_count"), int) or data["total_count"] > len(rows):
        raise ValueError("Workflow listing incomplete")
    for r in rows:
        if r.get("head_branch") != "main" or r.get("event") not in ("schedule", "workflow_dispatch", "push"):
            continue
        created = iso(r["created_at"])
        if created.date() != now.date() or created > now:
            raise ValueError("Inconsistent workflow time")
        if r.get("status") != "completed":
            return "active-main-collector"
        if r.get("event") == "workflow_dispatch" and OPEN <= created.time() <= CLOSE:
            return "already-dispatched-in-wakeup-window"
    return None

def evaluate(now, api_call=api):
    day = now.date().isoformat()
    midnight = datetime.combine(now.date(), time(), JST).astimezone(timezone.utc)
    since = midnight.isoformat().replace("+00:00", "Z")
    audit = api_call("contents/data/pharma_monitor_" + day + "_audit.json?ref=main",
                     missing_ok=True, raw=True)
    if has_usable_audit(audit, now):
        return "independent-audit-already-present"
    query = urlencode({"branch":"main", "created":">=" + since, "per_page":100})
    runs = api_call("actions/workflows/" + WORKFLOW + "/runs?" + query)
    return check_runs(runs, now) or "dispatch-needed"

def main():
    if os.environ.get("GITHUB_EVENT_NAME") != "issue_comment" or os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise RuntimeError("Only main issue comments are permitted")
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as stream:
        event = json.load(stream)
    now = datetime.now(JST)
    mode = authorization(event, now)
    if not mode:
        print("Rejected: not a current authorized wake-up")
        return 0
    state = evaluate(now)
    print("mode=" + mode + "; state=" + state + "; checked_jst=" + now.isoformat())
    if mode != "collect" or state != "dispatch-needed":
        return 0
    # Recheck wall clock and the event before the one dispatch.
    if authorization(event, datetime.now(JST)) != "collect":
        print("Window expired; no dispatch")
        return 0
    api("actions/workflows/" + WORKFLOW + "/dispatches", method="POST",
        payload={"ref":"main", "inputs":{"protected_save":True}})
    print("Dispatch accepted; verify a new run ID and persisted audit separately")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
