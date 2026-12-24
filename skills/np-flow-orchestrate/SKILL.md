---
name: np-flow-orchestrate
description: 'Use when several tickets of one kind of work should run at once, each in its own session and worktree, with one coordinator driving them. Triggers: "orchestrate my tickets", "run these tickets in parallel", "be my orchestrator", "/np-orchestrate".'
---

# np-flow-orchestrate

One coordinator session drives many tickets and writes no code. Each ticket gets
its own child session and worktree, running the repo's dev flow. The user plans
inside each child. The coordinator runs the loop and pings the user only when
needed.

Announce: "Using np-flow-orchestrate."

## Setup (desktop app)

1. Start the coordinator in a worktree session.
2. Paste the prompt (references/coordinator-prompt.md), with the category of work filled in.
3. The coordinator lists the user's tickets and waits for a reply.

Then, for each chosen ticket:

1. Call `start_session` once, with a model. The brief names the ticket.
2. The brief tells the child to run the repo's plan/work entry point in its own
   worktree: [[np-flow-develop]], or the repo's own factory when it has one.
3. Paste the prime, capture and approval blocks from `np-core-dispatch`
   references/nervepack-context.md into every brief. Each child recalls related
   nervepack context first and captures at each milestone.
4. Talk to children with the session tools (`send_message`, `get_session`,
   `list_sessions`).

## The prompt

Paste the coordinator prompt, with the category of work filled in. Full text: references/coordinator-prompt.md

## Worker models

The coordinator is top tier. It plans and decides, and does no worker task
itself. This section owns the rule for every coordinator, including
[[np-flow-speed]] and [[np-core-dispatch]].

- Never let a worker inherit your model. Set one on every subagent and every
  separate session you start.
- Pick the cheapest model that fits: Haiku for lookups and mechanical steps,
  Sonnet for implementation, research and review. The table is in
  [[np-flow-speed]].
- When the host's session-start tool takes a model argument, always pass it.
  An omitted argument inherits yours. If the tool offers no model argument, as
  with a forked session, start a fresh session or a subagent that takes one.
- Ticket children plan and implement, so start them on Sonnet unless the user
  names another model.
- A worker sends a hard call back as a decision request: the options and its
  pick. You decide, tell the worker, and record the call in the ledger.

Parallel dispatch, result verification, your own theory first, and logging
corrections: references/worker-verification.md and references/worker-models.md

## Close-out: capture, then archive

This section owns the rule for every coordinator, including [[np-core-dispatch]]
and [[np-flow-speed]]. A child that met its stated goal and sits idle gets closed
out, never left open. Confirm the goal from evidence, send it
[[np-core-capture-learning]], check the capture landed, confirm a clean pushed
worktree, then archive and mark its ledger row `done`. A child that ends on a
gate or question with no capture report stays open as `waiting on me`.

Full steps: references/close-out.md

## The loop

Bring these to the user:

| Child reports | Coordinator does |
|---|---|
| Plan ready | Summarize it with a recommendation. Relay only the user's words back. |
| Scope, security or customer-facing question | Queue it as one decision. |
| Risky merge | Ask for approval after your own checks. |

Handle these yourself:

| Child reports | Coordinator does |
|---|---|
| "Ready to merge" | Read the diff, the merge gate and CI yourself. |
| Small technical call | Decide, tell the child, list it in the next update. |
| Stuck or silent (ended its turn with no message to you) | Read its transcript and PR before you call it blocked. |
| Asked a question in its own session, not by SendMessage | Relay it to me. Send my answer to the child by SendMessage, and remind it to use SendMessage next time. If your SendMessage errors too, tell me and post the answer as a new prompt in the child's session, which wakes it. |
| Done, failed or ended with no `Captured:` line | Send it one message: run /np-core-capture-learning now. A session already gone gets a Haiku agent that captures from its transcript. |

Several decisions pending? Ask the most blocking one. Keep the rest in the
ledger as `waiting on me`.

## Blocked is not idle

When a worker waits on a review, a gate, CI or a person, start every independent task now. Give each one its own session or a subagent. Only the blocked step waits.

Dispatch subagents for checks that do not depend on the blocked step. Never end a turn waiting while other work can run.

## Cross-session decisions

Children decide things that bind each other. The coordinator carries every such decision across.

- Keep `decisions-register.md` in the coordinator's notes folder. Create it on the first cross-session decision.
- It holds two markdown tables. Decisions: decision, owner, who decided it, sessions affected.
- Conflicts: the clash, your call, and its status (open, sent, closed).
- On every child report, check whether a decision touches another child's area. If so, send it before that child builds on it.
- Send it by SendMessage, with the register's full path. If the send errors, post it as a new prompt in the child's session.
- A row still `sent` at your next update goes to the user as unconfirmed.
- Mark the row sent when it goes, and closed when the child confirms. The register is the audit trail.
- Every brief tells the child to read the register before it designs.
- Every brief tells the child to report a cross-cutting decision before it builds on it.
- A conflict the user owns goes to the user as one decision. Log your own small calls in the conflicts table too.

Example: one child picked the Postgres role from a token claim, while the API PR and the ADR used a field mask. The register caught it before a third design was built.

## Sharing files the user can open

The app opens a file only inside the coordinator's own folders. A link into a child's notes folder shows "outside this session's folders".

- Send every draft awaiting approval with SendUserFile, rendered. A bare link is not enough.
- To link a child's file, copy it into the coordinator's notes folder first. Link the copy only after the copy command succeeds.
- Never copy a file that holds credentials, keys, tokens or customer data. Summarize it instead.
- Link PRs, runs and tickets by full URL.

## Before a worker PR merges

The coordinator dispatches these and relays every link:

- A code review (`/code-review`) in read-only subagents, one per PR or repo.
  Hard blocks go back to the worker. Fix each Soft warning or give a reason.
- [[np-kb-testing-ci]]: confirm a CI gate runs on the PR. No CI is no gate: tell the user.
  On the PR branch, run `git merge --no-commit --no-ff origin/<PR target>`, tests,
  and `git merge --abort`. A conflict goes to the worker. Other failures go to
  the user. Give the user every check and deploy link.

## The ledger

Keep one memory file with a row per ticket, with states `paused`, `waiting on
me`, `in progress`, `done`. After a compaction, read the ledger first. A row
cannot move to `done` while its `captured` column says `no`.

Columns and capture checks: references/ledger.md

## Every update to the user

1. Needs you: one decision, recommendation, trade-off.
2. In progress: one line per ticket.
3. Done: ticket, PR, merge state.
4. Calls I made: one line each, with the reason.

Form follows [[np-flow-concise-output]].

When a child's work reaches a deploy pipeline, the orchestrator owns its approval
gates: validator and critic, queued-run checks, and the push freeze. Read
references/deploy-gates.md before approving any gate.

## What this is not

- Not [[np-core-dispatch]]. Dispatch hands one task to one agent. This runs a
  fleet of user-planned tickets.
- Not [[np-flow-speed]]. Speed mode removes check-ins for one deliverable. The
  orchestrator keeps the user on every plan and risky merge.
- Not a coding session. A coordinator that edits code has stopped coordinating.
- Not a way past the repo's `CLAUDE.md`. Deploy rules still bind every child.
