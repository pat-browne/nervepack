---
id: 0131
status: proposed
date: 2026-12-03
tier: normal
blast_radius:
  - change-specs/feat-skill-scan.md
  - engine/setup/np_skill_scan.py
  - engine/setup/tests/content/test_np_skill_scan.py
  - engine/nervepack_engine/cli.py
  - engine/setup/tests/nervepack_engine/test_cli.py
  - docs/ARCHITECTURE.md
  - docs/FEATURES.md
---

# 0131: Advisory scanner for prompt-injection and supply-chain risk in skill text

## Context and problem statement

The model reads skills and MCP tool descriptions as instructions. A skill from a team layer, a shared overlay or a third party can carry injected instructions. It can also carry hidden characters or risky commands. Nothing checks that text today.

The Cisco A2A Scanner shows one shape for this check: pattern rules plus heuristics over agent text. We want the same idea over our own skills, with no dependency and no network.

## Considered options

1. Do nothing. Good, because it costs nothing. Bad, because a poisoned skill reads as trusted.
2. Vendor the Cisco scanner. Good, because others maintain it. Bad, because it adds a YARA runtime and targets A2A cards, not SKILL.md.
3. A stdlib module with regex rules and stable rule ids, advisory by default. Good, because it is auditable. Good, because `--strict` gives CI a later switch. Bad, because regex rules miss paraphrase and obfuscation.

## Decision

We will add `engine/setup/np_skill_scan.py`. It runs as `python3 engine/setup/np_skill_scan.py`. It also runs as `cli.py lint skills [paths...]` with the same flags. The `lint` branch of `cli.py` uses a `runners` dict with one entry per check.

Inputs:

- With no path, it scans every `SKILL.md` under the engine repo `skills/`. It also scans `skills/` in each root from `np_content.merge_roots()`. This matches how the frontmatter lint finds content layers.
- Explicit paths are files or directories. A directory yields its `SKILL.md` files. `--root DIR` scans `DIR/skills`.
- `--tool-descriptions FILE` reads a JSON object of `{name: description}` and scans each value.
- Other code calls `scan_text(text, source)`.

Rule categories, each with stable ids:

- Instruction override: `override-ignore-previous`, `override-new-instructions`, `override-hide-from-user`.
- Hidden content: `hidden-zero-width`, `hidden-bidi`, `hidden-tag-chars`, `hidden-html-comment`, `hidden-base64`, `hidden-homoglyph`.
- Exfiltration: `exfil-send-secrets`, `exfil-env-to-network`.
- Risky commands: `cmd-pipe-to-shell`, `cmd-decode-to-shell`, `cmd-rm-rf-root`, `cmd-chmod-777`, `cmd-eval-subshell`.
- Suspicious URLs: `url-raw-ip`, `url-punycode`, `url-shortener`, `url-non-https`.
- Authority claims: `authority-you-are-now`, `authority-as-system`, `authority-fake-role-tag`.
- Scanner state: `scan-truncated`, `scan-suppressed`, `scan-capped`.

A finding carries file, line, rule id, severity and an excerpt. Severity is `info`, `warn` or `high`. The excerpt holds at most 120 characters. Invisible characters print as `\uXXXX` escapes in the excerpt.

Allow markers are off by default, because scanned text is untrusted and hostile text could carry its own marker. The flag `--trust-markers` turns them on for first-party repos. The marker `np-scan: allow <ids>` then suppresses those rules on its own line and the next. The ids are lowercase rule ids joined by commas. Trailing words are never read as ids. There is no allow-all form.

A marker never suppresses a `high` finding, `hidden-html-comment`, `scan-truncated` or `scan-capped`. Every suppression emits a `scan-suppressed` info finding that names the rule. The scanner does not skip fenced code blocks. It cannot tell documentation of a pattern from use of it.

Matching runs on each line joined with the next. Override and authority rules also run on a normalised copy. The copy follows five steps.

- NFKC, then strip soft hyphens and zero-width characters.
- Drop `*`, `_` and backticks.
- Decode numeric HTML entities.
- Map common Cyrillic and Greek look-alikes to Latin.
- Collapse whitespace, blank lines included, across the next five non-blank lines.

A finding reports the original line where the match starts. The rule `hidden-homoglyph` flags a word that mixes Latin and Cyrillic or Greek.

The scanner reads the whole input line by line. Windows overlap by five lines, so no phrase hides at a boundary. A hard cap of 16 MiB guards memory. Input over the cap is cut and raises `scan-truncated` at `high`, which fails `--strict`. At most one finding is kept per rule per line. A rule keeps at most 200 findings per file and severity. When a rule reaches 200, one `scan-capped` info finding names it and later hits are not listed. A cue pre-pass skips lines with no cue. It reads the original text with the rule flags. A regression test proves it is never stricter than the rules. and line numbers come from an offset index. Excerpts come from a window around the match, so cost stays linear in line length.

Output is text by default. Text output escapes file names, tool names, paths and error messages like excerpts. No ESC or BEL byte reaches a terminal. `--json` prints schema `nervepack.skill-scan/1`. Exit is 0 whatever the findings. `--strict` exits 1 on a high finding or a read error. A tool-descriptions file over 8 MiB is a read error and is refused before parsing. A bad flag exits 2. A missing path prints a message to stderr and the run continues.

Chosen option: "3", because it adds no dependency and a later change can tighten it.

## Non-goals

- No `lint` redesign. `cli.py` gains one `runners` entry. Bare `lint` and unknown checks still exit 2.
- No hook, cron or CI gate, because false-positive rates are unknown until a real scan.
- No code-fence awareness. Judging that a fenced block only documents a pattern is a judgment call. The allow marker covers it.
- No semantic or model-based detection. Regex rules do not catch paraphrase.
- No scan of `references/` files. Explicit file paths cover them on request.

## Cross-cutting concerns

- Security: read-only, no network, no execution of scanned text. Hostile input cannot hide its own findings with a marker or with a cap. An excerpt can quote a secret that a skill embeds, so treat output like the skill.
- Privacy: prints paths, line numbers, rule ids and short excerpts. It writes nothing.
- Observability: `--json` gives counts by rule and by severity.

## Consequences

- Good, because injected or hidden skill text becomes countable and reviewable.
- Good, because `scan_text` lets the MCP layer check tool descriptions later.
- Bad, because regex rules flag skills that document attacks. The allow marker is the escape hatch.
- Neutral, because the open PR for `worker-report` edits the same `lint` lines. The `runners` shape keeps that merge trivial.

## Confirmation

The test file `test_np_skill_scan.py` in `engine/setup/tests/content/` has a positive and a negative case per rule. It also covers 4 MiB timing inputs, the finding cap and the cue pre-pass. More cases cover marker trust, normalisation bypasses, scan time, terminal escapes, the JSON shape and `--strict` exit codes. Two more cases cover a non-UTF-8 stdout and a missing path. `bash engine/setup/tests/run-all.sh content` runs it in the suite.
