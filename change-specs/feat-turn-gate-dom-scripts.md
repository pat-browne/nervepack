---
id: 0132
status: proposed
date: 2026-12-16
tier: high
blast_radius:
  - engine/nervepack_engine/hooks/turn_gate.py
  - engine/setup/tests/nervepack_engine/test_turn_gate.py
  - change-specs/feat-turn-gate-dom-scripts.md
---

# 0132: Treat DOM-building scripts as UI in the turn gate

## Context and problem statement

The turn gate asks for a render when a turn edits a UI file. It matched by extension only.
A page built by a `.ts` script that renders panels with `h()` never tripped it.
On 2026-12-16 a setup page shipped with a panel spilling over two others.

## Considered options

1. Add `.ts` and `.js` to the extension list. Bad, because most such files are not UI.
2. Match by directory, such as `scripts/` or `components/`. Bad, because `scripts/` often holds CLI code.
3. Match `.ts/.js/.mjs/.mts` only when the source builds DOM. Good, because it follows what the file does.

## Decision

We will count a `.ts`, `.js`, `.mjs` or `.mts` file as UI when its source calls `document.`,
`.innerHTML`, `createElement(`, `querySelector(`, or an `h('tag'` helper.

Chosen option: 3, because it catches DOM scripts without flagging plain modules.

## Non-goals

Parsing the file. A regex over the first 200 KB is enough for a one-time nudge.

## Cross-cutting concerns

- Security: reads a file the session just edited. No new input source.
- Privacy: none.
- Observability: the block reason names the file, as before.

## Consequences

- Good, because DOM scripts now get the render check.
- Bad, because a non-UI file that mentions `document.` gets one extra ask. The gate asks once.
- Neutral, because `.d.ts`, test, build and missing files stay exempt.

## Confirmation

`test_dom_building_script_counts_as_ui`, `test_plain_script_is_not_ui`, `test_missing_script_is_not_ui`.

## Rollback

Revert this PR. The gate returns to extension-only matching. Or set `turn_gate.ui` to `off` to stop UI blocks at once.

## Deviations
