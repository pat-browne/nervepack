"""Tiered, machine-aware resolution of a diverged checkout. See change-specs/tiered-sync-resolution.md."""

import os
import re
import socket
import time

import np_git_publish

GENERATED = ("INDEX.md",) + tuple(np_git_publish.GENERATED)

# Subjects the crons wrote before trailers existed.
_LEGACY_CRON = re.compile(
    r"^(evaluator|promote|refine|compact|episodic|sync|kb-promote|review-watch)\b"
    r"|\(auto\)\s*$")


def machine_id():
    """Short name of this machine. NP_MACHINE overrides it."""
    name = os.environ.get("NP_MACHINE") or socket.gethostname() or "unknown"
    return re.sub(r"[^A-Za-z0-9_-]", "-", name.split(".")[0]).lower() or "unknown"


def trailer_args(source):
    """`git commit` args that stamp the machine and the writer on a commit."""
    return ["--trailer", "Np-Machine: %s" % machine_id(),
            "--trailer", "Np-Source: %s" % source]


def _git(repo, *args):
    return np_git_publish._git(repo, *args)


def commit_source(repo, rev):
    """'cron' or 'human' for one commit. No trailer: judge by subject."""
    rc, out, _ = _git(repo, "log", "-1",
                      "--format=%(trailers:key=Np-Source,valueonly)%x00%s", rev)
    if rc != 0:
        return "human"
    trailer, _, subject = out.partition("\x00")
    trailer = trailer.strip().lower()
    if trailer:
        return "cron" if trailer.startswith("cron") else "human"
    return "cron" if _LEGACY_CRON.search(subject.strip()) else "human"


def _commit_time(repo, rev):
    rc, out, _ = _git(repo, "log", "-1", "--format=%ct", rev)
    try:
        return int(out) if rc == 0 else 0
    except ValueError:
        return 0


def _last_touch(repo, base, path):
    """Newest commit on base that touched path, or base itself."""
    rc, out, _ = _git(repo, "log", "-1", "--format=%H", base, "--", path)
    return out if rc == 0 and out else base


def pick_side(local_src, origin_src, local_time, origin_time):
    """'origin', 'local', or None when a person must decide."""
    if local_src == "cron" and origin_src == "cron":
        return "local" if local_time > origin_time else "origin"
    if local_src == "cron":
        return "origin"
    if origin_src == "cron":
        return "local"
    return None


def _resolve_file(repo, base, path, replaying):
    """Resolve one conflicted path mid-rebase. (ok, tier).

    In a rebase, --ours is origin and --theirs is the replayed local commit.
    """
    if path in GENERATED:
        return _git(repo, "checkout", "--ours", "--", path)[0] == 0, 0
    if path.endswith(".jsonl"):
        return np_git_publish._resolve(repo, path), 1
    origin_rev = _last_touch(repo, base, path)
    local_src = commit_source(repo, replaying)
    origin_src = commit_source(repo, origin_rev)
    side = pick_side(local_src, origin_src,
                     _commit_time(repo, replaying), _commit_time(repo, origin_rev))
    if side is None:
        return False, 4
    tier = 2 if local_src == origin_src else 3
    flag = "--ours" if side == "origin" else "--theirs"
    rc = _git(repo, "checkout", flag, "--", path)[0]
    if rc != 0 and side == "origin":
        rc = _git(repo, "rm", "-q", "--", path)[0]  # origin deleted it
    return rc == 0, tier


def _park(repo, base):
    """Save local commits on a wip branch, push it if we can, reset to base."""
    branch = "wip/%s-%s" % (machine_id(), time.strftime("%Y%m%d-%H%M%S", time.gmtime()))
    if _git(repo, "branch", branch, "HEAD")[0] != 0:
        return None, False
    pushed = _git(repo, "push", "-q", "origin", "%s:refs/heads/%s" % (branch, branch))[0] == 0
    _git(repo, "reset", "-q", "--hard", base)
    return branch, pushed


def resolve_diverged(repo, base="origin/main"):
    """Replay local commits onto base with tiered resolution. Never raises.

    Returns a dict with outcome 'resolved', 'parked' or 'refused'.
    """
    result = {"outcome": "refused", "tiers": [], "paths": [], "branch": None,
              "pushed": False, "why": ""}
    try:
        if not np_git_publish._clean(repo):
            result["why"] = "working tree dirty"
            return result
        env = ["-c", "core.editor=true"]
        rc, _, err = _git(repo, *env, "rebase", "-q", base)
        for _ in range(1000):
            if rc == 0:
                result["outcome"] = "resolved"
                return result
            files = _git(repo, "diff", "--name-only", "--diff-filter=U")[1].split()
            if not files:
                if np_git_publish._rebase_in_progress(repo):
                    rc, _, err = _git(repo, *env, "rebase", "--skip")
                    continue
                break
            replaying = _git(repo, "rev-parse", "REBASE_HEAD")[1] or "HEAD"
            for f in files:
                ok, tier = _resolve_file(repo, base, f, replaying)
                result["paths"].append(f)
                if tier not in result["tiers"]:
                    result["tiers"].append(tier)
                if not ok:
                    _git(repo, "rebase", "--abort")
                    branch, pushed = _park(repo, base)
                    result.update(outcome="parked" if branch else "refused",
                                  branch=branch, pushed=pushed,
                                  why="tier %d conflict in %s" % (tier, f))
                    return result
            _git(repo, "add", "-A", "--", *files)
            if _git(repo, "diff", "--cached", "--quiet")[0] == 0:
                rc, _, err = _git(repo, *env, "rebase", "--skip")
            else:
                rc, _, err = _git(repo, *env, "rebase", "--continue")
        _git(repo, "rebase", "--abort")
        result["why"] = np_git_publish._one_line(err) or "rebase failed"
        return result
    except Exception as exc:  # fail-open: sync must never crash
        if np_git_publish._rebase_in_progress(repo):
            _git(repo, "rebase", "--abort")
        result["why"] = "resolver error: %s" % exc
        return result


def all_cron(repo, rng):
    """True when every commit in rng came from a cron."""
    rc, out, _ = _git(repo, "rev-list", rng)
    revs = out.split() if rc == 0 else []
    return bool(revs) and all(commit_source(repo, r) == "cron" for r in revs)


def describe(result):
    tiers = ",".join(str(t) for t in sorted(result["tiers"])) or "none"
    if result["outcome"] == "resolved":
        return "auto-resolved divergence (tiers %s)" % tiers
    if result["outcome"] == "parked":
        where = "pushed" if result["pushed"] else "local only"
        return ("parked local commits on %s (%s): %s. main reset to origin"
                % (result["branch"], where, result["why"]))
    return "could not resolve: %s" % result["why"]


def owns_job(job):
    """False when `<job>.owner` names another machine. Empty means any."""
    import np_toggle
    owner = (np_toggle.param("%s.owner" % job, "") or "").strip().lower()
    return not owner or owner == machine_id()
