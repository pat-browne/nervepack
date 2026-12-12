---
id: 0132
status: accepted
date: 2026-12-12
tier: high
blast_radius:
  - publish/**
  - engine/setup/tests/**
  - engine/nervepack_engine/hooks/form_gate.py
  - skills/np-core-*/**
  - agents/np-flow-*.md
  - change-specs/**
  - docs/ARCHITECTURE.md
  - AGENTS.md
  - .cursor/rules/nervepack.mdc
  - CHANGELOG.md
---

# 0132: Keep personal identifiers out of the public tree

## Context and problem statement

The history rewrite replaced personal and company terms across the engine. The publish scanner, though, matched those terms with literal regexes. Its tests planted them as fixtures. Restoring the scanner put the personal handle, username, sites and a company repo name back into the public tree. `SKIP_FILES` let them pass the guard. Prose across the tree also still named the owner and private projects.

## Considered options

1. Keep literal regexes and accept the terms in the scanner files. Bad, because the guard publishes what it protects.
2. Load personal patterns from untracked local config. Bad, because CI would then enforce nothing for them.
3. Move the terms to `deny-term-hashes.txt` and check `SKIP_FILES` against the hashes. Good, because CI enforces them unspelled.

## Decision

We will drop the personal regexes from `RULES` and keep the generic gmail rule. We will add the personal terms to `deny-term-hashes.txt`. Files in `SKIP_FILES` skip `RULES` but still face the denied terms. Tests plant a synthetic term or compare digests. Prose names "the owner" and neutral project names.

Chosen option: "hashed terms", because it closes the leak and keeps CI enforcement.

## Non-goals

Rewriting git history again. Main's history is already rewritten. The public owner handle stays, since it is project identity.

## Cross-cutting concerns

- Security: the guard keeps every secret rule. Only literal personal regexes move to hashes.
- Privacy: the public tree no longer spells the personal handle, username, sites or company repo name.
- Observability: a denied-term finding prints `<hashed term>`, never the term.

## Consequences

- Good, because a scanner edit can no longer re-leak the terms it guards.
- Bad, because short hashed terms can be confirmed by guessing. The existing deny list already accepts that.
- Neutral, because a bare `/home/<user>` path no longer blocks unless the username is hashed.

## Confirmation

Three tests in `engine/setup/tests/publish/test_scan.py` pin it. They are `test_scanner_holds_no_personal_regex`, `test_machinery_files_still_face_denied_terms` and `test_engine_tree_has_no_denied_term`. The `pii-guard` CI job scans the tree with the hashes.

## Rollback

Revert the squash commit. The scanner returns to literal regexes, which re-exposes the terms.

## Deviations
