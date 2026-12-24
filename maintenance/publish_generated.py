"""Submit a collector's generated snapshot through the protected main branch."""
import argparse
import json
import os
import re
import subprocess
import time

ALLOWED = {
    "legacy71": re.compile(
        r"(?:data/(?:events|state|status)\.json|docs/(?:feed\.xml|index\.html|status\.json"
        r"|feeds/[A-Za-z0-9_-]+\.xml))"
    ),
    "pharma46": re.compile(
        r"data/(?:pharma46_morning/[0-9]{4}-[0-9]{2}-[0-9]{2}/[1-9][0-9]*-(?:legacy|[1-9][0-9]*)/"
        r"(?:audit\.json|report\.md|manifest\.json)|pharma46_state\.json|pharma_monitor_[0-9]{4}-[0-9]{2}-[0-9]{2}_"
        r"(?:audit\.json|report\.md|batch_[ABC]\.json))"
    ),
}
APP_ID = 5973304
CONTEXT = "Maintenance ledger gate"
PROVENANCE = "Generated snapshot provenance"


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def api(path, method="GET", *fields):
    args = ["gh", "api", "--method", method, f"repos/{os.environ['GITHUB_REPOSITORY']}/{path}"]
    for field in fields:
        args += ["-f", field]
    return json.loads(subprocess.check_output(args, text=True) or "null")


def validate_snapshot(kind, parent, candidate):
    entries = git("diff", "--raw", "--no-abbrev", "-z", "--no-renames", parent, candidate).split("\0")
    if entries == [""]:
        raise ValueError("No generated changes to publish")
    pairs = {}
    for header, path in zip(entries[::2], entries[1::2]):
        old_mode, new_mode, *_ = header.removeprefix(":").split()
        if path.startswith("data/pharma46_morning/"):
            if (old_mode,new_mode) != ("000000","100644"):
                raise ValueError("Morning archives are append-only")
            parent_dir,name = path.rsplit("/",1)
            pairs.setdefault(parent_dir,set()).add(name)
        if not ALLOWED[kind].fullmatch(path) or {old_mode, new_mode} - {"000000", "100644"}:
            raise ValueError(f"Outside the {kind} generated files: {path!r}")


    if any(names != {"audit.json","report.md","manifest.json"} for names in pairs.values()):
        raise ValueError("Incomplete morning snapshot")


def main_tip():
    git("fetch", "origin", "refs/heads/main")
    return git("rev-parse", "FETCH_HEAD")


def wait_for_check(head, base):
    for _ in range(36):
        if api("git/ref/heads/main")["object"]["sha"] != base:
            return False
        checks = api(f"commits/{head}/check-runs?check_name=Maintenance%20ledger%20gate")
        for check in checks["check_runs"]:
            if check["name"] == CONTEXT and check["app"]["id"] == APP_ID:
                if check["conclusion"] == "success":
                    return True
                if check["status"] == "completed":
                    raise ValueError(f"Protected gate failed: {check['html_url']}")
        time.sleep(5)
    raise TimeoutError("No trusted gate result within 180 seconds")


def remove_branch(branch):
    try:
        api(f"git/refs/heads/{branch}", "DELETE")
    except subprocess.CalledProcessError:
        print(f"Branch cleanup did not complete for {branch}", flush=True)


def publish(kind, staged, candidate):
    git("fetch", "origin", f"refs/heads/{staged}")
    if git("rev-parse", "FETCH_HEAD") != candidate:
        raise ValueError("Staged ref no longer matches the collector output")
    parents = git("rev-list", "--parents", "-n", "1", candidate).split()
    if len(parents) != 2:
        raise ValueError("Expected exactly one generated commit with one parent")
    parent = parents[1]
    validate_snapshot(kind, parent, candidate)
    for attempt in range(1, 4):
        base = main_tip()
        if git("merge-base", parent, base) != parent:
            raise ValueError("Collector did not start from a revision of main")
        if any(ALLOWED[kind].fullmatch(path) for path in
               git("diff", "--name-only", "-z", "--no-renames", parent, base).split("\0")):
            raise ValueError("A newer snapshot is already on main; retained staged output")
        git("checkout", "--detach", base)
        git("cherry-pick", candidate)
        head = git("rev-parse", "HEAD")
        validate_snapshot(kind, base, head)
        branch = f"{staged.replace('maintenance/staged/', 'maintenance/generated/', 1)}-{attempt}"
        git("push", "origin", f"{head}:refs/heads/{branch}")
        api("check-runs", "POST", f"name={PROVENANCE}", f"head_sha={head}",
            "status=completed", "conclusion=success",
            f"details_url={os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}"
            f"/actions/runs/{os.environ['GITHUB_RUN_ID']}")
        pr = api("pulls", "POST", f"head={branch}", "base=main",
                 f"title=Persist {kind} generated output",
                 f"body=Generated snapshot from Actions run {os.environ['GITHUB_RUN_ID']}.")
        print(pr["html_url"], flush=True)
        number = pr["number"]
        merged = False
        try:
            if not wait_for_check(head, base):
                continue
            try:
                result = api(f"pulls/{number}/merge", "PUT", f"sha={head}", "merge_method=squash")
            except subprocess.CalledProcessError:
                if api(f"pulls/{number}")["merged"]:
                    merged = True
                    return
                if api("git/ref/heads/main")["object"]["sha"] != base:
                    continue
                raise
            merged = result.get("merged") is True
            if not merged:
                raise ValueError("GitHub did not merge the generated snapshot")
            print(f"Saved to main at {result['sha']}", flush=True)
            return
        finally:
            if not merged:
                api(f"pulls/{number}", "PATCH", "state=closed")
            remove_branch(branch)
            if merged:
                remove_branch(staged)
    raise RuntimeError("Main moved during all three attempts; retained staged output")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("kind", choices=ALLOWED)
    parser.add_argument("candidate")
    parser.add_argument("--base", help="Only validate paths and modes against this revision")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", args.candidate):
        parser.error("Invalid candidate commit")
    if args.base:
        if not re.fullmatch(r"[0-9a-f]{40}", args.base):
            parser.error("Invalid base commit")
        validate_snapshot(args.kind, args.base, args.candidate)
        raise SystemExit(0)
    suffix = f"{os.environ['GITHUB_RUN_ID']}-{os.environ['GITHUB_RUN_ATTEMPT']}"
    if not re.fullmatch(r"[0-9]+-[0-9]+", suffix):
        parser.error("Invalid run ID or attempt")
    publish(args.kind, f"maintenance/staged/{args.kind}/{suffix}", args.candidate)
