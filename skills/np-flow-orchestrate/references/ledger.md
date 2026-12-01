# The ledger

Keep one memory file with a row per ticket. Columns: ticket, child session,
worktree, PR, state, captured, next action.

States: `paused`, `waiting on me`, `in progress`, `done`. Update the row on every
state change. After a compaction, read the ledger before anything else.

`captured` holds the paths from the child's `Captured:` line, or `no`. A row
cannot move to `done` while it says `no`. Check it before you report a ticket
finished, and again when you close out the whole run, because a child can end
without warning.
