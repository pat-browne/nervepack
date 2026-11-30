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
- Run independent work in parallel. Dispatch every worker whose task needs no
  other worker's result in one batch.
- Confirm or correct every worker result before it lands. A report is a claim.
  Rerun its tests and its numbers from the worker's branch. Read the diff
  against the goal. Spot-check the evidence behind each finding.
- Form your own theory first. Before a diagnosis worker reports, read the raw
  evidence and write your root-cause theory and one prediction that would
  refute it. Keep it out of the brief, so the worker is not anchored. Compare
  the two when the report lands, and settle any gap with a test.
- Send a wrong finding or a wrong change back to its worker with the evidence.
  A second failure follows the step-up rule in [[np-flow-speed]].
- Log each correction in the decisions log: the claim, the evidence and the
  fix.
