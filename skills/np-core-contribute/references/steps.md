# Steps

0. **Preflight for other writers.** `git -C "$REPO" fetch --quiet && git -C "$REPO"
   status --short`. Both repos are one working tree shared with other sessions and
   with crons that commit to `skills/` (`memory-promote` 08:00, `skill-maintain`
   09:15). Clean tree, or dirty only outside your target paths → work in place.
   Dirty **in a path you intend to edit**, or you are a background session, or the
   edit spans several files → isolate in a worktree first. Decision table, the
   `EnterWorktree` contract, and the per-repo relink hazards:
   references/isolation.md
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
   python3 "${NP_DIR:-$HOME/Code/nervepack}/engine/nervepack_engine/cli.py" layout route \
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
6. **Relink + regenerate INDEX:** `python3 "${NP_DIR:-$HOME/Code/nervepack}/engine/nervepack_engine/cli.py" setup link-skills`
   (handles new skills in every layer, prunes dangling symlinks, and re-runs
   `cli.py setup generate-index`). Run it **after your final edit** — it records each
   skill's line count, so regenerating mid-edit ships an `INDEX.md` row that disagrees
   with the file (observed: a trim to get under budget landed after the regen, and the
   commit carried a stale count). Run it in the **primary checkout, never an engine
   worktree** — it would repoint every host skill symlink into the worktree.
   A separate risk applies to any isolated contribution worktree. The raw
   `np_generate_index.py` and `np_link_skills.py` scripts, and `cli.py setup
   link-skills` itself, locate the repo from an argument, then `NP_DIR`,
   then `NERVEPACK`, then the script file's own location. The current
   working directory is never consulted.

   If you run these scripts from a worktree with none of those variables
   set to that worktree's own path, they rewrite the primary checkout
   with no warning.

   First confirm `$REPO`'s value with `echo "$REPO"`. A subdirectory's
   relative path can otherwise mislead. `$REPO` is the primary checkout,
   never the worktree (see the `$REPO` note in `SKILL.md`).

   To check, run `git -C "$REPO" status --short` after any regen.

   Also run `ls -l ~/.claude/skills/`. Confirm every symlink still points
   into `$REPO`, not the worktree.

   `INDEX.md` alone changing, with every symlink still pointing at `$REPO`,
   is the known failure.

   Revert it, in the primary checkout and never the worktree, with
   `git -C "$REPO" checkout -- INDEX.md` (this discards any uncommitted
   changes to that file).

   Anything beyond that is not this known case. That includes another file
   changed, or a symlink now pointing at the worktree.

   For any of those, stop before reverting. Escalate to the user, naming
   the affected paths or symlinks and that the regen ran from a worktree.
   Include `git log --oneline -5` and the `git status --short` output.

   Running unattended, with no user to escalate to: log the affected paths
   or symlinks and the regen-from-a-worktree cause to the job's log, then
   exit non-zero so the job is marked failed.

   From a worktree, set `NP_DIR` to that worktree's own absolute path
   first. For example: `NP_DIR=/path/to/worktree python3
   engine/nervepack_engine/cli.py setup generate-index`.

   A content-overlay worktree needs a different variable. `generate-index`
   resolves the content dir through `np_content.py`, which ignores `NP_DIR`.

   Set `NP_CONTENT_DIR` to the worktree's own absolute path instead:
   `NP_CONTENT_DIR=/path/to/content-worktree python3 .../cli.py setup
   generate-index`.

   Without it, the command silently regenerates the primary content
   checkout's `INDEX.md`, not the worktree's.

   The command gives no warning, so always check. In the primary content checkout
   (the directory `NP_CONTENT_DIR` pointed at before you overrode it, usually
   `~/Code/nervepack-content`), `git diff --stat INDEX.md` must be clean. Then confirm the
   worktree changed: `git -C /path/to/content-worktree diff --stat INDEX.md` must show the update.

   If you're adding a new skill, hand-edit its row instead. Rows sit in
   alphabetical order:
   `| [<name>](skills/<name>/SKILL.md) | <line-count> | <frontmatter description> |`.
   `<line-count>` is the output of `wc -l` on that skill's `SKILL.md`.
   It regenerates `INDEX.md` from *every* skill in the tree, so if another writer has
   uncommitted edits, check `git -C "$REPO" diff -- INDEX.md` and expect only your own
   rows to move. If it carries someone else's, leave `INDEX.md` unstaged and say so.
   **Use that exact verb.** `cli.py` lives at `engine/nervepack_engine/cli.py`, not the
   repo root, and an unrecognised or bare invocation **exits 0 printing nothing** — so a
   guessed verb (`cli.py index`, `cli.py relink`) looks like a successful no-op. Confirm
   by the effect, not the exit code: `INDEX.md` must appear in `git status`.
