---
id: 0128
status: proposed
date: 2026-12-03
tier: normal
blast_radius:
  - change-specs/feat-frontmatter-lint.md
  - engine/setup/frontmatter-keys.json
  - engine/setup/np_frontmatter_lint.py
  - engine/setup/tests/content/test_np_frontmatter_lint.py
  - engine/setup/tests/nervepack_engine/test_cli.py
  - engine/nervepack_engine/cli.py
  - docs/ARCHITECTURE.md
  - docs/FEATURES.md
  - AGENTS.md
---

# 0128: Advisory frontmatter lint with a key registry

## Context and problem statement

Wiki frontmatter is defined only in prose (AGENTS.md "Source frontmatter"). Nothing checks it, so pages drift.

A census of the content overlay's `wiki/` on origin/main (153 pages) found:

| kind | pages | keys seen (count) |
|---|---|---|
| reference | 101 | name 101, kind 101, topic 100, source_url 89, version 89, captured_date 89, scope 89, license 89, domain 16, last_updated 12 |
| topic | 26 | name 26, kind 26, sources 23, last_updated 18, captured_date 9, topic 8, scope 8, title 3, description 3, tags 3, research_artifact 2 |
| concept | 20 | name 20, kind 20, last_updated 20, sources 16, topic 1 |

Five pages under `wiki/` have no frontmatter at all. Twelve references lack the AGENTS.md source keys. Obsidian's `types.json` shows the fix: type every property once. Then check pages against that one list.

## Considered options

1. Prose only, as today. Good, because it costs nothing. Bad, because drift stays invisible.
2. A registry plus an advisory lint. Good, because it makes drift countable and changes no write path. Bad, because it does not stop a bad page.
3. A hook or CI gate that blocks bad pages. Good, because it stops drift at the source. Bad, because 6 pages and 12 references fail today. A new gate ships advisory first.

## Decision

We will add `engine/setup/frontmatter-keys.json` and a lint module. We will add the command `cli.py lint frontmatter` with flags `--root`, `--registry`, `--json` and `--strict`.

The registry holds a shared `types` map (string, date as YYYY-MM-DD, list). Each `kind` lists `required` and `optional` keys.

- reference: the eight AGENTS.md keys are required. `domain` (16 pages) and `last_updated` (12) are optional.
- topic: `name` and `kind` are required. `last_updated`, `sources`, `topic`, `captured_date` and `scope` are optional. Each appears on 8 or more pages.
- concept: `name` and `kind` are required. `last_updated` and `sources` are optional.
- `title`, `description`, `tags` and `research_artifact` appear on 3 or fewer topic pages. They stay unknown keys on purpose, because they are the drift the lint exists to show.

The lint finds wiki directories through `np_layout.resolve` on the layer root. With no `--root` it walks `np_content.merge_roots()`. It scans only the `knowledge` and `reference` routes. A page outside those routes is never read. So a non-wiki file cannot trigger an unknown-kind finding.

Findings per page: `no-frontmatter`, `unreadable`, `unknown-kind`, `missing-required`, `unknown-key`, `bad-date`, `bad-list`. The command exits 0 whatever it finds. It exits 1 only under `--strict`. An unreadable page or registry never crashes the run.

Chosen option: "2", because a new check ships advisory first and the registry gives a later change one place to tighten.

## Non-goals

- No hook, because a write-time check needs the advisory data first.
- No cron, because the lint pass in AGENTS.md runs it on request.
- No CI gate, because the live wiki fails today.
- No per-layer registry override, because one registry is enough until a second layer disagrees. `--registry` covers tests.
- No auto-fix, because AGENTS.md says the lint pass surfaces candidates and the user decides.

## Cross-cutting concerns

- Security: read-only. Scan paths come from the layout manifest and start at the layer root.
- Privacy: prints page paths and key names, never page bodies or frontmatter values. A file it cannot read reports a fixed string, not the path.
- Observability: `--json` gives counts per finding code.

## Consequences

- Good, because drift becomes a count that can fall over time.
- Bad, because a second key list now exists beside the AGENTS.md prose and must move with it.
- Neutral, because pages outside the wiki routes stay unchecked.

## Confirmation

`engine/setup/tests/content/test_np_frontmatter_lint.py` covers each finding code, the advisory and strict exits, the JSON shape and the registry's own validity. `engine/setup/tests/nervepack_engine/test_cli.py` checks that `lint` sits in the dispatch chain and refuses other lint checks.

## Deviations

None yet.
