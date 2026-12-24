---
id: 0133
status: accepted
date: 2026-12-21
tier: high
blast_radius:
  - .github/workflows/claude-pr-review.yml
  - docs/BRANCH-PROTECTION.md
  - change-specs/ci-review-every-push.md
---

# 0133: Claude PR Review on every push

## Context and problem statement

Claude PR Review ran on `opened` and `ready_for_review` only. A fix push after the first review got no review. The 2026-12-21 review retro found it twice here: the review said "no issues" on the first commit, then the Windows suite failed, and the fix commits merged unreviewed (nervepack-archive#478, #479).

## Considered options

1. Keep the opened-only trigger. Good, because it costs one run per PR. Bad, because fix pushes stay unreviewed.
2. Add `synchronize` and `reopened`. Good, because every head SHA gets a review. Bad, because each push spends Max budget.
3. Make the review a required check. Bad, because this repo keeps LLM review advisory on purpose (docs/BRANCH-PROTECTION.md).

## Decision

The prompt asks for a review of every head, because `/code-review` stops on a PR it already commented on. We will run Claude PR Review on `opened`, `synchronize`, `reopened` and `ready_for_review`. It stays advisory.

Chosen option: "2", because Pat chose review on every push on 2026-12-21, and the advisory policy here stands.

## Non-goals

Making the review a required check. `Tier gate` and conversation resolution already gate merges here.

## Cross-cutting concerns

- Security: no new permission or secret. The trigger list only grows.
- Privacy: none.
- Observability: each run keeps its transcript artifact for 3 days.

## Consequences

- Good, because a fix push gets reviewed before merge.
- Bad, because a busy PR spends one review per push. The workflow-level concurrency group cancels a superseded run.
- Neutral, because the review still comments and never votes.

## Confirmation

`grep -n 'types: \[opened, synchronize, reopened, ready_for_review\]' .github/workflows/claude-pr-review.yml`. A push to this PR starts a second Claude PR Review run.

## Rollback

This PR merges as one squash commit. Revert it, and the trigger list returns to `[opened, ready_for_review]`. No state, secret or ruleset changes, so the revert is complete.

## Deviations
