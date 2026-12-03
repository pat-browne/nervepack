# Worker brief checklist

Add these to every brief for a repo-editing worker.

- **Format only touched files.** Name the files. An unscoped repo-wide formatter
  run once rewrote 337 unrelated files.
- **Set up the env.** A fresh worktree has no venv or installed deps. Name the
  step that provisions them, such as the repo's setup script.
- **Report red then green.** The report shows the failing test run before the
  fix and the passing run after. A missing red run needs a stated reason.
- **Confirm every push.** After pushing, run `git ls-remote origin <branch>` and
  report the SHA. A reported push has failed to land before.
- **Read the test result before the commit.** Never chain tests, commit and push in one
  command. A worker did, and a failing run still committed and pushed a corrupted file.
  Run the tests, read the result in a separate command, then commit.
- **Assert one match before a scripted replace.** A replace with an empty search string
  inserts text at every position. Assert exactly one match first.
- **Check a "kept everything" merge report.** Verify it with the parent-lines check in the
  content skill `np-kb-git-gotchas`, rule 19b.
