# 2a. Durable → nervepack (full steps)

First make sure the checkout is current. A stale one hides the skill you would
extend and forks the repo.

Read the sync status. Only `up to date` allows the capture.

```bash
cat ~/.cache/np-core-sync-status
```

For any other content, or a missing or empty file, run the sync and read the
status again. See [[np-core-sync]].

```bash
python3 "${NP_DIR:-$HOME/Code/nervepack}/engine/nervepack_engine/cli.py" sync exit
```

If the sync exits nonzero or the status is still not `up to date`, stop. Tell
the user "Cannot capture: checkout is stale." Quote the status line and the last
lines of the sync output, and ask how to proceed. Do not edit skills on a stale
tree.

Then delegate to [[np-core-contribute]]. Follow its full protocol: preflight for other
writers, sync first, check `INDEX.md`, pick the right skill (extend over create),
write the edit, regenerate index, diff, commit, then push.
Content (overlay) captures need no approval. Push them straight to main. If the content
repo requires a PR, merge it once its checks pass.
Engine edits always go by PR, merged once checks pass.
A non-fast-forward push: `git pull --rebase`, then push again. A rebase conflict stops the
capture: resolve it by hand, as np-core-contribute describes. Never force-push.

The preflight is not optional. Both repos are one working tree shared with other
sessions and with crons that commit to `skills/`, so a capture that skips it can
absorb another writer's uncommitted work into its commit, or be clobbered by
`skill-maintain`. That skill's § "Concurrency" carries the work-in-place vs
isolate-in-a-worktree decision.

Placement is that skill's job, and it resolves the path from the layer's own
layout. This skill never picks a directory.
