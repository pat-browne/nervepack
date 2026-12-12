# Changelog

All notable changes to the nervepack **engine** are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project aims for
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

This tracks the reusable engine, so the machinery, skills, onboarding, and MCP surface.
It does not track any individual user's personal content overlay.

## [Unreleased]

### Added
- **Signal pre-pass for capture.** `np_transcript_signals.py` lists friction with
  `file:line` before the capture model runs: human turns, interrupts, questions,
  permission denials, hook blocks, tool errors (with retry outcome), blocked results and
  repeated skills. Each struggle must anchor to one, or capture drops it (spec 0124).
- **Closed state for lessons.** A lesson block's `resolved_by` GitHub link is checked
  daily with `gh`. A closed issue or merged PR sets `status: resolved`, and recall and the
  guard skip the block. Only owners in `lessons.resolve_owners` count, defaulting to
  the engine and content remote owners. Fails open without `gh` (spec 0124).
- **Provider-key redaction in the transcript extractor.** `np-transcript-extract.py` runs
  `np_scrub` before capture sees the text. `np_scrub` now also catches Stripe, Google API
  and Hugging Face key shapes (spec 0124).

### Fixed
- **Personal identifiers out of the public tree.** The publish scanner no longer holds
  literal regexes for personal terms. They live as hashes in `deny-term-hashes.txt`.
  Scanner machinery files still face those hashes, and tests plant synthetic terms (spec 0132).
- **Cron pushes sync with origin first.** `np_git_publish.sync_push()` fetches,
  rebases, unions `*.jsonl`, rebuilds `metrics.js`, then pushes. An unresolvable
  conflict aborts and logs, and never force-pushes. Agentic crons route through it
  too. Before this, 31 content commits piled up behind rejected pushes (spec 0123).

### Added
- **Per-feature model selection.** A `models` toggle row holds tier defaults and
  one param per feature. The dashboard Models panel sets them and probes each
  model. A retired model shows a banner linking to its feature row (spec 0042).
- **Implement queue.** A click during a running job now queues FIFO. The lock
  holder drains the queue, and a failed job does not stop the drain.

### Changed
- The agentic default model is now `claude-sonnet-5-5`.

### Fixed
- **The scheduled writers publish loudly or not at all.** `np_aggregate`,
  `np_skill_maintain` and `np_toggle` each pushed `HEAD:main` without checking that
  HEAD was `main`, and discarded the result (`check=False`, both streams to
  `DEVNULL`). Park a checkout on a feature branch and every push became a rejected
  non-fast-forward while the job still exited 0. Observed 2026-08-28 on
  `nervepack-content`: 33 cron commits accumulated over two days on a branch 198
  behind `main`, silently, and the skills those crons had split were unreadable on
  that machine. The new `np_git_publish.push_to_main()` refuses when HEAD is not
  `main`, returns git's stderr when a push is rejected, and never raises. Each caller
  prints the reason and carries it in its status line. `NP_AGG_NO_PUSH=1` mirrors the
  existing `SKILL_MAINTAIN_NO_PUSH=1` for tests that cover commit behaviour only.

### Changed
- **The bash model-seam wrapper `np-llm.sh` is retired; `np_model.py` is the sole
  model seam (phase 19 of the bash→Python migration — the highest-blast-radius seam,
  ported last).** `np-llm.sh` had been vestigial since phase 9 put `np_model.py`
  (`complete` + `agent`, both `claude` and `local` backends) on the runtime path;
  nothing shelled it in production. The `NERVEPACK_AGENT=1` recursion guard and the
  `CLAUDE_CODE_*` env strip stay centralized in `np_model._env()` for both modes; the
  `local` backend's `NP_LLM_AGENT_CMD` path still shells `bash -c` from within
  `np_model.agent()` (a user-configured agentic command, not a re-implementable
  script), as does the `IMPLEMENT_LLM` override in `np_implement_suggestion.py`. The
  wrapper's black-box argv/env contract — argv shape, recursion guard, env strip,
  prompt-on-stdin, both backends, both modes — is now pinned host-agnostically by
  `tests/llm/test_np_model_contract.py` (a monkeypatch-capture test that needs no
  executable stub, so it runs on the native-Windows lane too). The bash contract test
  `test_np_llm.sh` and the A/B parity tests `test_{model,agent}_parity.sh` were
  retired with the wrapper; `test_np_llm_local.py` was repointed at the `np_model.py`
  CLI.
