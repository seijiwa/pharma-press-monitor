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

## Compare proposed countermeasures

Each new plan includes a nonempty `fingerprints` array with `company`,
`route`, `failure`, `environment` and `mechanism`. Use lowercase
hyphenated identifiers. Reuse the identifiers already present in the ledger
when the meaning is the same. Use `multiple` for broad historical coverage
and `repository` for repository-wide controls. A change with several
distinct mechanisms lists each separately.

The gate rejects an exact repeat. It asks for a concrete difference under
`comparisons[record_id]` for each shared mechanism or overlapping
company/route/failure. Include those IDs in `reviewed` even across families.
Every plan needs `new_evidence` with previously uncited run or immutable
commit/blob links. Describe what each link demonstrates and how the
implementation differs in the plan. Reviewers still need to open the
evidence and check for renamed mechanisms or irrelevant links. M002 indexes
the historical countermeasures while retaining the original records.
I001–I003 describe incidents and remain in the existing review process.

## GitHub enforcement and generated writes

The PR job named **Maintenance ledger gate** validates the proposed changes
with Python loaded from the fetched main revision and checks that the
proposed commit includes that revision. The candidate test job runs
separately without write permissions. Configure strict up-to-date status
checks at merge time to cover main advancing after the job ran.

Review modifications to workflows and gate code as security-sensitive
changes. A PR-triggered workflow definition is selectable by the PR, and a
GitHub Actions source binding alone does not establish workflow identity.
An independently enforced workflow or independent review of gate changes
is necessary before relying on the check against a contributor who can
edit workflow definitions.

The legacy 71 monitor and the 46 collector use the repository Actions token
to push generated files directly to main. A branch-wide PR requirement
must be tested with both writers before activation. The repository Actions
identity is shared with other workflows. An exception for that identity
cannot enforce a generated-files-only policy. Record settings readback and
a rejected violation before reporting repository enforcement as verified.

## Enable server-side enforcement

The required check is `Maintenance ledger gate` from the repository's
private maintenance App (integration ID 5973304). The check is reported
on the exact PR head by the trusted `pull_request_target` job. That job
checks out only main, fetches the proposed git objects as data, and
requires a current base. An administrator can approve changes to
`.github/` or maintenance code by setting environment variable
`MAINTENANCE_APPROVED_HEAD` to the exact audited PR head in the
`maintenance-main` environment. Update or clear it when the PR changes
or closes. The ledger and this README follow the ordinary ledger checks.

Keep the environment restricted to the branch `main` and put the
App private key only in its encrypted `MAINTENANCE_APP_PRIVATE_KEY`
secret. The App is installed on this repository only, with Checks,
Contents and Pull requests write. Jobs receive scoped installation
tokens. The collectors do not receive the key. Each publisher gets it
directly from the main-only environment and passes it to the local
composite action. Keep the App out of branch bypass lists.

First run the existing 46 and legacy 71 workflows from main with manual
input `protected_save` enabled. Verify each generated-only PR passed the
App check and saved its usual paths, and verify the 71 Pages deployment.
The routine writer route changes when repository Actions variable
`MAINTENANCE_GENERATED_PR` is set to `true`. After it is set and verified,
enable the main-only ruleset: require pull requests, require the exact
App check with latest-base enforcement, and keep the bypass list empty.
Verify an unplanned PR is blocked on main. The mail reservation branch
`pharma71-delivery-ledger` is outside this rule.

The publisher attests to the exact generated commit before the PR opens.
The gate requires that App-issued attestation for changes to generated
files and validates the paths again. The publisher rejects stale
overlapping snapshots, unexpected file
paths and non-regular files. It retries if main advances with unrelated
changes, merges the exact validated PR head and leaves the staged ref
available on failure. The collection schedules, evidence checks and
mail criteria remain as before. The 71 Pages deployment depends on the
generated save when the PR route is used.
