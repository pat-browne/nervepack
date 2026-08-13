---
name: np-core-contribute
description: Capture a new durable learning (rule, preference, plugin choice, environment quirk, useful command) into the correct nervepack file. Use when the user says "remember this in nervepack", "save to nervepack", "add this to my AI context", "save this to the team layer", or whenever you notice a fact worth keeping across sessions.
---

# np-core-contribute

The protocol for writing a new piece of context into nervepack so it survives
across sessions and machines.

## When to invoke

- Explicit user request: "remember this in nervepack", "save this", "add to nervepack"
- You notice a fact worth keeping: a stable preference, a non-obvious
  environment quirk, a useful command pattern, a recurring rule the user
  has stated twice or more
- After a substantial troubleshooting episode whose lesson would help future
  sessions

## Don't write to nervepack when

- The fact is session-scoped (current task, in-progress decision) — that
  belongs in the conversation, not the repo
- It's already documented in an existing skill (update instead of duplicate)
- It's a secret or credential
- It's project-specific — it belongs in that project's own `CLAUDE.md`

## First: which repo + layer?

Nervepack is split (`docs/ARCHITECTURE.md` § "Content seam"):

- **engine** (`~/Code/nervepack`) — machinery only, PII-clean: `np-core-*`/`np-flow-*`
  skills, `engine/setup/`, `agents/`, its own docs.
- **personal content overlay** — the default target for domain knowledge
  (`np-kb-*`/`np-env-*` skills, `wiki/`, `sources/`). Resolve it:
  `CONTENT="$(python3 ~/Code/nervepack/engine/nervepack_engine/np_content.py content_dir)"`
  (single-repo layouts resolve to the engine root, so the same paths work).
- **team overlay** — only for a shared team convention ("save to the team layer",
  "this is a team rule", `--layer team`): resolve with `np_content.py team_dir` (same resolver).
  If that errors, STOP and tell the user the team layer isn't configured
  (`NP_TEAM_DIR` / `~/.config/nervepack/team-dir`) — never silently fall back to
  personal. Team overlays have the same shape; relink/index are team-aware.

`team.merge` governs read-time merging only; this gate controls *where the
write lands*. Below, `$REPO` = the root you picked.

## Decision tree: where does this go?

Classify the learning as one **kind**. The kind is the engine's vocabulary; the
*path* comes from the layer's own layout (step 3), never from this table.

| Kind of learning | Kind | Where |
|---|---|---|
| Personal coding rule | `skill` | extend `np-kb-coding-rules` |
| Environment / toolchain detail | `skill` | extend the matching `np-env-*` skill |
| Claude plugin choice or rationale | `skill` | extend `np-env-claude-plugin-stack` |
| New cross-cutting how-to the user will hit again | `skill` | a new skill (engine only for machinery) |
| Curated technical reference (version-pinned spec, RFC, official docs) | `reference` | **invoke ingest protocol** (see below) |
| Synthesis of a topic or concept | `knowledge` | pick the variant the layer declares |
| Recurring AI-agent prompt | `prompt` | the layer's prompt route |
| Bootstrap step (re-runnable) | — | Engine: `engine/setup/NN-name.sh` |
| Repo workflow / protocol | — | Engine: `CLAUDE.md` (this is the AI manual) |
| Roadmap / deferred-work item — for nervepack itself | `roadmap` | Engine: `docs/ROADMAP.md` |
| Roadmap / deferred-work item — for a pointed-to project (local-llm, example-site, …) | `roadmap` | that project's `ROADMAP.md` if it has one; else its `np-kb-<project>` pointer skill's **Roadmap** section (look + contribute there) |

When in doubt, prefer **editing an existing skill** over creating a new one.
Skills with overlapping descriptions are worse than one slightly bigger skill.

**Classify by layer first** — behavioral/how-to → a *skill*; knowledge → the
*wiki*; deferred work → a *roadmap row only* (a roadmap is not a knowledge
drawer). Cross-link related nodes across trees. Full rules, the skills-vs-
sources test, and the cross-tree lookup: references/classification.md

## Steps

1. **Sync first.** Invoke [[np-core-sync]] to avoid creating a fork.
2. **Check the merged INDEX before writing.** The single most important step
   for avoiding duplicate skills from disparate sessions/repos:
   ```bash
   cat "$CONTENT/INDEX.md"   # merged engine+overlay index (engine INDEX.md lists engine skills only)
   ```
   Scan the descriptions for your topic / trigger / artifact keywords. If an
   existing skill overlaps meaningfully (same topic, overlapping "use when…"
   triggers, or similar artifact class), **extend that skill** instead of
   creating a new one. When in doubt, prefer extend.