- **The install/sync/index family is now Python; `40-sync-nervepack.sh`,
  `30-link-skills.sh`, `60-generate-index.sh`, `np-mcp-install.sh`, and
  `episodic-scrub.sh` retired (phase 17 of the bash→Python migration — the
  largest phase; unblocks phase 18's sourced-lib deletion).** The defensive engine
  sync is now `engine/nervepack_engine/np_sync.py` (`cli.py sync` / `cli.py sync exit`),
  extended to FULL parity: the toggle gate, backup-vs-exit mode + `sync.interval`
  throttle + dry-run/status-file writes, the five engine cases, the optional
  team-layer fast-forward (armed only past the deliberate early-outs), and on a
  successful fast-forward the in-process skill relink (`np_link_skills.link`),
  hook re-registration (`np_hook.install_hooks`), and the `[56][0-9]-install-*.sh`
  installer sweep from the synced target. `30-link-skills.sh` → `np_link_skills.py`
  (`cli.py setup link-skills`) and `60-generate-index.sh` → `np_generate_index.py`
  (`cli.py setup generate-index`), which regenerate the engine-only committed INDEX
  and the merged overlay INDEX in-process; both resolve the target repo/overlay from
  `NP_DIR`/`NP_CONTENT_DIR`/their own path (never an unconditional
  `$HOME/Code/nervepack`), and every test runs hermetically so a run never touches
  the real repo's INDEX.md. `np-mcp-install.sh` → `np_mcp_install.py`
  (`cli.py setup mcp-install`; `engine/bin/nervepack-install` dispatches it). The
  `hooks.manifest` SessionStart/SessionEnd sync rows now dispatch `cli.py sync` /
  `cli.py sync exit`, and the MCP `_tool_sync` calls `np_sync.sync()`
  unconditionally in-process — **sync was the last MCP bash hybrid, so no MCP tool
  shells out to bash any more.** `episodic-scrub.sh` is retired outright — its
  byte-exact port `np_scrub.py` was already the only runtime path. The sync and
  scrub A/B parity tests were deleted with their bash originals; `np_sync.py` is now
  covered hermetically by `tests/sync/test_np_sync.py` (five engine cases +
  gate/throttle/dry-run/not-a-git) and `np_scrub.py` by
  `tests/episodic/test_scrub{,_failure}.sh`.
- **Both dashboard open paths are now Python; `open-dashboard.sh` and
  `np-dashboard-launch.sh` retired (phase 16 of the bash→Python migration).**
  `np-dashboard-launch.sh`'s URL/opener resolution was already ported to
  `engine/nervepack_engine/np_dashboard.py` (`resolve_opener`/`is_listening`/`dashboard_url`/
  `boot_id`, consumed by the SessionStart hook `open_dashboard.py`); phase 16 adds
  `np_dashboard.open_manual()` — a full-parity port of the manual, on-demand open
  (`open-dashboard.sh`): rebuild `metrics.js` (best-effort, passing
  `WIKI_NAV`/`WIKI_MERMAID` from the `evaluator.wiki_nav`/`wiki_mermaid` params),
  resolve the URL, `command -v`-gate the opener (`shutil.which` or an existing
  path; a bogus `NP_DASH_OPENER` → `no opener (...) found` on stderr), open
  best-effort, print `opened <url>`. Fail-open: always exits 0. A new top-level
  `cli.py open-dashboard` command dispatches it, distinct from the once-per-boot
  SessionStart hook `cli.py hook open-dashboard`. `np_dashboard.py` is now the
  sole implementation for both paths; nothing sources the retired bash. The bash
  tests (`test_open_dashboard_manual.sh`, `test_dashboard_launch.sh`) are deleted;
  their scenarios are covered by `tests/evaluator/test_np_dashboard.py`
  (host-agnostic + hermetic). `np-dashboard-server.py` (the served-mode HTTP
  daemon) stays.
- **The doctor is now a single in-process Python implementation; `np-doctor.sh`
  retired (phase 15 of the bash→Python migration).** `engine/nervepack_engine/np_doctor.py`
  previously ran only the six deterministic core checks and reported `llm-cli` +
  every adapter capability as **N/A** (the bash-free MCP fallback), deferring to
  `np-doctor.sh` for the full run. It now runs **all 16 capabilities** in-process:
  the core checks gain `llm-cli` (in-process `np_model.complete("ping")`),
  `hook-scripts`, `scheduled-auth-token` (new `np_token_lib.claude_token_status()`),
  and `pii_filter_full`; a new `_adapter_check` runs each host-authored `verify`
  from `adapter.json` (`subprocess.run(verify, shell=True)`, matching the bash
  `eval "$verify"` — bounded to operator-authored config, documented in code).
  `report()` mirrors `np-doctor.sh`'s full-doctor output byte-for-byte (header +
  per-capability lines + MUST-tier exit codes: 1 iff a MUST cap isn't PASS*, 2 if
  the contract is unreadable). Single call path: `cli.py doctor` (new dispatch),
  the MCP `nervepack_doctor` tool, and `np_onboard.py`'s verify step all call
  `np_doctor.report()` in-process — no bash. `np-doctor.sh` and its parity test
  (`test_doctor_parity.sh`) are deleted; `np-token-lib.sh` stays (still sourced by
  `62-install-scheduled-auth-token.sh`). New coverage: `tests/onboard/test_np_doctor.py`.

