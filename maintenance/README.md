# 障害・修正管理台帳 / Maintenance ledger

This directory is the durable source of truth, independent of any chat session. It is outside the generated public site (docs/). Read [AGENTS.md](../AGENTS.md) first.

## Current unresolved issues (initial snapshot 2026-11-29)
- I001 legacy71: 11 direct source failures (403), one RSS-only. 59/71 source OK is not period coverage.
- I002 pharma46: delayed collection and deadline send; no timely valid evidence; do not change the cutoff to disguise the failure.
- I003 pharma46: 11 unconfirmed in the late audit.
- H002 unified71: PR #3 staging is not the legacy production job. Do not merge or cut over before measured acceptance.

See ledger.json for exact source links and past approaches. history-20261129.json is an immutable observed history snapshot, not an exhaustive count of all branches. Prior conversation counts or unverified claims are not authoritative.

## 2026-11-29 source and delivery follow-up

- The independent 46-company audit attempted 46 and verified 45 through 12:17 JST. Lonza was the sole unresolved issuer. The audit observed HTTP 403 on both configured official listings in HTTP and Chromium. An independent direct HTTP check also returned 403 for both listings and for the public news-and-media, media advisories and investor-relations pages. Lonza's public archive snapshot showed a latest news release dated November 12. The EQS company listing responded with HTTP 200 to the independent client and included matching November 12 and November 3 reports. Its full scope relative to the official archive and advisories is unverified. Keep Lonza unconfirmed until dated official listing evidence and the required interval boundary are observed using an approved collection route. [Audit](https://github.com/seijiwa/pharma-press-monitor/blob/8ae33b1fd670d4b279512b066c2fc85e83bc8b7c/data/pharma_monitor_2026-11-29_audit.json) · [Lonza archive](https://www.lonza.com/news-and-media/news-archive) · [EQS issuer listing](https://www.eqs-news.com/company/lonza-group-ag/news/5b71ace0-ea7c-11e8-902f-2c44fd856d8c)
- The legacy 71-company monitor recorded 59 OK, one RSS-only and 11 HTTP 403 failures. The same 11 from I001 recurred. Those 59 are source health results. [Production run](https://github.com/seijiwa/pharma-press-monitor/actions/runs/46219594006) · [Saved source health](https://github.com/seijiwa/pharma-press-monitor/blob/95c36ca75adff59589cefcc28e71e22492189ffe/docs/status.json)
- On November 29, GitHub created the scheduled collector at 08:57:51 JST and the two scheduled send runs at 10:13:22 and 10:20:49 JST. In each run, the API reported the same second for creation and run start. Both send jobs logged `DEFERRED_NO_USABLE_CURRENT_EVIDENCE`. The observed delay was already present at run creation. The cause within GitHub is unconfirmed. [Collection](https://github.com/seijiwa/pharma-press-monitor/actions/runs/46204077376) · [First send](https://github.com/seijiwa/pharma-press-monitor/actions/runs/46210151075) · [Retry](https://github.com/seijiwa/pharma-press-monitor/actions/runs/46210747642)
- The 46-company fallback reservation was committed at 05:23:47 JST. Gmail's receive metadata and Received header independently show 05:23:57 JST, and the 46-company acceptance was committed at 05:24:02 JST. These records establish the observed order for the day's fallback. The two record namespaces are `delivery46/` and `delivery/` on `pharma71-delivery-ledger`. Keep their timestamps separate. This is one observed day. [46-company reservation](https://github.com/seijiwa/pharma-press-monitor/commit/1090c3a589e8a4cbbb83da539b97713f43ff9ef2) · [46-company acceptance](https://github.com/seijiwa/pharma-press-monitor/commit/e95e640958029c748a4ca65942cd5b813cfd720d)

I001–I003 remain open. Further changes need evidence of a supported Lonza source with the required scope, or an independent scheduler test that preserves the cutoff and the shared reservation. Retain separate arrival, transport acceptance and coverage evidence.

### Runner verification later on 2026-11-29

The isolated Ubuntu 24.04 observation at 15:34 JST reproduced HTTP 403 for both configured Lonza listings and its official media advisories list. EQS returned HTTP 200 with the Lonza ISIN and the November 3 and 12 release markers. The November 16 official media advisory marker was absent from the observed EQS listing. Treat EQS as a reachable supplemental source and keep the official archive completeness requirement. The existing collector in that PR reported 34 verified and 12 unconfirmed. The audit artifact for that exact run lists AMGN, BIIB, REGN, LONN, VRTX, KURA, SUPN, HRMY, ERAS, CGEM, GPCR, DNLI as unconfirmed. Each had at least one HTTP 403 on a listing attempt. This also shows that the earlier 45/46 snapshot did not persist in this separate run. The diagnostic PR was closed without merging. [Runner observation](https://github.com/seijiwa/pharma-press-monitor/actions/runs/46234015817) · [Diagnostic PR](https://github.com/seijiwa/pharma-press-monitor/pull/24)

GitHub still reported all three schedules as active. At the afternoon readback the latest scheduled run creations were 10:56:56 JST for legacy71, 08:57:51 JST for Pharma46 collection, and 10:20:49 JST for Pharma46 deadline delivery. The 20-minute legacy schedule had no newer scheduled run in the API at that check. This corroborates the scheduled-run creation gap without establishing the internal cause.

## 2026-11-30 cutoff and source follow-up

- At 05:50 JST, GitHub returned no November 30 scheduled run for either the independent 46-company collector or its deadline sender. The date-specific audit was absent from main. The delivered fallback was labeled provisional with 46 unconfirmed companies. The 46-company reservation was committed at 05:22:52 JST, Gmail's internal receive time and Received header both indicate 05:23:08 JST, and the acceptance record was committed at 05:23:10 JST. The message met the deadline. Official verification remains unconfirmed for the 46 companies. [Reservation](https://github.com/seijiwa/pharma-press-monitor/commit/ce3f51b56130faffe1c0e4f2d6d97de52c9f99a2) · [Acceptance](https://github.com/seijiwa/pharma-press-monitor/commit/1394c525978572b5dfbcc9221309887c44e07f93)
- The 71-company legacy scheduled run was created and started at 03:46:18 JST and finished at 03:49:28 JST. It saved and published 58 OK, zero RSS-only and 13 failed. Vertex again returned 403 on its official listing and RSS. Bayer, Denali, Eli Lilly, Ionis, Lonza, Lundbeck, Regeneron, Structure, Supernus and Zealand also reported 403. Grifols returned an empty response and Immunome had no qualifying release links. [Exact run](https://github.com/seijiwa/pharma-press-monitor/actions/runs/46297110351) · [Saved status](https://github.com/seijiwa/pharma-press-monitor/blob/f9137235f22946212540b75a93d143f6f248a40d/docs/status.json)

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

### 2026-11-30 independent wake-up and fixed-46 collection follow-up

- Owner comment [7264127035](https://github.com/seijiwa/pharma-press-monitor/issues/32#issuecomment-7264127035) was created at 08:01:00 JST. The `issue_comment` run [46320941639](https://github.com/seijiwa/pharma-press-monitor/actions/runs/46320941639) was created at 08:01:03 JST on the M010 merge. Job [141528663797](https://github.com/seijiwa/pharma-press-monitor/actions/runs/46320941639/job/141528663797) logged `mode=probe; state=dispatch-needed; checked_jst=2026-11-30T08:01:13.899931+09:00` and succeeded. This validates the event, authorization and read-only preflight. The probe sends no dispatch. The actual owner collect command remains restricted to the existing 04:10–04:30 JST window.
- Final audit JSON, with artifact SHA-256 verified: [15293376422](https://github.com/seijiwa/pharma-press-monitor/actions/runs/46219591236/artifacts/15293376422) verified 45/46 at 12:17:18–12:17:52 JST on November 29; [15330738481](https://github.com/seijiwa/pharma-press-monitor/actions/runs/46313484037/artifacts/15330738481) verified 35/46 at 06:41:36–06:42:12 JST on November 30. BIIB, REGN, VRTX, KURA, SUPN, HRMY, ERAS, CGEM, GPCR and DNLI changed from requests HTTP 200 on the same configured primary URLs to requests and Chromium HTTP 403. Lonza remained unverified. The successful receipts contain contemporaneous Date and collector-reported age zero (missing Age is normalized to zero). The failed responses have status records but no captured response headers or bodies, leaving the origin/CDN policy and egress contribution unproven. Both used Ubuntu 24.04 image 20261122.23.1 and runner 2.338.2. Actual checkouts were `d250c812fee2f99582522e6e95f19755160a0a05` and `36de172a3d6ce0b84f9e82e5ec79fc6b836ccdd0`. The Pharma46 source, config, dependencies, fixtures and collector workflow had no diff between them.
- Replayed only the existing PR collection job. [Attempt 2](https://github.com/seijiwa/pharma-press-monitor/actions/runs/46313484037/attempts/2) used the exact same checkout and runner image as attempt 1 and verified 45/46 at 08:29:07–08:29:42 JST on November 30. [Final audit artifact 15335042413](https://github.com/seijiwa/pharma-press-monitor/actions/runs/46313484037/artifacts/15335042413) shows all ten recovered and Lonza remained unverified. All 46 were attempted, QA errors were zero, both jobs reported `NOT_REQUESTED` mail, and the replay skipped production staging/persistence. Coverage stayed below the gate. This reproduces variability without changing collector code; it does not establish the cause of the 403s or coverage at the morning cutoff.
- Independent local macOS direct HTTP at 08:30:16–08:30:24 JST attempted the fixed 46 and verified 20, with 26 unconfirmed and zero QA errors. Retained 73 HTTP response receipts with timestamp, selected headers and body hashes, including 37 HTTP 403, 33 HTTP 200 and three HTTP 301. Used the existing parser and baselines with requests only, without browser or issuer API supplements. None of the 11 originally unverified issuers passed locally. The same-day comparison matched all 46 tickers in fixed order, source scope and baseline start, retained each observation's own end time and failures, and verified stored raw snapshot hashes. Rolling the records together for diagnosis adds zero independently verified issuers to the 45/46 replay. No earlier-day audit or later collection was applied to the delivery cutoff or production baseline. I002/I003 remain open.

### Lonza supplemental Chrome observation (M012)

At approximately 10:08 JST on November 30, the ordinary Chrome browser on a connected Mac displayed 20 dated entries in each of the [official news list](https://www.lonza.com/news-and-media/news-archive?language_facet_sm=English) and the [official media advisories list](https://www.lonza.com/media-advisories). The first and last visible dates were November 12 and March 6 for news, and November 16 and March 30 for advisories. Both lists showed official original links and extended earlier than the November 26 unresolved comparator. This interactive check occurred after the morning cutoff. The scheduled GitHub collector still recorded requests and Chromium HTTP 403 on its two configured Lonza URLs. [Scheduled collector](https://github.com/seijiwa/pharma-press-monitor/actions/runs/46330576699) · [Saved audit](https://github.com/seijiwa/pharma-press-monitor/pull/36)

A separate daily local check was configured for 04:45 JST and read back as active. It reads both Lonza listings in the same desktop Chrome, retains rendered public evidence, official original links, time and failures locally, and supplies no production coverage credit or mail action. The recurring run while unattended and its deadline performance remain to be verified. Preserve the existing morning collection and delivery paths.
