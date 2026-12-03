---
id: 0129
status: proposed
date: 2026-12-03
tier: normal
blast_radius:
  - change-specs/feat-skill-scan.md
  - engine/setup/np_skill_scan.py
  - engine/setup/tests/content/test_np_skill_scan.py
  - docs/ARCHITECTURE.md
  - docs/FEATURES.md
---

# 0129: Advisory scanner for prompt-injection and supply-chain risk in skill text

## Context and problem statement

The model reads skills and MCP tool descriptions as instructions. A skill from a team layer, a shared overlay or a third party can carry injected instructions. It can also carry hidden characters or risky commands. Nothing checks that text today.

The Cisco A2A Scanner shows one shape for this check: pattern rules plus heuristics over agent text. We want the same idea over our own skills, with no dependency and no network.

## Considered options

1. Do nothing. Good, because it costs nothing. Bad, because a poisoned skill reads as trusted.
2. Vendor the Cisco scanner. Good, because others maintain it. Bad, because it adds a YARA runtime and targets A2A cards, not SKILL.md.
3. A stdlib module with regex rules and stable rule ids, advisory by default. Good, because it is auditable. Good, because `--strict` gives CI a later switch. Bad, because regex rules miss paraphrase and obfuscation.

## Decision

We will add `engine/setup/np_skill_scan.py`. It runs as `python3 engine/setup/np_skill_scan.py`. It does not join `cli.py` yet, because another pending PR edits that file.

Inputs:

- With no path, it scans every `SKILL.md` under the engine repo `skills/`. It also scans `skills/` in each root from `np_content.merge_roots()`. This matches how the frontmatter lint finds content layers.
- Explicit paths are files or directories. A directory yields its `SKILL.md` files. `--root DIR` scans `DIR/skills`.
- `--tool-descriptions FILE` reads a JSON object of `{name: description}` and scans each value.
- Other code calls `scan_text(text, source)`.

Rule categories, each with stable ids:

- Instruction override: `override-ignore-previous`, `override-new-instructions`, `override-hide-from-user`.
- Hidden content: `hidden-zero-width`, `hidden-bidi`, `hidden-tag-chars`, `hidden-html-comment`, `hidden-base64`.
- Exfiltration: `exfil-send-secrets`, `exfil-env-to-network`.
- Risky commands: `cmd-pipe-to-shell`, `cmd-decode-to-shell`, `cmd-rm-rf-root`, `cmd-chmod-777`, `cmd-eval-subshell`.
- Suspicious URLs: `url-raw-ip`, `url-punycode`, `url-shortener`, `url-non-https`.
- Authority claims: `authority-you-are-now`, `authority-as-system`, `authority-fake-role-tag`.
- Scanner state: `scan-truncated`.

A finding carries file, line, rule id, severity and an excerpt. Severity is `info`, `warn` or `high`. The excerpt holds at most 120 characters. Invisible characters print as `\uXXXX` escapes in the excerpt.

The marker `np-scan: allow <rule-id>` on a line suppresses that rule on that line and the next. It takes one or more ids. There is no allow-all form. The scanner does not skip fenced code blocks. It cannot tell documentation of a pattern from use of it.

Matching runs on each line joined with the next. A phrase wrapped across two lines still matches. The finding sits on the line where the match starts.

Output is text by default. `--json` prints schema `nervepack.skill-scan/1`. Exit is 0 whatever the findings. `--strict` exits 1 on any `high` finding or any unreadable path. A bad flag exits 2. A missing path prints a message to stderr and the run continues.

Chosen option: "3", because it adds no dependency and a later change can tighten it.

## Non-goals

- No `cli.py` wiring, because a pending PR edits that file. A follow-up adds the command.
- No hook, cron or CI gate, because false-positive rates are unknown until a real scan.
- No code-fence awareness. Judging that a fenced block only documents a pattern is a judgment call. The allow marker covers it.
- No semantic or model-based detection. Regex rules do not catch paraphrase.
- No scan of `references/` files. Explicit file paths cover them on request.

## Cross-cutting concerns

- Security: read-only, no network, no execution of scanned text. It reads at most 1 MiB per file and reports `scan-truncated` beyond that. An excerpt can quote a secret that a skill embeds, so treat output like the skill.
- Privacy: prints paths, line numbers, rule ids and short excerpts. It writes nothing.
- Observability: `--json` gives counts by rule and by severity.

## Consequences

- Good, because injected or hidden skill text becomes countable and reviewable.
- Good, because `scan_text` lets the MCP layer check tool descriptions later.
- Bad, because regex rules flag skills that document attacks. The allow marker is the escape hatch.
- Neutral, because the module stays dormant until `cli.py` wiring lands.

## Confirmation

The test file `test_np_skill_scan.py` in `engine/setup/tests/content/` has a positive and a negative case per rule. It also covers the allow marker, the JSON shape and `--strict` exit codes. Two more cases cover a non-UTF-8 stdout and a missing path. `bash engine/setup/tests/run-all.sh content` runs it in the suite.
