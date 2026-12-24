---
name: np-flow-speed
description: 'Use when the user wants a change delivered end to end with no clarifying questions or permission check-ins. Triggers: "speed mode", "/np-speed", "just ship it", "no questions", "don''t ask, just do it".'
---

# np-flow-speed

Speed mode delivers end to end without asking: brainstorm, plan, implement,
test, review, PR, review-bot resolution, merge on green, deploy, verify. It
ends with a decisions log. The hard limits
below still stop and surface.

Announce: "Using np-flow-speed."

## What changes

- No clarifying questions. Pick the most reasonable reading, log it, continue.
- No approval check-ins between phases. Spec, plan and execution choices are
  yours.
- Workers run on the cheapest model that fits. The coordinator only briefs,
  decides and verifies.
- Run the [[np-flow-develop]] phases in order. Tests stay first and the
  deterministic gate still blocks.
- Merge on green when the repo allows a merge without a human.
- Speed mode silences the spec-review ask, for its subagents too (`gates.speed_silent`).
- Speed is not done at merge. It runs the finish line below until the change
  is deployed and verified live.

## Working rules

[[np-flow-develop]] references/working-rules.md applies. Speed mode changes three of them:

- **Queue.** Work the queue to empty without check-ins. A user message mid-run joins the end, unless it blocks the current item.
- **MVP.** You cannot ask before widening scope, so you never widen it. Log each scope idea under "Scope suggestions" in the decisions log.
- **No apologies.** A mistake gets a decisions-log line naming the instruction gap and the fix.

## Model tiering: cheapest model that fits

Speed mode delegates hands-on work to subagents. Each one runs on the cheapest
model that can do its job. The session default is never a worker's model.

| Work | Model |
|---|---|
| Search, file reads, lookups, mechanical edits, running tests, CI checks, git and PR steps, merges, flag flips, branch cleanup | Haiku |
| Implementation, research, debugging, code review, multi-step edits | Sonnet |
| Fresh-eyes review of each change set or stream (one worker's branch) before integration (gets only the diff and the goal) | Haiku |
| Coordination, hard calls, review of the merged branches together, final verification | Coordinator (the session model) |

- Pass a model on every subagent and session. An unset model inherits the coordinator's, the costliest. Rule: [[np-flow-orchestrate]] § Worker models.
- Start each worker at its tier in the table. A worker fails when it reports it could not finish, or its output fails verification.
- A failed Haiku worker reruns once on Sonnet. A failed Sonnet worker goes to the coordinator. If it fails too, surface it to the user.
- Record each step-up in the decisions log.
- The coordinator does no hands-on work a worker could do.
- The coordinator dispatches independent work in parallel. It confirms or
  corrects every worker finding and change before it lands. The rule is in
  [[np-flow-orchestrate]] § Worker models.
- Briefing and supervision follow [[np-core-dispatch]]. The tier split mirrors the model selection policy in `AGENTS.md`.
- Every worker brief carries the prime, capture and approval blocks from `np-core-dispatch`
  references/nervepack-context.md. Workers recall related context first and
  capture at each milestone. The coordinator captures its own learnings before
  the final report, and again at the finish line if the session is still live.

## Parallel runs

Prove the gate green, land the score first (no fixture's score may fall), and check pushes with `git ls-remote`.
Detail: references/parallel-run-lessons.md

Blocked is not idle: while one step waits on a gate, review, CI or a person, run every independent step in parallel. Never end a turn waiting when other work can run.

## The finish line

Opening the PR starts this phase. It ends only when the deploy has landed and
a live check passes. Do not hand back at "PR open" or "merged".

Before a PR is ready or merged, run the review and CI checks in
[[np-flow-orchestrate]] § Before a worker PR merges.

1. **Review bot.** On a repo with the bot ([[np-kb-pr-review-bot]]), wait for
   its review and the responder run. With no bot, or a run that posted
   nothing, use its route B: a read-only reviewer dispatched with [[np-core-dispatch]]. Either way a review happens.
2. **Resolve every thread.** Fix each real finding, then reply with the commit
   and resolve the thread. Resolve repeats and "undefined name" false
   positives with the evidence. Leave a human-decision question open and
   surface it. The bot's threads block merge under
   `required_review_thread_resolution`, and every push can add new ones, so
   re-query the threads after each push, not once. After 3 rounds that add no
   real finding, stop iterating and surface what remains.
3. **Merge on green.** Read `gh pr checks`. Pending, queued or missing is not
   green. If hosted CI cannot run, run the gate locally and say so.
4. **Deploy** by the repo's own recipe (its `CLAUDE.md` and deploy docs), in
   the repo's order, such as backend before site. A deploy runs when the repo
   or the user authorizes it. Otherwise it is a hard limit: stop and surface.
5. **Verify live.** Hit the deployed thing: a health route, a real response,
   the page in a browser, or the new infrastructure's own check. A green
   deploy command is not verification. Retry over a couple of minutes to ride
   out propagation, and log each result.
   A failed check: diagnose, never retry silently, then fix forward or roll back. Steps: [verify-and-rollback](references/verify-and-rollback.md)
6. **Capture.** Run [[np-core-capture-learning]] over every
   verified fact from the run: gotchas, numbers, diagnoses, evaluations.
   Nothing merged is still a trigger. Skipping needs a named KB location per
   learning. List each under `Captured` in the decisions log.
7. **Report** the PR, merge SHA, deploy result and the live check evidence.

## Landing several PRs: one integration branch

Default when two or more reviewed PRs are ready, or CI is the bottleneck:

- Merge them all into `integrate/<date>` off the default branch.
- Resolve conflicts once, then run one local gate and one infra plan.
- Cancel the source branches' queued CI runs, then open one PR.
- Merge it on green and watch the single apply.
- Close each source PR with "Landed in #N" and delete its branch.
- Verify live once for the batch, as in the finish line.

Merge serially only when PRs conflict in meaning or one is too risky to
bundle. Review gate and steps: references/integration-branch.md

## Deferring a hard call

Some calls need higher judgment, such as a costly design fork or two
conflicting specs. A worker never asks the human for these.

It sends the call to the coordinator, the top-tier model running the session,
with the options and its pick. The coordinator decides and logs it. When the
worker is the coordinator, it decides and logs it.

## Hard limits: these still stop and surface

Speed mode never overrides any of these:

1. Harness permission prompts, the sandbox, or safety rules.
2. The repo's `CLAUDE.md`, including deploy rules such as no prod deploys on
   Fridays and all environments or none.
3. Destructive or irreversible actions.
4. Credentials or secrets. The one carve-out is a new-account password: speed mode
   generates it and never asks for or shows it. Steps: references/new-account-password.md
5. Messages sent on the user's behalf.
6. Anything customer-facing.

At a limit, finish all the work that does not cross it. Then stop and surface
the limit as one decision with your recommendation.

A limit is not a deferrable call. The coordinator cannot approve it either.
"Speed mode" or "just ship it" is not an override of any limit.

## The decisions log

Keep it as you go. Hand it back at the end. Sections: Decisions, Stopped at
limits, Captured, Scope suggestions. Template and final-report contents:
references/decisions-log.md

## What this is not

- Not a way past a gate. Tests, CI and the merge gate still decide.
- Not [[np-flow-orchestrate]]. That mode keeps the user on every plan and risky
  merge across many tickets.
- Not [[np-core-dispatch]]. Dispatch supervises one handed-off task. Speed mode
  may use it to run workers.
