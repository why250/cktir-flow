# cktir Ecosystem Development Workflow (Draft)

- Status: Draft, pending maintainer approval
- Date: 2026-12-17
- Scope: `why250/cktir`, `why250/cktir-flow`, `why250/cktir-eda`, and future repositories in the same ecosystem
- Suggested location: `docs/development-workflow.md` in each repository, or maintained once in the ecosystem's main repository and linked from the others

## 1. Purpose

This document governs how the maintainer and LLMs develop software together. The maintainer is an analog/RF IC engineer who owns circuit semantics, architectural direction, and final sign-off. LLMs handle design elaboration, implementation, testing, and documentation. The goal is not to ban vibe coding, but to turn it into verifiable, reversible, and reproducible AI-assisted engineering.

Two facts shape this workflow:

- **A PR is primarily a change record, not a line-by-line review task for the maintainer.** The maintainer does not read every diff in detail. Quality therefore has to come from automated gates, independent LLM review, and a short sign-off packet the maintainer actually reads.
- **PR count is a cost.** Slicing work must not multiply PRs. The default unit is **one milestone, one PR**; slices live inside that PR as separate, individually verifiable commits.

Core principles:

1. **Plan first, then implement, inside a single milestone PR.**
2. **Evidence over claims.** Any conclusion without an actual run behind it must be marked "not verified".
3. **The maintainer owns merge and release decisions.** LLMs do not auto-merge or auto-release unless the current task explicitly authorizes it.
4. **The maintainer signs off circuit correctness and readability.** Passing automated metrics does not mean a schematic is sensible.

### 1.1 Language policy

All in-repository documentation, plans, specifications, code comments, commit messages, and PR descriptions are written in English only. Discussion with the maintainer may be in Chinese, but nothing in Chinese lands in the repository.

## 2. Roles

| Role | Responsibility | Must not |
|---|---|---|
| Maintainer (architect / sign-off) | Set direction, approve the plan, read the sign-off packet, spot-check schematics, decide merges and releases | Be expected to line-review every diff |
| Planning LLM | Survey current state, propose options, write the plan, split it into slice commits | Sneak functional code changes into the plan commit |
| Implementation LLM | Implement the approved slices, write tests, run verification | Expand scope, change acceptance criteria, approve its own work |
| Review LLM | Independently review the diff, find counterexamples, audit evidence, produce the sign-off packet | Share the implementation conversation and rubber-stamp it |
| CI / automation | Run tests, benchmarks, compatibility matrices, release checks | Replace human circuit judgment |

Planning, implementation, and review should use separate conversations. Where possible, review should use a different model than implementation. A fresh conversation with the same model reduces context pollution but does not remove correlated bias.

## 3. Overall flow and the three gates

```text
Issue pool (evidence)
  -> Draft milestone PR, first commit = plan only (plan gate)
  -> Maintainer approves direction
  -> Slice commits pushed to the same PR branch
  -> Independent review + sign-off packet + human spot-check (merge gate)
  -> Milestone close-out (release gate)
  -> Retrospective: update rulebook / templates / backlog
```

All three gates are mandatory:

- **Plan gate**: direction, scope, and acceptance criteria are approved before implementation starts. The plan is the first commit of the milestone PR, opened as a draft. A separate plan PR is the exception, not the default (Section 5.1).
- **Merge gate**: full verification, independent review, and human spot-check pass before merging.
- **Release gate**: version, documentation, packages, and compatibility pairing are consistent before publishing.

## 4. WIP limits and prioritization

1. Only **one functional milestone** is actively pursued at a time. Longer-term ideas go to a backlog list in the repository (for example `docs/backlog.md`) and do **not** get their own PR until they become the next milestone.
2. Each repository should have at most two open functional PRs. Beyond that, merge, close, or downgrade to draft first. Documentation-only and roadmap PRs count against this budget; batch them into the milestone PR or the backlog instead of opening new ones.
3. New issues enter the issue pool with evidence attached. Priority order:
   - P0: wrong data, broken connectivity, broken on install, broken release chain, already-broken compatibility
   - P1: structural defects recurring across circuits, verification blind spots, interface drift
   - P2: single-circuit cosmetics, new features, long-term architecture ideas
4. Algorithmic changes normally require the defect to recur in at least three distinct circuits (`min_support >= 3`). Single-circuit issues are handled with sidecar plans or local configuration first, not by polluting the general compiler.

## 5. Plans (plan gate)

### 5.1 One milestone, one PR

- The default is a single milestone PR: commit 1 is the plan document only, opened as a draft; after the maintainer approves the direction, implementation slice commits are pushed to the same branch and the PR is marked ready.
- A separate plan PR is justified only when the plan is cross-repository, controversial enough to need its own discussion, or expected to sit unimplemented for a long time. In that case the implementation PR references the plan PR and the plan PR is closed or merged when implementation starts, so plan PRs do not accumulate.
- Long-term vision and roadmaps are separate from execution plans: vision documents change rarely and are updated inside milestone PRs; execution plans must be directly actionable.

