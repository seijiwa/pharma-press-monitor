"""Append-only maintenance ledger guard. Standard library only."""
import argparse
import json
import subprocess
import sys
from pathlib import PurePosixPath

LEDGER = "maintenance/ledger.json"
SCOPES = {"legacy71", "unified71", "pharma46", "cross"}

def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()

def generated(path):
    return path.startswith(("data/", "docs/")) and not path.endswith((".py", ".sh", ".yml", ".yaml", ".js", ".ts"))

def nonempty(value):
    return isinstance(value, str) and bool(value.strip())

def validate(old, new, changed, blob):
    errors = []
    if not isinstance(new, dict) or new.get("schema") != 1:
        return ["Invalid ledger schema"]
    rows = new.get("records")
    families = new.get("families")
    if not isinstance(rows, list) or not isinstance(families, list) or not all(nonempty(f) for f in families):
        return ["Invalid records or families"]
    if any(not isinstance(r, dict) for r in rows):
        return ["Invalid record"]
    if old is not None:
        if old.get("schema") != new["schema"] or old.get("families") != families:
            errors.append("Do not alter ledger schema or families")
        prior = old["records"]
        if rows[:len(prior)] != prior:
            errors.append("Existing records are immutable; append only")
        added = rows[len(prior):]
    else:
        prior = []
        added = rows
        if blob != "BOOTSTRAP":
            errors.append("Missing base ledger")
    ids = [r.get("id") for r in rows]
    if not all(nonempty(i) for i in ids) or len(set(i for i in ids if isinstance(i, str))) != len(ids):
        return errors + ["Record IDs must be nonempty and unique"]
    known = {r["id"]: r for r in prior}
    protected = {p for p in changed if p != LEDGER and not generated(p)}
    planned = set()
    for r in added:
        kind = r.get("type")
        rid = r["id"]
        fs = r.get("families")
        if r.get("scope") not in SCOPES or not isinstance(fs, list) or not fs or any(f not in families for f in fs):
            errors.append(rid + ": invalid scope/families")
            continue
        if kind == "historical" and old is None:
            if not r.get("evidence") or not nonempty(r.get("result")):
                errors.append(rid + ": historical evidence required")
        elif kind == "plan":
            for key in ("prior_failure", "new_mechanism", "target", "acceptance", "cost"):
                if not nonempty(r.get(key)):
                    errors.append(rid + ": missing " + key)
            if r.get("base_ledger") != blob:
                errors.append(rid + ": stale or missing base ledger blob")
            reviewed = r.get("reviewed")
            # Review all existing matching categories, across all scopes.
            required = {i for i, item in known.items() if set(fs) & set(item.get("families", []))}
            if not isinstance(reviewed, list) or not all(isinstance(i, str) for i in reviewed) or not required.issubset(reviewed) or not set(reviewed).issubset(known):
                errors.append(rid + ": missing/invalid prior review; required " + ", ".join(sorted(required)))
            files = r.get("files")
            if not isinstance(files, list) or not files or any(not nonempty(p) or PurePosixPath(p).is_absolute() or ".." in PurePosixPath(p).parts or p == LEDGER or generated(p) for p in files):
                errors.append(rid + ": invalid exact file paths")
            else:
                planned.update(files)
        elif kind == "result":
            plan = known.get(r.get("plan_id"))
            if not plan or plan.get("type") != "plan" or plan.get("scope") != r["scope"] or plan.get("families") != fs:
                errors.append(rid + ": invalid plan reference/scope")
            if r.get("status") not in {"failed", "partial", "blocked", "verified"}:
                errors.append(rid + ": invalid result status")
            if not nonempty(r.get("measurements")) or not nonempty(r.get("remaining")):
                errors.append(rid + ": missing measurements/remaining")
            evidence = r.get("evidence")
            if not isinstance(evidence, list) or not evidence or any(not isinstance(e, str) or not e.startswith("https://github.com/seijiwa/pharma-press-monitor/") for e in evidence):
                errors.append(rid + ": repository evidence URLs required")
        else:
            errors.append(rid + ": unknown or prohibited record type")
        known[rid] = r
    # A plan-only commit is allowed before editing. On the final diff every
    # protected changed file must be named and every planned path must change.
    if protected and protected != planned:
        errors.append("Unplanned paths: " + ", ".join(sorted(protected - planned)) + "; planned but unchanged: " + ", ".join(sorted(planned - protected)))
    if protected and LEDGER not in changed:
        errors.append("Code changes require a ledger append")
    return errors

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base", required=True)
    p.add_argument("--head", default="HEAD")
    p.add_argument("--show", action="store_true")
    args = p.parse_args()
    try:
        # A missing base ledger is permitted only for the initial bootstrap;
        # other Git failures must fail closed.
        base_tree = git("ls-tree", args.base, "--", LEDGER)
        old = json.loads(git("show", args.base + ":" + LEDGER)) if base_tree else None
        blob = git("rev-parse", args.base + ":" + LEDGER) if base_tree else "BOOTSTRAP"
        if args.show:
            print(json.dumps({"base_ledger": blob, "ledger": old}, ensure_ascii=False, indent=2))
            return 0 if old else 2
        changed = set(git("diff", "--name-only", "--no-renames", args.base, args.head).splitlines())
        if not changed:
            print("No changes")
            return 0
        if old is None and LEDGER not in changed:
            raise ValueError("Initial ledger not installed")
        new = json.loads(git("show", args.head + ":" + LEDGER))
        errors = validate(old, new, changed, blob)
    except (subprocess.CalledProcessError, ValueError, TypeError, KeyError, OSError) as exc:
        print("Maintenance gate failed closed:", exc, file=sys.stderr)
        return 2
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("Maintenance gate passed (structural review only)")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