### Fixed
- **`np_model.py complete()` missed the 2026-07-13 stale-session env-strip fix.**
  `np-llm.sh` strips `CLAUDECODE`/`CLAUDE_CODE_SESSION_ID`/etc. before every
  backend call so a long-lived process (the dashboard server, a backgrounded
  hook) inheriting a stale Claude Code session doesn't get its nested `claude -p`
  calls mistaken for a child of that session ("Not logged in · Please run
  /login"). The bash-free `complete()` port (git-for-windows-free MCP work,
  #38) never carried that strip over — found and fixed while porting `agent()`
  mode in phase 9 of the bash→Python migration. `test_model_parity.sh`
  strengthened to assert non-leakage for both drivers.

- **Dashboard shows no metrics on a fresh clone (split layout).** Root cause: the
  `<engine>/dashboard/data` → `<content>/dashboard/data` symlink bridge had no
  bootstrap step — it was created once by hand during the engine/content split
  migration and gitignored, so every new clone was missing it and the dashboard
  loaded no metrics. Fix: `35-link-dashboard-data.sh` (idempotent bootstrap step,
  numbered between 30-link-skills and 40-sync; later ported to
  `np_link_dashboard_data.py` / `cli.py setup link-dashboard-data` in phase 11)
  creates or repairs the symlink on a fresh clone. A missing bridge is now
  surfaced by `np-doctor.sh` as a WARN on the new `dashboard-data` SHOULD
  capability. Regression test: `test_np_link_dashboard_data.py` (originally
  `test_link_dashboard_data.sh`).

### Added
- **`np-implement-suggestion.sh` ported to Python (phase 10 — the last and most
  security-sensitive script in the bash→Python CLI consolidation)**.
  `np_implement_suggestion.py` (`cli.py implement-suggestion <text>`) faithfully
  replicates every behavior of the bash original: the `NERVEPACK_AGENT` recursion
  guard, the self-healing mkdir-lock (reclaims a stale lock once its owner pid is
  confirmed dead), git-worktree isolation of the agentic pass (the user's
  uncommitted work is never touched, never swept), the engine-repo-first /
  content-overlay-fallback landing logic, `pr`/`direct` mode semantics, and —
  unweakened — the nonce-delimited prompt-injection defense around the untrusted
  suggestion text (2026-06-08 review). Uses `np_model.agent()` (phase 9) as its
  LLM seam, now with a `timeout` parameter added to `np_model.agent()` itself so
  a hung agent still can't wedge the job. `np-mcp-server.py`'s `implement` action
  and `np-dashboard-server.py`'s `/api/implement` route both dispatch to it via
  `cli.py` instead of spawning the retired bash script; `NP_IMPLEMENT`'s
  single-script override contract (used by e2e/unit test stubs) is preserved.
  `test_implement.sh` retargeted to the new entrypoint — 13 scenarios ported
  1:1 (pr/direct modes, dirty-tree isolation, live/stale lock, prompt-injection
  hardening x2, content-overlay fallback, both-repos-miss/not-implementable) plus
  a new genuine-`subprocess.TimeoutExpired` case the bash original could only
  simulate (via a fast-exiting stub), now exercised for real in well under a
  second via an `IMPLEMENT_AGENT_TIMEOUT` test override.
- **`np-llm.sh` `agent` mode ported to Python (phase 9)**, joining `complete` mode
  (already bash-free). `np_model.agent()` mirrors `np-llm.sh agent` for both
  backends — the `claude` backend calls the `claude` binary directly (no `bash -c`
  wrapper, unlike `complete`+`agent` before this), the `local` backend still
  shells `NP_LLM_AGENT_CMD` via `bash -c` when configured. `np_llm_agent.py`'s
  `run_agent()` now calls `np_model.agent()` in-process instead of shelling to
  bash `np-llm.sh agent`; `np-dashboard-server.py`'s suggestion-review pass and
  `np-doctor.sh`'s `llm-cli` smoke check both switched to the Python `complete()`
  path too. `np-llm.sh` stays on disk — its last direct caller,
  `np-implement-suggestion.sh`, isn't ported until phase 10. New parity test
  `test_agent_parity.sh` (byte-identical argv/stdin across both drivers, plus a
  stale-session non-leakage check); `test_np_llm_agent.py` rewritten to mock
  `np_model.agent()` directly instead of stubbing a subprocess.
- **Phase 8 (sourced-lib resolvers) audited and documented as already complete
  on the Python side** — `np_toggle.py`/`np_content.py` (the latter already a
  port of both `np-content-lib.sh` *and* `np-layer-lib.sh`) were built during
  earlier bash-free-MCP work and are parity-locked
  (`test_toggle_parity.sh`/`test_content_parity.sh`), but this wasn't previously
  recorded against the migration's phase numbering. The bash lib files
  themselves remain — retirement is blocked on ~10 other bash scripts (the
  toggle CLI, `open-dashboard.sh`, `np-doctor.sh`, the hook/mcp/skill
  installers, `40-sync-nervepack.sh`) that aren't sequenced in any phase.
  ARCHITECTURE.md now states this explicitly rather than leaving phase 8
  looking silently incomplete.
- **Toolchain bootstrap + the onboard orchestrator ported to Python** (phase 7 of the
  bash→Python CLI consolidation, content-overlay spec
  `2026-07-15-nervepack-python-cli-consolidation-design.md`). `np_bootstrap.py`
  replaces the seven one-time toolchain-baseline scripts
  (`00-apt-baseline.sh`, `00-brew-baseline.sh`, `10-rustup.sh`, `20-claude-plugins.sh`,
  `21-prewarm-serena.sh`, `25-install-pii-deps.sh`, `80-install-vscode-extensions.sh`),
  dispatched as `cli.py setup install-apt-baseline` / `install-brew-baseline` /
  `install-rustup` / `install-claude-plugins` / `prewarm-serena` / `install-pii-deps` /
  `install-vscode-extensions`. `np_onboard.py` replaces `np-onboard.sh` itself
  (`cli.py onboard`) — the full-onboard orchestrator the MCP `nervepack_onboard` tool
  and a bare-CLI onboard share; most of its individual steps (link-skills,
  dashboard-data bridge, every 5x/6x hook installer, the doctor) stay bash for now
  and it shells out to them exactly as before — only the orchestration logic and the
  scheduler-step dispatch (phase 6) are Python. These bootstrap scripts had no
  dedicated tests before (only a syntax/portability scan); `test_np_bootstrap.py`
  (24 cases) and `test_np_onboard.py` (8 cases, translating every case the retired
  `test_np_onboard.sh` covered) are new coverage. Also supersedes ARCHITECTURE.md
  invariant 5 ("bash for glue, Python for parsing/logic") with the migration's
  actual decision, and updates every doc/comment reference to the retired filenames.

- **OS-scheduler installers ported to Python** (phase 6 of the bash→Python CLI
  consolidation, content-overlay spec
  `2026-07-15-nervepack-python-cli-consolidation-design.md`). `np_scheduler_install.py`
  replaces `70-install-memory-{cron,launchd,schtasks}.sh`, dispatched as
  `cli.py setup install-memory-{cron,launchd,schtasks}`. Same six authoritative jobs,
  same schedule, same idempotent-replace semantics on all three backends; the opt-in
  resume-pointer cron (`resume.cron`) moves with it. `np_token_lib.py` is a small new
  standalone port of `np_claude_token_env_prefix` for the cron/launchd installers —
  `install_schtasks` deliberately stays unwired to the token prefix (unverified
  Windows quote-nesting risk, unchanged from the bash original). `np-onboard.sh`'s
  scheduler-install step now dispatches through the CLI instead of running the
  retired `.sh` files. Tests: `engine/setup/tests/nervepack_engine/test_np_scheduler_install.py`
  (32 cases — every case the five retired bash tests covered, plus new coverage for
  `install_cron`'s happy path, which had none before).

- **Critical-path guard** (`engine/setup/np-path-check.py`). Scans docs and skills for
  references to nervepack's `setup/`/`onboard/` scripts and fails on a stale pre-split
  path (`setup/x` where the file now lives at `engine/setup/x`) or an `engine/…` path to
  a file that doesn't exist. Runs in CI via the auto-discovered
  `tests/docs/test_critical_paths.sh` (no workflow change — it rides the `regression`
  gate) and is a step in the install walkthrough (`docs/GETTING-STARTED.md`). Fixes the
  fleet of stale flat-layout path references the engine/content split left behind in the
  `np-core-*` skills, the onboard contract, and `MCP.md`.
- **Team content overlay.** An optional third overlay above your personal content,
  so a team can share a curated baseline of skills, playbooks, strategies, and wiki
  without giving up private per-person memory. Point at it with `NP_TEAM_DIR` (or
  `~/.config/nervepack/team-dir`) and the stack becomes `team > personal > engine`.
  Reads merge with the team winning, and writes stay personal unless you explicitly
  target the team (`np-core-contribute --layer team`). Skills are override-only, and
  the topic layers combine per the `team.merge` param (`override` default,
  `concatenate`, or `team-only`). Metrics stay personal-only by design. Gated by the `team` toggle
  (dormant until a team dir resolves). Complete through Phase 3, so the recall hooks
  (`np-layer-lib.sh`), the dashboard wiki index and learned-counts, and the MCP
  `_tool_recall` all merge across layers.
- **Guided one-line MCP installer** (`engine/bin/nervepack-install` →
  `np-mcp-install.sh`). It prompts for the content/team overlay, registers the server,
  and runs the doctor. Non-interactive falls back to defaults.
- `76-run-refine.sh` and `77-run-compact.sh`: local cron bodies for the refine
  (frontmatter lint + cross-ref audit) and compact (skill dedup + split proposals)
  agents. Default-on, gated by `maintain.refine` / `maintain.compact` toggles.
  Installed idempotently by `70-install-memory-cron.sh` (Linux) and
  `70-install-memory-launchd.sh` (macOS). Run via `np-llm.sh` agent mode —
  provider-agnostic (claude backend or `NP_LLM_AGENT_CMD`), fail-open.
- `maintain` / `maintain.refine` / `maintain.compact` toggle entries in
  `toggles.conf` (default on).

### Changed
- **Merged the `playbooks` + `strategies` memory layers into one `lessons` layer.**
  Each lesson carries a `provenance: failure|success` tag and an *optional* `enforce`
  block, decoupling "enforced vs advisory" from "failure vs success" (a proven success
  can enforce; a minor failure can stay advisory). `playbook-guard.sh` → `lesson-guard.sh`
  (gated on the `lessons` toggle + the `lessons.enforce` param); `playbook-recall.sh` +
  `strategy-recall.sh` collapse into one provenance-framed `lesson-recall.sh`; the
  `playbooks`/`strategies` toggles become one `lessons` toggle. Every consumer — the
  layer resolver, hook installer, graduation detector, dashboard learned-counts (split by
  provenance), MCP recall/resources, and the maintain-agent write path — is repointed to
  `memory/lessons`. **Rollout — existing overlays need a one-time migration:** run
  `python3 engine/setup/np-migrate-lessons.py <your-content-overlay>` once to convert
  `memory/{playbooks,strategies}` → `memory/lessons` (lossless: `enforce` blocks and
  bodies are byte-preserved; idempotent; fail-closed on a malformed entry). Until an
  overlay is migrated, `lesson-guard`/`lesson-recall` read an absent `memory/lessons` and
  stay dormant.
- **Canonical content layout.** The three agent-owned layers moved under one
  `memory/` root (`memory/{episodic,playbooks,strategies}/`), and sources now live
  co-located inside their topic folder (`wiki/topics/<topic>/`) instead of a
  top-level `sources/` dir. Concepts are folders under `wiki/concepts/<concept>/`,
  and the old `wiki/entities/` merged into topic folders. A single resolver
  (`np_layer_dir`/`np_layer_roots`) owns the `memory/<layer>` subpath so every
  reader (recall hooks, playbook guard, aggregate, dashboard, MCP) agrees. The
  `nervepack-content-example` overlay ships in this layout, and
  `tests/content/test_example_layout.sh` guards against drift.
- **MCP surface runs bash-free.** In-process Python ports of the toggle, content,
  layer-recall, doctor, sync, model, scrub, capture, and evaluate paths let every
  MCP tool run without Git-bash on Windows (agent-mode `flush`/`maintain` refuse
  cleanly on a bash-free host). Each port is parity-locked to its bash original by a
  byte-identical A/B test, and `NP_MCP_PURE_PYTHON=0` still falls back to the bash
  scripts. The bash-free Windows CI lane is now a required merge gate. Bash stays the
  source of truth for the hot-path hooks and crons.
- `agents/np-flow-scheduled-refine.md` and `agents/np-flow-weekly-compact.md`
  genericized: removed hardcoded repo name, "Anthropic cloud (CCR)" assumption,
  and residual personal framing. Prompts now read correctly whether run by a local
  cron, a cloud routine, or an OSS runner.
- `70-install-memory-cron.sh` and `70-install-memory-launchd.sh` extended to
  install/remove the 76/77 entries idempotently.
- `engine/onboard/capabilities.json` `scheduled-maint` updated: accept/hints
  include 76/77; notes optional cloud/OSS offload → issue #16.
- `agents/README.md` updated: refine/compact are default-on local crons; cloud
  routine setup moved to an "optional offload" section.

## [0.1.0] - 2026-06-19

The first public release of the nervepack engine.

### Added
- Engine and content seam (`NP_CONTENT_DIR`). The harness runs against a user-supplied
  content root, defaulting to the repo root for backward compatibility.
- Host-neutral onboarding contract (`engine/onboard/`). `capabilities.json`, per-host
  adapters, the `np-doctor.sh` verifier, and the `np-core-onboard` skill.
- Backend-neutral LLM seam (`np-llm.sh`, `NP_LLM_BACKEND`: claude, goose, ollama, custom).
- MCP server (`engine/setup/np-mcp-server.py`, `engine/bin/nervepack-mcp`) that exposes
  nervepack's knowledge to any MCP-speaking client.
- Feature-toggle system (`engine/setup/toggles.conf`). Every runtime feature is
  on/off-able.
- Core skills (`np-core-*`) and workflow agents (`np-flow-*`).
- The performance dashboard and the session evaluator.
- Stranger-facing docs: `docs/GETTING-STARTED.md` (a first-time-user walkthrough) and
  `engine/onboard/MCP.md` (the MCP distribution reference — config block, tool list, and
  write-gating).
- Pre-publish snapshot gate (`publish/np-publish-snapshot.sh` + `publish/PUBLISH.md`).
  Exports a single git ref to a history-free tree, scans it, and refuses if anything is
  found. It never pushes. The public release stays a deliberate, human-gated step.
- LAN-IP (RFC1918) rule in `np-publish-scan.py`. Bare private addresses (a real home or
  office box) are now blocked. Loopback (`127.0.0.1`) and doc/public ranges are not.

### Changed
- Design specs and plans now live in the content overlay
  (`$NP_CONTENT_DIR/docs/superpowers/{specs,plans}/`), not the engine. The engine
  carries no `docs/` tree, and a public engine-only clone no longer ships personal
  brainstorm output.
- `np-architecture-freshness.sh` checks the engine's own toggle/feature catalog only.
  The design-spec cross-check is now opt-in through `ARCH_SPECS_DIR` rather than
  scanning the engine tree, since specs are content.
- README de-personalized for an outside reader; the new-machine bringup steps moved into
  `docs/GETTING-STARTED.md`.

### Removed
- The `starter-content/` template. It's replaced by the standalone
  `nervepack-content-example` repo, a filled-in overlay with one worked file in every
  layer (skills, sources, wiki, episodic, playbooks, strategies, metrics, specs).

[Unreleased]: https://github.com/pat-browne/nervepack/compare/v0.1.0...HEAD
[0.1.0]: https://github.com/pat-browne/nervepack/releases/tag/v0.1.0
