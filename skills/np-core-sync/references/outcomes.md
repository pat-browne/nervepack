# np-core-sync — per-outcome steps

### `up to date`
Report and stop.

### `fast-forwarded N commit(s)`
Show the user `git -C "${NP_DIR:-$HOME/Code/nervepack}" log <prev>..HEAD --oneline` so they see what
landed. The linker already ran inside the script, and (as of #106) so has every
`5[0-9]-install-*.sh` hook installer — a pulled change to a hook's registered
command (e.g. a stdout/stderr redirect fix) reaches `~/.claude/settings.json` in
the same sync, not on some later manual re-install. No further action.

### `local is N ahead`
**No direct push to main — every push goes through a PR.** (Superseded
2026-08-13: the prior standing preference auto-pushed already-committed local
state straight to `origin/main`. That is gone.) Show the unpushed commits
(`git -C "${NP_DIR:-$HOME/Code/nervepack}" log @{u}..HEAD --oneline`), then create a branch,
push it, and open a PR:
```bash
git -C "${NP_DIR:-$HOME/Code/nervepack}" checkout -b sync/<short-sha>-<date>
git -C "${NP_DIR:-$HOME/Code/nervepack}" push -u origin sync/<short-sha>-<date>
gh pr create --repo <owner>/nervepack --fill
```
Report the PR URL. If already on a feature branch (not `main`) with an
upstream, just push it and open the PR from there — no need to branch again.
If `gh` is missing, unauthenticated, or the push is rejected: degrade to the
old plain report ("N commits ahead — not pushed") and surface the specific
failure; never fall back to a direct push. **This only ever happens here**,
in this skill's own interactive steps — never from the background
`SessionStart` hook, which has no model in the loop to make this call and
keeps today's passive report-only behavior for engine, team, and content
layers alike.

### `SKIPPED (dirty)`
Sync drops a dirty `INDEX.md` by itself when it is the only change and its diff
touches table rows only. `link-skills` regenerates those rows after every pull.
A changed heading or prose line may be a hand edit, so sync skips and the status
line names `INDEX.md`. Ask the user which copy is current: keep it (commit it) or
discard it with `git checkout -- INDEX.md`.

Run `git -C "${NP_DIR:-$HOME/Code/nervepack}" status --short`. Show the user. Suggest the right next
step based on intent:
- "I'm done with these changes" → invoke [[np-core-contribute]] to commit + push
- "I'm not done" → suggest `git -C "${NP_DIR:-$HOME/Code/nervepack}" stash`, then re-run sync, then
  `git stash pop`

### `auto-resolved divergence` and `parked`
Sync resolved a divergence by tier (change-specs/feat-tiered-sync-resolution.md).
An `auto-resolved` line needs no action unless commits are left ahead.
A `parked` line names a `wip/<machine>-<stamp>` branch. Diff it against main
and ask the user how to fold it back.

### `DIVERGED`
Shows only with `sync.resolve=off` or when the resolver refused. Surface both sides:
```bash
git -C "${NP_DIR:-$HOME/Code/nervepack}" log @{u}..HEAD --oneline       # local-only commits
git -C "${NP_DIR:-$HOME/Code/nervepack}" log HEAD..@{u} --oneline       # remote-only commits
```
Ask the user how to proceed. Defaults:
- If the divergence is just lint/format from the cron agent on files the
  user also edited → `git -C "${NP_DIR:-$HOME/Code/nervepack}" pull --rebase --autostash` and walk
  conflicts with the user.
- If the divergence is a real edit collision → consider whether the user
  wants to keep both sides; surface the diffs.

**Check the local-only side before calling it noise.** Local-only commits on
`main` are not always leftover work from someone else. Read each one with
`git show <sha> --stat`. A commit dated within the last 7 days, with a
message that names a feature rather than a merge artifact, is a candidate for
this session's own finished, unpushed work. Cross-check it against open
issues with `gh issue list` or `gh issue view <n>` before deciding.

If it turns out to be real, unpushed work: treat local `main` itself as the
source, not the target. Branch from it, push the branch, and open a PR, the
same as the `local is N ahead` case above:
```bash
git -C "${NP_DIR:-$HOME/Code/nervepack}" checkout -B recover/<short-sha>-<date> <local-sha>
git -C "${NP_DIR:-$HOME/Code/nervepack}" push -u origin recover/<short-sha>-<date>
gh pr create --repo <owner>/nervepack --fill
```
Do not push the recovered branch straight to `main` here. That bypasses the
PR gate this same skill enforces for the ordinary `local is N ahead` case.
This is a different scenario from AGENTS.md's own emergency
`git push origin <sha>:refs/heads/main`, which locks in a commit **already
known safe** to protect it from a concurrent reset. Here the commit has not
been reviewed yet, so the PR path is the point, not a step to skip.

**Re-check issue and PR state before trusting a plan doc's last snapshot.**
Remote-only commits can represent an entire wave of a tracked epic landing
through a concurrent agent or session while this one was away. A plan doc
written even a day earlier can be stale in a way `git log` alone will not
flag. Confirm against `gh issue view <n>` before reporting a wave as still
open or resuming "next" work on it.

**Content overlay diverged by cron data.** When every local-only commit is
`evaluator(metrics)` or `skill(maintain)`, and the overlay has unstaged
changes under `memory/resources/`, the crons could not publish. The cron logs
say why: `refused: ... behind origin/main and has uncommitted changes`, then
`push rejected (fetch first)`. The resources drain rewrites the ledger without
committing it, and one dirty file blocks every later rebase.

Show the user both sides and ask whether to merge. On a yes, merge rather
than rebase. Run every step from the overlay root, with
`E="${NP_DIR:-$HOME/Code/nervepack}"` as the engine path. Commit the dirty
ledger first, then `git merge origin/main` and resolve each file by kind. A
conflict in any other file is a real edit collision. Run `git merge --abort`,
tell the user which file collided, and stop.

1. `dashboard/data/metrics.jsonl`: union the lines of both sides, drop exact
   duplicates, sort by `ts`. Some lines are invalid JSON from redaction
   damage, so pull `ts` with the regex `"ts":"([^"]*)"`. Keep those lines
   unchanged rather than dropping them.

2. `memory/resources/<YYYY-MM>.jsonl`: merge by `id`. Keep the earliest
   `first_seen`, the latest `last_seen`, the higher `seen` count (an int
   in `np_resources._valid_record`), and the newer record's `purpose`.

3. `memory/resources/INDEX.md`: render it from the merged month files.

   ```bash
   PYTHONPATH="$E/engine/nervepack_engine:$E/engine" python3 -c '
   import glob, json, pathlib, np_resources
   recs = []
   for f in sorted(glob.glob("memory/resources/2*.jsonl")):
       for l in pathlib.Path(f).read_text().splitlines():
           try:
               recs.append(json.loads(l))
           except ValueError:
               pass  # the engine loader skips bad rows too
   pathlib.Path("memory/resources/INDEX.md").write_text(np_resources.render_index(recs))'
   ```

4. `dashboard/data/metrics.js`: rebuild it.

   ```bash
   python3 "$E/dashboard/build.py" dashboard/data/metrics.jsonl dashboard/data/metrics.js
   ```

5. `INDEX.md` and skill files: `git checkout --theirs <path>`. A local
   `skill(maintain)` split that upstream already made is a duplicate. Delete
   each local reference file that upstream's `SKILL.md` no longer links.

Push once `git diff --name-only --diff-filter=U` is empty. After the next
daily cron run, check the last lines of `~/.cache/nervepack/aggregate-metrics.log`
and `skill-maintain.log` in the same folder. Neither may say `NOT PUBLISHED`. Observed 2026-12-01: 79
cron commits against 186 upstream, all resolved this way.
