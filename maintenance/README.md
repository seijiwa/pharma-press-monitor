# 障害・修正管理台帳 / Maintenance ledger

This directory is the durable source of truth, independent of any chat session. It is outside the generated public site (docs/). Read [AGENTS.md](../AGENTS.md) first.

## Current unresolved issues (initial snapshot 2026-11-29)
- I001 legacy71: 11 direct source failures (403), one RSS-only. 59/71 source OK is not period coverage.
- I002 pharma46: delayed collection and deadline send; no timely valid evidence; do not change the cutoff to disguise the failure.
- I003 pharma46: 11 unconfirmed in the late audit.
- H002 unified71: PR #3 staging is not the legacy production job. Do not merge or cut over before measured acceptance.

See ledger.json for exact source links and past approaches. history-20261129.json is an immutable observed history snapshot, not an exhaustive count of all branches. Prior conversation counts or unverified claims are not authoritative.

## Mandatory preflight
On a clean change branch, fetch main and read its ledger:
    git fetch origin main
    python maintenance/check_change.py --show --base origin/main
    git rev-parse origin/main:maintenance/ledger.json

Append a plan record to ledger.json (never change or reorder existing records). Commit that record BEFORE editing production code. Plan fields: id (unique), type=plan, scope (legacy71/unified71/pharma46/cross), families (from ledger), base_ledger (the blob SHA above), reviewed (all existing related records across scopes), prior_failure, new_mechanism, target, acceptance, cost, files (exact non-generated paths to modify; ledger.json excluded). Use precise issuer/run evidence. If reusing a technique, document genuinely new evidence and what differs. If there is no new mechanism, do not make a code change. Use an evidence-based diagnosis rather than retrying a blocked URL blindly.

    python maintenance/check_change.py --base origin/main
    python -m unittest discover -s maintenance -p 'test_*.py'

Open a PR and require the Maintenance ledger gate to pass. Rebase/re-plan on a changed base ledger. A plan can be accompanied by a result after testing, or a result can be appended separately. Result fields: id, type=result, plan_id, scope, families (same as plan), status=failed/partial/blocked/verified, evidence (GitHub run/commit URLs), measurements, remaining. Do not mark verified on fixtures alone or claim receipt from transport acceptance. No actual recipient data in the ledger. Record repeated failures explicitly rather than deleting them. For source coverage, retain per-company listing/original evidence and do not conflate 71 source OK with interval verification. For scheduling, record actual JST start/end and recipient receipt separately. Require repeat real-run evidence before declaring a persistent incident closed (minimum 3 independent successful comparable runs; morning delivery on 3 separate days). Ten attempts without success are not acceptance.

CI checks append-only history, current base ledger, related historical record references, new-plan fields, and coverage of exact modified paths. It is a structural control, not a proof that a narrative is true or a URL works. CI runs on non-generated pushes to main and PRs; data/ and docs/ are generated and exempt (do not put production code in them). GitHub Actions job success is not production success. Branch protection/rulesets must separately require the check and prevent bypass; this repository's bot history writes need a safe exception if configured. Do not claim that branch protection is enabled unless verified. No new paid services.
