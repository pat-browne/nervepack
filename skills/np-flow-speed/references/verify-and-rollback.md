# Verify failure and rollback

A failed check means diagnose with the deploy output and the live
response, never retry silently, then fix forward or roll back and say which.

To roll back, use the repo's procedure or revert the merge commit, redeploy,
and pass the same live check. If the check still fails after rollback, or
the rollback fails, stop and surface it to the user as a hard limit.

## Deployed versus live

"Deployed" means the code reached the env. "Live" means the user path works
there. A health route or a 200 on a neighbouring page proves only the first.
Exercise the feature path: one real request through the feature's own route
that returns real data. A 200 with an empty or masked body does not count.
Before calling an env live, check its data layer: list the roles, grants and
flags the path needs, then read each one's live state in that env. The full readiness inventory is in
[[np-flow-orchestrate]] references/deploy-gates.md.
