# Deploy gates under an orchestrator

A gate is a manual approval job in a deploy pipeline run (ADO environment check
or GitHub environment review). The post-deploy validation loop lives in
[[np-flow-develop]]. These rules cover the approval step itself.

## Validator and critic

- When a Plan job completes, dispatch a validator agent to read the full plan log.
  It returns APPROVE or REJECT with one line per unit. A unit is one Terragrunt
  module directory (or one bundle target) that the job plans and applies on its own.
- Dispatch a separate critic agent to review any APPROVE. It tries to find a
  reason to reject.
- Bring the gate to the user only with APPROVE from both.
- If an agent times out, errors, or the critic disagrees, the gate stays pending.
  Report it to the user as `waiting on me` with the agent's last output. Never
  approve on a partial verdict.
- The validator reads the change-detection job log, not the diff. A diff-based
  guess of what a run will deploy or skip can be wrong.
- A gate stuck pending: read the run's timeline (`az pipelines runs show` or
  `gh run view`) for the waiting job and its check, then the validator output.

## Readiness inventory and live check

"Gates passed" does not mean the feature works. A rollout plan opens with a
readiness inventory, one per environment.

- Cover five layers: code, infra, secrets, app settings and data.
- The data layer is upstream job health, DB roles, grants, and access or
  feature flags. Gates rarely cover it. To check it, list the roles, grants
  and flags the feature path needs, then read each one's live state in that
  environment.
- A deferred step lists its known blockers. If nobody checked, write
  "readiness not checked". Never leave the deferral bare.
- Report each environment in two parts. "Deployed" means the code reached it.
  "Live" means the user path works.
- Before a gate on a feature fed by a pipeline, read that pipeline's last 24
  hours of runs in the target environment. A job that fails every run blocks
  the feature even when the deploy is green.
- Each validator also answers: what still stops the feature path in this
  environment? Scoping a validator to the diff misses end-state blockers.

## Queued runs

- Before reporting a gate, list runs for that pipeline and branch
  (`az pipelines runs list --branch <ref>` or `gh run list --branch <ref>`).
- More than one active run is a flag. Name the extra run id in the gate report
  to the user, and record it in the ledger. Reject it if it planned during the
  apply, since its plan is stale. No alert or webhook fires: the report is the signal.

## Rejecting a manual-validation gate

A `ManualValidation` gate has no approval record on the build. Reject it, do not
cancel it. Repo-specific detail lives in your content overlay.

1. List pending gates. Match yours by its instructions text (branch, commit):
   `az rest --resource 499b84ac-1321-427f-aa17-267ca6975798 --method get --url "https://dev.azure.com/<org>/<project>/_apis/pipelines/approvals?state=pending&api-version=7.1"`
2. PATCH the same URL without `state=pending`, with this body:
   `[{"approvalId":"<id>","status":"rejected","comment":"<reason>"}]`

`499b84ac-1321-427f-aa17-267ca6975798` is the Azure DevOps resource ID. It is the
same in every tenant. A 401 means the `az` login expired. A 404 means a wrong org
or project.

A rejected gate turns the run and any mirrored GitHub check red. To clear it,
requeue the same commit with each deploy parameter set to its skip value:
`az pipelines run --id <pipelineId> --branch <ref> --commit-id <sha> --parameters <name>=<skip-value>`
The pipeline YAML's `parameters:` block lists the names and allowed values.

Read the change-detection job's log in the new run. It must report nothing to
deploy, so the run has no gate. If it reports changes, cancel the run and fix
the parameters.

## Push freeze

- The freeze is a brief rule, not a hook or branch protection. Every worker brief
  says: no pushes while a deploy on your branch is pending or running.
- When a gate opens, send each worker on that branch one message: freeze pushes.
- A worker that must push asks the orchestrator first and waits.
- Lift the freeze by message after the environment validates. Nothing lifts it
  automatically.

## Order and trunk fixes

- Approve the infra gate before the bundle or app gate.
- A fix that lands on trunk while a branch is mid-deploy is cherry-picked onto that
  branch. Never deploy trunk over the in-flight branch's environment.

## Paired changes

Merge the verifier before the producer: the API that verifies tokens lands in trunk
first, then the client that mints them. A client deployed first fails with 401
until the API catches up.

## Proving jobs after a deploy

- In dev and qa, run the jobs the change touched and check they succeed.
- In prod, a job counts as proven only after a scheduled run succeeds. Never start
  prod jobs to prove a deploy.

## One branch per repo per ticket

A worker brief is the task prompt the orchestrator sends each worker session. Every
brief names one feature branch per repo for the ticket.

- Each dev deploy is a PR from the feature branch into the integration branch, squash-merged.
  Resolve any conflicts in that PR.
- Never merge the integration branch into the feature branch by hand. It pulls other
  tickets' work into the main-branch PR.
- Once proven in dev, the same feature branch merges into the main branch.
  Before opening that PR, check `git diff --stat origin/<main>...HEAD` shows only this ticket.
- Never cut a new branch per dev deploy (for example `fix/<ticket>-<topic>`).
  Each new branch carries only part of the ticket, so no single branch holds all of it.
- Before opening that pull request, the orchestrator checks the ticket ID matches `^[0-9]+$`
  (`29612`, not `AB#29612`). It then lists the ticket's remote branches in each repo with
  `git branch -r --list "*<ticket-id>*"`. The quotes stop the shell expanding `*`.
- An extra branch is any listed branch other than the ticket's one feature branch.
- If the list command fails, or an extra branch shows up, the orchestrator does not open
  the pull request. It reports the exact branch names or git's error text to the user in chat.
