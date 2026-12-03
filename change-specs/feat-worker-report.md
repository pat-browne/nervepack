---
id: 0130
status: proposed
date: 2026-12-03
tier: normal
blast_radius:
  - engine/setup/np_worker_report.py
  - engine/setup/tests/content/test_np_worker_report.py
  - engine/setup/tests/nervepack_engine/test_cli.py
  - engine/nervepack_engine/cli.py
  - docs/ARCHITECTURE.md
  - docs/FEATURES.md
  - change-specs/feat-worker-report.md
---

# 0130: typed worker report block

## Context and problem statement

Orchestrator sessions brief worker agents and read free-prose reports. The
orchestrator cannot tell "done" from "blocked on input" without reading every
line. A small typed block at the end of a report gives it a state it can parse.

The A2A 1.0 standard already names task states, artifacts and parts. Reusing its
names keeps the shape portable.

## Considered options

1. Keep free prose. Good, because it costs nothing. Bad, because the orchestrator
   re-reads and guesses the state each time.

2. A fenced JSON block with A2A names. Good, because it is parseable and matches
   the standard. Bad, because workers must emit valid JSON.

3. YAML front matter on the report. Good, because it reads well. Bad, because the
   repo has no stdlib YAML parser.

## Decision

We will add `engine/setup/np_worker_report.py`, a stdlib-only module. A worker
report ends with one fenced block, info string `nervepack-report`, holding JSON
with schema tag `nervepack.worker-report/1`. The module extracts the last such
block, validates it, and renders it. The CLI is `cli.py lint worker-report check FILE|- [--json]` and `cli.py lint worker-report template`.

Chosen option: "A fenced JSON block with A2A names", because it is the only option
that is both machine-checked and standard-shaped without a new dependency.

## Fields

| Field | Type | Required | Rule |
|---|---|---|---|
| schema | string | yes | Equals `nervepack.worker-report/1`. |
| state | string | yes | One of the eight A2A states in lowercase kebab form. |
| summary | string | yes | Non-empty. |
| artifacts | list | no | Each item needs a unique non-empty `artifactId` and a non-empty `parts` list. |
| artifacts[].name | string | no | Plain string when present. |
| parts[] | object | yes | Exactly one of `text`, `url`, `data`, `raw`. `mediaType`, `filename`, `metadata` may sit beside it. |
| needs | string | for input-required and auth-required | Non-empty there. Null counts as absent. Not checked in other states. |
| captured | list | no | Strings only. |

`normalize_state` maps house words ("in progress", "waiting on me", "paused",
"done") and real states, any case, to a state. Anything else raises ValueError.

## Non-goals

- No JSON skill index. That is a later change.
- No check that `needs` is empty outside input-required and auth-required.
  Extra context there is harmless.

## Cross-cutting concerns

- Security: input is untrusted worker text. The module only parses JSON. No
  network, no file writes.
- Privacy: none. The module stores nothing.
- Observability: `check --json` gives a machine-readable verdict.

## Consequences

- Good, because the orchestrator reads `state` instead of guessing from prose.
- Bad, because a worker that emits bad JSON now fails the check loudly.
- Neutral, because briefs must paste the `template` output to adopt it.

## Confirmation

`engine/setup/tests/content/test_np_worker_report.py` covers every state, each
rejection path, extraction edge cases and the CLI.
