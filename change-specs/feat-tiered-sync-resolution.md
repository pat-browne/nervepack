---
id: 0128
status: accepted
date: 2026-12-03
tier: high
blast_radius:
  - engine/setup/np_sync_resolve.py
  - engine/nervepack_engine/np_sync.py
  - engine/setup/np_skill_maintain.py
  - engine/setup/toggles.conf
  - engine/setup/toggle-schema.json
  - engine/setup/tests/sync/**
  - .gitattributes
  - docs/ARCHITECTURE.md
  - skills/np-core-sync/**
  - change-specs/feat-tiered-sync-resolution.md
---

# 0128: Tiered, machine-aware sync resolution

## Context and problem statement

Several machines run the same crons and commit to the same repos. When two
commit before either pushes, local main diverges from origin. Startup sync then
stops at DIVERGED and waits for a person, often for days.

On 2026-11-30, skill-maintain split `np-flow-orchestrate` on two machines in two
different ways. The engine diverged and the rebase conflicted in `SKILL.md`. The
content overlay sat 179 commits behind for a similar reason.

## Considered options

1. Mirror-only main: every writer commits in a worktree. Good, because main never
   diverges. Bad, because agentic crons edit in place and a full move is large.
2. Last writer wins. Good, because it is simple. Bad, because it silently drops
   a person's edit.
3. Tiered resolution by commit origin, with recency between crons. Good, because
   crons yield to people and no person's edit is dropped. Neutral, because a
   person-vs-person conflict still needs a person.

## Decision

We will resolve a diverged engine or personal overlay at sync time by tier:

- Tier 0: generated files (`INDEX.md`, `metrics.js`) take origin.
- Tier 1: `*.jsonl` files union both sides, also via `.gitattributes`.
- Tier 2: cron vs cron, the newer commit wins, a tie goes to origin.
- Tier 3: cron vs person, the person wins.
- Tier 4: person vs person parks local commits on `wip/<machine>-<stamp>`,
  pushes that branch, and resets main to origin.

Commit origin comes from `Np-Machine` and `Np-Source` trailers. Only an exact
`cron:<job>` trailer makes a cron commit. An untrailed commit with a known cron
subject reads as legacy. Legacy counts as a cron against a cron, never against
a person. The origin side is human when any origin commit on the file since the
fork is a person's. A rebase stop that is not an emptied commit parks too. Sync
pushes resolved commits only when every one has an exact cron trailer.
`skills.owner` names the one machine that runs skill splits.

Chosen option: "Tiered resolution", because it clears the common cases with no
person and never picks a winner between two people.

## Non-goals

- Team layers keep ff-only. Other people write there.
- Scoring the size of a change. It cannot tell a rule change from a reformat.
- A committed machine registry. It would churn on every sync and conflict itself.

## Cross-cutting concerns

- Security: no new remote, credential or force push.
- Privacy: the machine trailer holds a short hostname only.
- Observability: every outcome lands in the status line or a stderr note.

## Consequences

- Good, because startup sync clears cron divergence unattended.
- Good, because a person's edit is never overwritten.
- Bad, because sync now pushes cron commits, where it used to report only.
- Neutral, because `sync.resolve=off` restores report-only.

## Confirmation

`engine/setup/tests/sync/test_np_sync_resolve.py` covers each tier.
`engine/setup/tests/sync/test_np_sync.py` covers the engine and overlay paths.

## Rollback

Set `sync.resolve=off`, or revert this change. Parked work stays on its `wip/` branch.