7. **Diff:** `git -C "$REPO" diff` — show the user. Deliver it as a rendered diff,
   not a description ([[np-flow-deliver-diff]]).
   Confirm each deleted line is intended. An "add via MCP contribute" commit once replaced
   the top 39 lines of an existing wiki concept page with a new topic. A new topic gets its
   own section or page. Apply this check to MCP contribute commits too.
8. **Commit** with conventional subject (see `AGENTS.md` § "Commit conventions",
   also gated by [[np-flow-concise-output]]). Stage explicit paths **and pass the same
   pathspec to `commit`** — a bare `commit` after an explicit `add` still commits the
   whole index, so it captures whatever another session staged:
   ```bash
   git -C "$REPO" add <changed paths>
   git -C "$REPO" commit -m "skill(<name>): <what changed>" -- <changed paths>
   ```
   No LLM attribution trailer — see `AGENTS.md` § "Commit conventions".
9. **Push the overlay without asking.** The private overlay has no CI gate, so
   asking turns a finished capture into an extra round trip.
   The shape, not a script to paste — check every command and handle the
   failures listed below:
   ```bash
   git -C "$REPO" fetch origin main
   git -C "$REPO" rebase origin/main
   git -C "$REPO" push origin HEAD:main
   ```
   The push is a fast-forward when the local branch is `origin/main` plus this
   one commit, which is the normal case for a capture.

   **Every one of those can fail, and dropping the confirmation gate is what
   makes that worth writing down.** Interactively the user is still there; what
   is gone is the prompt that used to make them look. Nothing else announces the
   push, so whatever you report has to carry the outcome.

   - **Rebase conflicts:** list the conflicted paths with `git diff --name-only
     --diff-filter=U` **before** `git -C "$REPO" rebase --abort` — the abort
     clears the rebase state, and with it the record of what conflicted. Name
     those paths in your reply. Never resolve a conflict in someone else's
     capture to get the push through: the commit is already safe on the local
     branch, and an unpushed capture costs one round trip while a wrong
     resolution silently rewrites their content.
   - **Push rejected** (someone landed between the fetch and the push): fetch and
     rebase once more, then push again. Stop after the second rejection and say
     so, rather than looping against a branch another session is writing to.
   - **Push fails on auth or the network:** say which, and leave the commit where
     it is. It is not lost; it is one `git push` away on the next run.
   - **A failed `fetch` stops the run.** Rebasing onto a stale `origin/main` and
     pushing the result is how you overwrite work you never saw.
   - **Report the outcome, and know who is reading.** Name the remote and the
     short SHA on success, the failure and the affected paths otherwise.
     Interactively, your reply is the whole reporting surface — there is no log
     to check and no alert to page. **When you run from a cron or a backgrounded
     hook there is no reply at all**, so write the same line to the job's log
     (`np-core-doctor` § log-patterns), and exit non-zero on a failure so the
     job itself is marked failed rather than quietly clean. The scheduled agents
     in `agents/np-flow-scheduled-refine.md` and `agents/np-flow-weekly-compact.md`
     take this path. Silence reads as success, and a capture nobody pushed is
     one nobody has.

   **Engine changes never direct-push** — `np-core-*`/`np-flow-*` skills and
   anything under `engine/` or `dashboard/` still go through a PR that merges on
   green CI, with a company-neutral message.
