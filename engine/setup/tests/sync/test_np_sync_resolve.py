#!/usr/bin/env python3
# np-test: sync | happy+failure
"""Tiered resolution of a diverged checkout, one test per tier."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_SETUP = os.path.normpath(os.path.join(_HERE, "..", ".."))
sys.path.insert(0, _SETUP)
sys.path.insert(0, os.path.normpath(os.path.join(_SETUP, "..", "nervepack_engine")))

import np_sync_resolve  # noqa: E402


def _git(cwd, *args, when=None):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t",
               GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    if when:
        env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = when
    return subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, env=env)


def _write(repo, path, text):
    full = os.path.join(repo, path)
    os.makedirs(os.path.dirname(full) or repo, exist_ok=True)
    with open(full, "w") as fh:
        fh.write(text)


def _commit(repo, path, text, msg, source=None, when=None):
    _write(repo, path, text)
    _git(repo, "add", path)
    extra = ["--trailer", "Np-Source: %s" % source] if source else []
    _git(repo, "commit", "-q", "-m", msg, *extra, when=when)


@unittest.skipUnless(shutil.which("git"), "git required")
class Tiers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        os.environ["NP_MACHINE"] = "box-a"
        # The resolver's own git calls need an identity. CI has none.
        for k, v in (("GIT_AUTHOR_NAME", "t"), ("GIT_AUTHOR_EMAIL", "t@t"),
                     ("GIT_COMMITTER_NAME", "t"), ("GIT_COMMITTER_EMAIL", "t@t")):
            os.environ[k] = v
        self.remote = os.path.join(self.tmp, "remote.git")
        _git(self.tmp, "init", "-q", "--bare", "-b", "main", self.remote)
        self.other = os.path.join(self.tmp, "other")
        subprocess.run(["git", "clone", "-q", self.remote, self.other], capture_output=True)
        _git(self.other, "checkout", "-q", "-b", "main")
        _commit(self.other, "skill.md", "base\n", "seed")
        _commit(self.other, "log.jsonl", '{"a":1}\n', "seed log")
        _git(self.other, "push", "-q", "origin", "main")
        self.repo = os.path.join(self.tmp, "repo")
        subprocess.run(["git", "clone", "-q", self.remote, self.repo], capture_output=True)

    def _diverge(self, path, origin_text, origin_src, local_text, local_src,
                 origin_when="2026-12-01T10:00:00", local_when="2026-12-01T09:00:00"):
        _commit(self.other, path, origin_text, "origin edit", origin_src, origin_when)
        _git(self.other, "push", "-q", "origin", "main")
        _commit(self.repo, path, local_text, "local edit", local_src, local_when)
        _git(self.repo, "fetch", "-q", "origin")

    def _read(self, path):
        with open(os.path.join(self.repo, path)) as fh:
            return fh.read()

    def test_tier2_newer_cron_wins(self):
        self._diverge("skill.md", "origin\n", "cron:x", "local\n", "cron:y",
                      local_when="2026-12-01T11:00:00")
        res = np_sync_resolve.resolve_diverged(self.repo)
        self.assertEqual(res["outcome"], "resolved")
        self.assertEqual(res["tiers"], [2])
        self.assertEqual(self._read("skill.md"), "local\n")

    def test_tier2_older_cron_loses(self):
        self._diverge("skill.md", "origin\n", "cron:x", "local\n", "cron:y")
        res = np_sync_resolve.resolve_diverged(self.repo)
        self.assertEqual(res["outcome"], "resolved")
        self.assertEqual(self._read("skill.md"), "origin\n")

    def test_tier3_person_beats_cron(self):
        self._diverge("skill.md", "origin\n", "cron:x", "local\n", None)
        res = np_sync_resolve.resolve_diverged(self.repo)
        self.assertEqual(res["tiers"], [3])
        self.assertEqual(self._read("skill.md"), "local\n")

    def test_legacy_auto_subject_reads_as_cron(self):
        _commit(self.repo, "x", "1", "skill(maintain): split a into body+references (auto)")
        self.assertEqual(np_sync_resolve.commit_source(self.repo, "HEAD"), "legacy")
        _commit(self.repo, "x", "2", "fix: a real change")
        self.assertEqual(np_sync_resolve.commit_source(self.repo, "HEAD"), "human")

    def test_tier4_parks_and_resets(self):
        self._diverge("skill.md", "origin\n", None, "local\n", None)
        local_head = _git(self.repo, "rev-parse", "HEAD").stdout.strip()
        res = np_sync_resolve.resolve_diverged(self.repo)
        self.assertEqual(res["outcome"], "parked")
        self.assertTrue(res["branch"].startswith("wip/box-a-"))
        self.assertTrue(res["pushed"])
        self.assertEqual(_git(self.repo, "rev-parse", "HEAD").stdout,
                         _git(self.repo, "rev-parse", "origin/main").stdout)
        remote_wip = _git(self.remote, "rev-parse", res["branch"]).stdout.strip()
        self.assertEqual(remote_wip, local_head)

    def test_tier1_jsonl_unions(self):
        self._diverge("log.jsonl", '{"a":1}\n{"b":2}\n', None, '{"a":1}\n{"c":3}\n', None)
        res = np_sync_resolve.resolve_diverged(self.repo)
        self.assertEqual(res["outcome"], "resolved")
        body = self._read("log.jsonl")
        self.assertIn('{"b":2}', body)
        self.assertIn('{"c":3}', body)

    def test_tier0_generated_takes_origin(self):
        _commit(self.other, "INDEX.md", "| a | 1 |\n", "seed index")
        _git(self.other, "push", "-q", "origin", "main")
        _git(self.repo, "pull", "-q", "--ff-only")
        self._diverge("INDEX.md", "| a | 2 |\n", None, "| a | 3 |\n", None)
        res = np_sync_resolve.resolve_diverged(self.repo)
        self.assertEqual(res["outcome"], "resolved")
        self.assertEqual(res["tiers"], [0])
        self.assertEqual(self._read("INDEX.md"), "| a | 2 |\n")

    def test_dirty_tree_is_refused(self):
        self._diverge("skill.md", "origin\n", None, "local\n", None)
        _write(self.repo, "stray", "x")
        res = np_sync_resolve.resolve_diverged(self.repo)
        self.assertEqual(res["outcome"], "refused")
        self.assertIn("dirty", res["why"])

    def test_person_hidden_behind_newer_cron_on_origin_still_wins(self):
        _commit(self.other, "skill.md", "person\n", "fix: person edit", None,
                "2026-12-01T08:00:00")
        self._diverge("skill.md", "cron-after\n", "cron:x", "local\n", "cron:y",
                      local_when="2026-12-01T11:00:00")
        res = np_sync_resolve.resolve_diverged(self.repo)
        self.assertEqual(res["tiers"], [3])
        self.assertEqual(self._read("skill.md"), "cron-after\n")

    def test_legacy_subject_never_beats_a_person(self):
        self._diverge("skill.md", "origin\n", None, "local\n", None)
        _git(self.repo, "commit", "-q", "--amend", "-m", "evaluator: looks like a cron")
        res = np_sync_resolve.resolve_diverged(self.repo)
        self.assertEqual(res["outcome"], "parked")

    def test_loose_trailer_reads_as_human(self):
        _commit(self.repo, "x", "1", "fix: real", "cron but really me")
        self.assertEqual(np_sync_resolve.commit_source(self.repo, "HEAD"), "human")
        _commit(self.repo, "x", "2", "evaluator: run", "cron:evaluator")
        self.assertEqual(np_sync_resolve.commit_source(self.repo, "HEAD"), "cron")

    def test_legacy_commits_are_not_pushed(self):
        _commit(self.repo, "x", "1", "evaluator: nightly")
        self.assertFalse(np_sync_resolve.all_cron(self.repo, "origin/main..HEAD"))

    def test_rebase_failure_parks_and_keeps_commits(self):
        self._diverge("other.md", "origin\n", None, "local\n", None)
        local_head = _git(self.repo, "rev-parse", "HEAD").stdout.strip()
        for k in ("GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
            os.environ.pop(k, None)
        os.environ["GIT_CONFIG_GLOBAL"] = os.devnull
        self.addCleanup(os.environ.pop, "GIT_CONFIG_GLOBAL", None)
        _git(self.repo, "config", "--unset", "user.name")
        res = np_sync_resolve.resolve_diverged(self.repo)
        self.assertNotEqual(res["outcome"], "resolved")
        kept = res["branch"] or "HEAD"
        self.assertEqual(_git(self.repo, "rev-parse", kept).stdout.strip(), local_head)

    def test_pick_side_table(self):
        self.assertEqual(np_sync_resolve.pick_side("cron", "cron", 5, 5), "origin")
        self.assertEqual(np_sync_resolve.pick_side("cron", "human", 9, 1), "origin")
        self.assertEqual(np_sync_resolve.pick_side("human", "cron", 1, 9), "local")
        self.assertIsNone(np_sync_resolve.pick_side("human", "human", 9, 1))
        self.assertIsNone(np_sync_resolve.pick_side("legacy", "human", 9, 1))
        self.assertEqual(np_sync_resolve.pick_side("legacy", "cron", 9, 1), "local")


if __name__ == "__main__":
    unittest.main()
