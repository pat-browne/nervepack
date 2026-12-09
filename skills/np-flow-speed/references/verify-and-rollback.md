# Verify failure and rollback

A failed check means diagnose with the deploy output and the live
response, never retry silently, then fix forward or roll back and say which.

To roll back, use the repo's procedure or revert the merge commit, redeploy,
and pass the same live check. If the check still fails after rollback, or
the rollback fails, stop and surface it to the user as a hard limit.

## Deployed versus live

"Deployed" means the code reached the env. "Live" means the user path works
there. A health route or a 200 on a neighbouring page proves only the first.
Call the feature's own path, such as the endpoint or job the change serves.
Before calling an env live, check its data layer: upstream job health, DB
roles, grants and access flags. The full readiness inventory is in
[[np-flow-orchestrate]] references/deploy-gates.md.
