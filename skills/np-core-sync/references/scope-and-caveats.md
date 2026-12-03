# np-core-sync — what this skill does NOT do, and why it's safe

## What this skill does NOT do

- Does not silently rebase, autostash, or merge-with-strategy. The whole
  point is predictability.
- **Never pushes directly to a protected branch.** `local is N ahead` opens a
  PR (see references/outcomes.md) instead of pushing straight to `origin/main`, for the engine
  and for every content layer alike. Pushing *new* content still happens via
  [[np-core-contribute]] or explicit user ask — unchanged.
- Does not re-run non-hook `engine/setup/*.sh` scripts or `cli.py setup <step>`
  bootstrap steps. If a one-off setup step changed (e.g. `install-apt-baseline`
  added a new package), surface that to the user — only `cli.py setup link-skills`
  and the hook installers (`cli.py setup install-hooks`) auto-run on a fast-forward
  (see references/outcomes.md; #106).
- **Does** edit `~/.claude/settings.json` as a side effect of the fast-forward
  case above (since #106) — if a hook installer's registered command changed,
  the live settings.json is updated in the same sync, no separate step needed.
  Before #106 this was a real gap: a merged hook fix could sync clean while
  settings.json ran the stale command for days (symptom: "we fixed this
  yesterday" for any hook-command change, or unexplained SessionStart delays
  from an un-redirected backgrounded hook). If you ever see that symptom again,
  check the live settings.json hook strings against `engine/setup/hooks.manifest`
  (the sync re-runs `cli.py setup install-hooks`, which registers every row from
  it). Only non-hook setup scripts outside the `[56][0-9]-install-*.sh` glob
  would still need a manual re-run.
- **Does not re-install the OS scheduler** (launchd / schtasks / cron) — that is
  [[np-core-onboard]]'s step 3, or `cli.py setup install-memory-{cron,launchd,schtasks}`.
  The load-bearing gotcha: **sync updates *code* but never rewrites an OS artifact that
  was already installed on disk.** So a pull that fixes the code which *generates* an
  installed artifact — a plist / crontab / schtasks entry, a managed config file — does
  NOT reach the live entry via sync: git pull updates the source, but the stale generated
  artifact persists until it is re-installed. When such a change lands, point *existing*
  machines at `cli.py onboard` (idempotent; it re-runs the scheduler + doctor), not just
  sync. Concrete case: the 2026-07 doubled-`engine/engine`-path fix in the scheduler
  installers left macOS/Windows scheduled-maintenance jobs silently dead until a re-onboard
  regenerated the plists/tasks — a plain sync would have left them broken.
- **The in-process sibling of that gotcha is fixed (#243).** The post-pull steps used
  to run in-process, and `cli.py` imports `np_link_skills`, `np_hook` and
  `np_generate_index` at module scope, before the fast-forward. A pulled fix to one of
  those steps therefore applied only from the *next* sync. Each step now runs as a
  fresh `cli.py setup` process from the synced tree, so a pulled fix applies on the run
  that pulls it. The OS-scheduler caveat above still stands: a process boundary makes
  the *code* fresh, and re-onboarding is still what rewrites an installed artifact.
- **A relink now follows any layer fast-forward (#284).** Skills live in the content
  overlay, but only an *engine* fast-forward used to relink. A new overlay skill stayed
  invisible until the engine happened to move for unrelated reasons, while sync
  honestly reported "up to date". A content- or team-layer pull now relinks too.
- **A run with no fast-forward links nothing.** If a new content skill arrived by some
  other route, sync will not link it. Run `cli.py setup link-skills`. It links the skill
  into `~/.claude/skills` and regenerates both INDEX.md files.
- **A content checkout that is ahead of origin can never fast-forward.** Unpushed cron
  commits cause this, and merged content PRs then never arrive.
  The repair: commit or set aside local work, then run `git merge origin/main`.
  Never rebase and never force. Next run `git diff origin/main HEAD` and read every
  removed (`-`) line. Each one is an origin line the merge dropped. Restore any that local
  work did not mean to delete, then push.
  See [[np-kb-git-gotchas]] for the full recipe.

## Why this is safe across many session starts before cron runs

Because nothing in the auto path ever touches a dirty working tree or
rewrites local history. Your in-progress edits are inert to the hook. The
only autopilot action is fast-forward, which is mathematically a no-op for
divergent state. If the cron and you both edit the same files, the second
session start sees `DIVERGED`, refuses to merge, and waits for you to
invoke this skill interactively.
