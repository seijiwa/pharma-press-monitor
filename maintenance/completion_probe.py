"""Read a workflow_run event and print bounded metadata. No sender or dispatcher."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

JST = timezone(timedelta(hours=9))
REPO = "seijiwa/pharma-press-monitor"
SOURCE = ".github/workflows/pharma46.yml"
NAME = "Pharma46 - dated official news audit (v2.2 staged cutover)"
# Proposed observation times, never send authorization. 06:30 minute is inclusive for 71.
WINDOWS = {"legacy71": (285, 305), "mail46": (320, 345), "mail71": (320, 391)}


def timestamp(raw):
    value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("missing timezone")
    return value.astimezone(JST)


def observe(event, path, now, observer_id, attempt):
    run = event["workflow_run"]
    flow = event["workflow"]
    if not (event["action"] == "completed" and run["status"] == "completed"
            and event["repository"]["full_name"] == run["head_repository"]["full_name"] == REPO
            and run["head_branch"] == "main"
            and type(flow["id"]) is int and flow["id"] > 0 and flow["id"] == run["workflow_id"]
            and flow["path"] == run["path"] == SOURCE
            and flow["name"] == run["name"] == NAME
            and run["event"] in ("schedule", "workflow_dispatch")
            and run["run_attempt"] == attempt == 1
            and type(run["id"]) is int and run["id"] > 0 and observer_id > 0
            and run["id"] != observer_id and path in WINDOWS):
        raise ValueError("untrusted or repeated event")
    created, start, updated = (timestamp(run[k]) for k in
                               ("created_at", "run_started_at", "updated_at"))
    if not (created <= start <= updated <= now and created.date() == now.date()):
        raise ValueError("stale or inconsistent event")
    lo, hi = WINDOWS[path]
    minute = now.hour * 60 + now.minute
    conclusion = run["conclusion"]
    if conclusion not in ("success", "failure", "cancelled", "timed_out", "skipped",
                          "neutral", "action_required", "stale", "startup_failure"):
        raise ValueError("unknown conclusion")
    # updated_at is a proxy only. Confirm actual end via upstream job logs.
    return dict(probe_only=True, path=path, parent_id=run["id"], observer_id=observer_id,
                workflow_id=flow["id"], source=run["event"], attempt=attempt,
                conclusion=conclusion, created_jst=created.isoformat(), start_jst=start.isoformat(),
                updated_jst=updated.isoformat(), observed_jst=now.isoformat(),
                queue_seconds=int((start-created).total_seconds()),
                since_update_seconds=int((now-updated).total_seconds()),
                daily_key=f"{now.date()}-{path}",
                decision=("source_not_successful" if conclusion != "success" else
                          "too_late" if minute >= hi else "early" if minute < lo else "in_window"),
                token_origin="requires_wake_log_correlation")


if __name__ == "__main__":
    if os.environ["GITHUB_EVENT_NAME"] != "workflow_run" or os.environ["GITHUB_REF"] != "refs/heads/main":
        raise SystemExit("expected main completion event")
    payload = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    print(json.dumps(observe(payload, os.environ["PROBE_PATH"], datetime.now(JST),
                             int(os.environ["GITHUB_RUN_ID"]), int(os.environ["GITHUB_RUN_ATTEMPT"]))))
