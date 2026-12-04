# 2d. Fan the capture out to every agent and session (full protocol)

Not optional, and not only for orchestrators. Run it before you push anything.
List every agent or session this session spawned: running, finished and errored ones. Skip crons and unrelated sessions.
Send each one message: the session tool `send_message` for a desktop session, or the
standalone `SendMessage` tool, which messages a spawned agent or teammate by id.
Request text: "Run
/np-core-capture-learning now. Preflight first. Write and commit locally, never push. The orchestrator pushes. Reply with one
`Captured:` line."

Wait for replies until the user's next message, never longer.
Review each agent's commit diff before pushing it. A clean commit touches only the files its `Captured:` line names.
It adds a learning not already on main, and it rebases without conflict.
Push every clean agent commit together with yours, in one push.
Drop a duplicate. Leave a conflicting or out-of-scope commit unpushed.
Agents lost when the conversation was summarized (context compaction) cannot receive messages.

Each agent gets one result: `captured <sha>`, `dropped (duplicate)`, `blocked (conflict)`, `no capture` (no reply or error) or `unreachable` (lost to compaction). Do not retry.