### 5.2 Plan template

Every execution plan contains at least:

```markdown
# <Milestone> Improvement Plan

- Baseline: main@<SHA> (<version>), verified <YYYY-MM-DD>
- Target repositories and compatibility constraints: <e.g. cktir>=4.1.0, API_VERSION == 2>

## 1. Problem and evidence
<Real failure cases, reproducing circuits, current metrics; separate measurements from inferences>

## 2. Goals and non-goals
<What this milestone does; explicitly what it does not do>

## 3. Invariants
<What must hold: hard gates, determinism, backward compatibility, license boundary, LOC ceilings, etc.>

## 4. Approach and slice commits
| Slice commit | Scope | Depends on | Estimated change size | Risk |
|---|---|---|---|---|

## 5. Acceptance criteria (definition of done)
<Quantified target metric + non-regressing guardrails + human spot-check items>

## 6. Verification plan
<What runs at unit / integration / benchmark / blind-test / clean-install level>

## 7. Risks, rollback, and stop conditions
<When to stop and revise the plan; how each slice commit is reverted>
```

### 5.3 Plan validity

- Every plan states its baseline SHA. If `main` has moved materially before implementation starts, re-check the plan's assumptions first and revise the plan if needed.
- Quantified claims in a plan state their source: measurement, CI result, or estimate. Estimates must not be written as established facts.
- When a plan is superseded, mark it `Superseded by <link>`. The README links only currently valid plans.

## 6. Implementation inside the milestone PR

### 6.1 Handoff packet

Implementation runs in a fresh conversation with a fixed handoff:

```text
Milestone PR link and plan location:
Baseline commit:
Slice commits to implement, in order:
Out-of-scope areas that must not change:
Acceptance criteria and verification commands:
Known risks and stop conditions:
```

### 6.2 Slice commits, not slice PRs

Slicing exists for bisectability and rollback, not for multiplying PRs:

1. Each slice is one logical commit (or a short commit series) on the milestone branch. Tests pass at every slice commit, so any slice can be reverted or bisected independently.
2. Excluding documentation and generated files, a single slice commit should stay within a soft limit of 300-500 changed lines. A milestone PR may total more than that; size alone is not a reason to split the PR.
3. Refactors and functional changes are separate slice commits.
4. Commit messages explain why, not only what changed.
5. No special-casing benchmark circuit IDs, file names, or exact device counts. General rules require counterexample tests.
6. Slices are ordered by risk: land the core, low-risk slices first. If a late slice fails verification, drop it from the milestone and merge the rest, rather than holding the whole milestone hostage.

Mechanically, a PR is a view of its head branch against the base branch, so any LLM with write access to that branch can add slice commits to the same open PR at any time, including while it is a draft and across separate conversations. Each push updates the PR diff and re-triggers CI, so slices are verified locally first and pushed in batches rather than one push per small fix. The handoff packet records the branch name and expected head SHA so a later conversation continues the same PR instead of opening a new one. To preserve slice commits in `main` history for revert and bisect, milestone PRs are merged with a merge commit or rebase merge, not squash merge.

Split into multiple PRs only when at least one of these holds:

- A breaking API or schema change that needs its own compatibility discussion
- Cross-repository changes that must land in a specific order
- An irreversible migration or data-format change
- Slices that genuinely need different release timing
- One slice is blocked externally while the rest should ship

### 6.3 Implementation order

1. Reproduce the problem first, or write a failing test/audit first, then change the implementation.
2. Make the smallest change that satisfies the slice's acceptance criteria. If the plan turns out to be wrong, stop and report; revise the plan first instead of quietly expanding scope.
3. Run full verification (Section 8) before marking the PR ready. Running only a related subset does not justify a "passing" claim.
4. The PR description maps each acceptance criterion to its evidence: command, result, and anything not verified. This description is the permanent change record, so it is written for a future reader, not for the merge decision alone.

### 6.4 Acceptance criteria are not self-editable

The implementer must not change acceptance criteria, loosen thresholds, or delete failing cases to make tests pass. If a change is truly necessary, the PR description must contain a dedicated section explaining why the old criterion was wrong, and the maintainer approves it separately. Flaky assertions such as performance timing gates become trend records or isolated runs, rather than repeatedly raised thresholds that hide the problem.

## 7. Independent review and sign-off packet (merge gate)

### 7.1 Independent review

The review conversation receives only the plan, the diff, and the verification evidence. Its job is to find problems, not to endorse. It checks at least:

- Whether the approved scope was expanded
- Benchmark special-casing or metric gaming
- Edge cases, compatibility, failure modes, and rollback paths
- Whether the tests actually prove the PR's claims, including "subset-only" verification
- Whether documentation, CHANGELOG, and version numbers match the code

The review verdict is one of `mergeable`, `mergeable after minor fixes`, or `send back for rework`, with evidence for each finding. Findings are fixed as additional slice commits on the same PR, not as new PRs.

