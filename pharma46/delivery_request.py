"""Owner-only deterministic Pharma46 fallback; never use the collection issue."""
import json
import os
from datetime import datetime, timedelta
from pathlib import Path

from .delivery import JST, fallback_window, send_report
from .deadline import build_report, load_independent_audit
from .engine import ORDER

REPO = "seijiwa/pharma-press-monitor"
ISSUE = 48
OWNER = "seijiwa"


def authorize(event, now):
    if now.tzinfo is None or now.utcoffset() is None:
        return None
    now = now.astimezone(JST)
    issue = event.get("issue", {})
    comment = event.get("comment", {})
    if (event.get("action") != "created" or event.get("repository", {}).get("full_name") != REPO
            or issue.get("number") != ISSUE or "pull_request" in issue
            or comment.get("user", {}).get("login") != OWNER
            or comment.get("author_association") != "OWNER"):
        return None
    try:
        created = datetime.fromisoformat(comment["created_at"].replace("Z", "+00:00"))
        if created.tzinfo is None or created.utcoffset() is None:
            return None
        created = created.astimezone(JST)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    day = now.date().isoformat()
    if created.date() != now.date() or not timedelta(0) <= now-created <= timedelta(minutes=10):
        return None
    if comment.get("body") == "/pharma46-delivery-probe "+day:
        return "probe"
    if (comment.get("body") == "/pharma46-deliver "+day and fallback_window(day, created)
            and fallback_window(day, now)):
        return "deliver"
    return None


def execute(event, now, *, data_dir=Path("data"), registry_path=Path("pharma46/sources.json"),
            clock=lambda: datetime.now(JST), sender=send_report):
    mode = authorize(event, now)
    if not mode:
        return {"status": "REJECTED"}
    day = now.astimezone(JST).date()
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    subject, body, summary = build_report(data_dir, registry, now)
    # Require the actual fixed order and one status row for each company before transport.
    rows = [line.split("|")[1] for line in body.splitlines()
            if line.startswith("|") and line.split("|")[1] in ORDER]
    if rows != ORDER:
        raise ValueError("Fixed report rows missing, duplicated or out of order")
    started, entries = load_independent_audit(data_dir, registry, day, now)
    run_id = None
    if started:
        record = json.loads((data_dir / f"pharma_monitor_{day.isoformat()}_audit.json").read_text(encoding="utf-8"))
        value = str(record.get("run_id", ""))
        if value.isdigit():
            run_id = value
    body = body.replace("\n\n", "\n\n当日独立監査run ID: "+(run_id or "未確認")+"\n\n", 1)
    if mode == "probe":
        return {"status": "PROBE_NO_MAIL", "rows": len(rows), "run_id": run_id, "summary": summary}
    if authorize(event, clock()) != "deliver":
        return {"status": "WINDOW_EXPIRED"}
    return sender(subject, body, day.isoformat(), fallback=True)


def main():
    if (os.getenv("GITHUB_EVENT_NAME") != "issue_comment" or os.getenv("GITHUB_REF") != "refs/heads/main"
            or os.getenv("PHARMA46_REQUEST_ENABLED") != "true"):
        raise RuntimeError("Not an enabled main owner-comment delivery event")
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as stream:
        event = json.load(stream)
    outcome = execute(event, datetime.now(JST))
    print(json.dumps(outcome, ensure_ascii=False))
    return 0 if outcome["status"] in ("PROBE_NO_MAIL", "SMTP_ACCEPTED", "ALREADY_SENT_IMAP",
                                      "NOT_SENT_ALREADY_RESERVED", "RESERVED_ALREADY_SENT_IMAP") else 2


if __name__ == "__main__":
    raise SystemExit(main())