3. **Resolve the target path.** Classify the learning as one kind from the table,
   then ask the layer where that kind lives:
   ```bash
   python3 ~/Code/nervepack/engine/nervepack_engine/cli.py layout route \
     --layer personal --kind knowledge --variant concept --value name=<name>
   ```
   It prints one path relative to the layer root. When it reports that the kind
   needs a variant, the message lists each variant with the layer's own rule for
   choosing. When it reports no route for the kind, invoke [[np-core-layout]] to
   add one, then retry. Never invent a directory, and never hardcode one here.
   (Or reuse the existing skill identified in step 2.)
4. **Write the update.** For an existing skill: minimal surgical edit. For
   a new skill: include `---` frontmatter with `name:` and `description:`.
   The description must say WHAT it teaches and WHEN to use it — specific
   enough that step 2 will work for the next contributor. Before moving on,
   run the draft through [[np-flow-concise-output]] — SKILL.md bodies and
   wiki/sources pages are explicitly in its scope, and it catches the padding
   this protocol otherwise ships straight into a durable file.
4b. **Guarantee an inbound link.** A page nothing links to is a page nobody finds.
   Add a `[[wikilink]]` from a related page or the index (use a relative path when
   the layout's `links` is `path` — `cli.py layout show` reports it). Directory
   position is human convenience; the link and `INDEX.md` are the real contract.
5. **New engine skill only:** append `./skills/<name>` to the `skills` array
   in the engine's `.claude-plugin/plugin.json`. Overlay skills are picked up
   by the relink alone.
6. **Relink + regenerate INDEX:** `python3 ~/Code/nervepack/engine/nervepack_engine/cli.py setup link-skills`
   (handles new skills in every layer, prunes dangling symlinks, and re-runs
   `cli.py setup generate-index`).
7. **Diff:** `git -C "$REPO" diff` — show the user.
8. **Commit** with conventional subject (see `AGENTS.md` § "Commit conventions",
   also gated by [[np-flow-concise-output]]),
   staging explicit paths (never `-A` — a cron or second session may share the tree):
   ```bash
   git -C "$REPO" add <changed paths>
   git -C "$REPO" commit -m "skill(<name>): <what changed>"
   ```
   No LLM attribution trailer — see `AGENTS.md` § "Commit conventions".
9. **Ask before pushing.** Push is the action that affects another machine.
   Default to `git -C "$REPO" push` only after the user confirms — unless
   they've said "auto-push" or this run was invoked from a scheduled agent
   (which has a standing mandate; see `agents/np-flow-scheduled-refine.md` and
   `agents/np-flow-weekly-compact.md`).

## Ingest protocol (when target is `sources/`)

If step 3 routes the contribution to `sources/<topic>/`, do not silently
write the file. Full steps: references/ingest-protocol.md

## Conflict policy

If the push is rejected as non-fast-forward:
1. `git -C "$REPO" pull --rebase --autostash`
2. If conflicts: surface them to the user; do not auto-resolve content
   conflicts in `SKILL.md` files (those are user intent).
3. Retry push.

## Size budget — keep skills lean

Soft cap: **~6 KB per `SKILL.md`**. Hard limit: 8 KB (enforced daily by
`engine/setup/np_skill_maintain.py`, dispatched via `cli.py cron skill-maintain`). Body carries the *decision*;
`references/*.md` carries the detail (read on demand).
Full guidance: references/size-budget.md

## Anti-patterns

- **Don't write to memory** (`~/.claude/projects/.../memory/`) for things
  that should live in nervepack. Memory is session-scoped; nervepack is durable.
- **Don't put domain knowledge in the engine.** `np-kb-*`/`np-env-*` skills,
  wiki, and sources belong in the content overlay; the engine is machinery-only
  and PII-clean.
- **Don't create a skill per fact.** Aggregate related facts into one skill.
- **Don't create a new skill without checking the merged INDEX.** Duplicates
  from parallel sessions are the failure mode this protocol exists to prevent.
- **Don't edit `archive/`** — that's the immutable history.
- **Don't include the user's email, tokens, or hostnames** in skills — those
  are environment-specific and should be parameterized or omitted.