### 7.2 Sign-off packet for the maintainer

Because the maintainer does not line-review diffs, the review LLM produces a short sign-off packet (in chat, in Chinese; the PR itself stays in English). It must fit in about five minutes of reading:

- What changed, in three to five plain-language bullets
- Evidence table: acceptance criteria, verification results, anything not verified
- Top risks and worst-case examples, not only averages
- Two or three before/after schematic images for visual spot-check
- Rollback: which slice commit to revert if this misbehaves
- Explicit recommendation: merge, merge after fixes, or send back

### 7.3 Human circuit spot-check

The maintainer spot-checks the schematics in the sign-off packet against circuit intuition:

- Signal flow left to right; stage ordering sensible
- Symmetry and gate orientation of differential pairs, current mirrors, and cascodes
- Bias branches, bulk/substrate ties, supply/ground symbols correct
- Port placement, labels, and device size annotations readable
- If metrics improve but the drawing gets harder to read, the drawing wins: send it back

### 7.4 Merge conditions

All of the following must hold: CI fully green, full verification evidence present, no unresolved blocking review findings, sign-off packet delivered and spot-check passed, and unverified items explicitly stated. The merge decision belongs to the maintainer; an LLM's "recommend merging" is not an approval.

## 8. Verification layers

| Layer | Content | When |
|---|---|---|
| L1 Unit | ruff, unit tests, contract tests | Every PR |
| L2 Integration | Cross-repository bridges, entry points, geometry handoff | Every PR |
| L3 Benchmark | Full internal benchmark suite, hard gates, strict audits (e.g. SAR) | Every functional PR |
| L4 Blind test | Held-out circuits never used for tuning, human pairwise spot-checks | Milestone close-out |
| L5 Release verification | Clean-environment install, wheel smoke test, compatibility matrix, documentation consistency | Before release |

Rules:

1. PR descriptions distinguish structural checks, synthetic tests, real simulation, and unverified items. Skipped tests state why they were skipped.
2. Metric reports include both averages and worst cases. Averages alone are not sufficient.
3. Each milestone has one primary target metric plus non-regressing guardrails, to prevent Goodhart effects.
4. Once a held-out set has been repeatedly used for tuning, it is demoted to a regression set and a fresh blind set is frozen. Blind-set IDs and per-circuit results never enter implementation conversations.
5. Cross-repository compatibility is verified at three levels: minimum supported version, current paired version, and host `main`. The pinned current-pair versions are updated at every release.

## 9. Versioning and releases (release gate)

1. Merging features and releasing are separate acts. Day-to-day merges update the `Unreleased` section of the CHANGELOG; version numbers are not bumped per feature.
2. The version number is fixed at release close-out. Code corresponding to a published version never changes afterwards; fixes merged after a release go into the next version and are recorded in the CHANGELOG.
3. Release checklist (all boxes checked before publishing):
   - [ ] `pyproject.toml` version, CHANGELOG, and README metrics/features agree
   - [ ] Git tag, GitHub Release, and PyPI version all match
   - [ ] Clean-environment `pip install` succeeds and the smoke test passes
   - [ ] Ecosystem pairing (cktir / cktir-flow / cktir-eda) compatibility matrix updated
   - [ ] L1-L5 verification all pass; unverified items stated in the release notes
   - [ ] Existing install paths are not misled by new declarations (e.g. if a dependency floor is already broken, ship the fix first)
4. Release cadence follows milestones, not merge counts. Fewer, accurate releases beat a PyPI version that lags far behind README claims.

## 10. Documentation lifecycle

- Plan document states: `Draft -> Approved -> Implementing -> Done / Superseded`, recorded in the document header.
- The README describes only the real state of the current release or current `main`. Roadmap content is labeled separately from current state.
- Metric numbers carry version and date, e.g. "v0.25.0, 2026-12-17, held-out n=49". Stale metrics are updated or removed.
- After each milestone, run a short retrospective: which plan assumptions were wrong, which verification layer failed to catch a problem, what the templates or rulebook should gain. Conclusions are written back into this workflow or the rulebook, not left only in chat history.

## 11. Maintainer learning loop

The sign-off packet answers three questions in plain language, so the maintainer can follow the design without reading the diff:

1. The core data flow of this change
2. Where it is most likely to break, and which test catches that
3. What exactly to roll back if needed, and what that affects

One fixed slot per week is reserved for reading code and failure cases only, with no new features. This is where deeper understanding is built, not in per-PR diff review.

## 12. Exception: hotfixes

P0 problems that break installation or corrupt results may use the hotfix path: skip the full plan, but still require a minimal reproduction, full L1-L3 verification, independent review, and the release checklist. A short post-hoc record explains the root cause and the prevention measure. Hotfixes never smuggle in new features.

## 13. Amending this workflow

This workflow is amended through the same milestone PR process: propose, discuss, then merge. When practice and rules diverge, change one of them; "written one way, done another" is not an acceptable steady state.
