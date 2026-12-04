"""Tests for the nervepack CLI dispatcher (engine/nervepack_engine/cli.py).
Stdlib unittest only, run via engine/setup/tests/run-all.sh."""
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

_HERE = os.path.dirname(os.path.abspath(__file__))
_ENGINE_DIR = os.path.normpath(os.path.join(_HERE, "..", "..", "..", ".."))
_ENGINE_SETUP = os.path.normpath(os.path.join(_HERE, "..", "..", ".."))
for _p in (_ENGINE_DIR, _ENGINE_SETUP, os.path.join(_ENGINE_DIR, "nervepack_engine")):
    if _p not in sys.path:
        sys.path.insert(0, _p)


class TestPackageSkeleton(unittest.TestCase):
    def test_package_importable(self):
        import nervepack_engine
        self.assertTrue(hasattr(nervepack_engine, "__version__"))


class TestDispatch(unittest.TestCase):
    def test_unknown_hook_name_fails_open(self):
        from nervepack_engine import cli
        with tempfile.TemporaryDirectory() as tmp_dir:
            with mock.patch.dict(os.environ, {"NERVEPACK_CLI_LOG": os.path.join(tmp_dir, "cli.log")}), \
                 mock.patch.object(sys, "stdin", io.StringIO("{}")):
                rc = cli.main(["hook", "does-not-exist"])
        self.assertEqual(rc, 0)

    def test_nervepack_agent_guard_skips_dispatch(self):
        from nervepack_engine import cli
        calls = []
        with mock.patch.dict(cli._HOOKS, {"fake": lambda text: calls.append(text)}), \
             mock.patch.dict(os.environ, {"NERVEPACK_AGENT": "1"}), \
             mock.patch.object(sys, "stdin", io.StringIO("{}")):
            rc = cli.main(["hook", "fake"])
        self.assertEqual(rc, 0)
        self.assertEqual(calls, [])

    def test_dispatch_calls_hook_with_stdin_text(self):
        from nervepack_engine import cli
        calls = []
        with mock.patch.dict(cli._HOOKS, {"fake": lambda text: calls.append(text)}), \
             mock.patch.dict(os.environ, {}, clear=False), \
             mock.patch.object(sys, "stdin", io.StringIO('{"session_id":"s1"}')):
            os.environ.pop("NERVEPACK_AGENT", None)
            rc = cli.main(["hook", "fake"])
        self.assertEqual(rc, 0)
        self.assertEqual(calls, ['{"session_id":"s1"}'])

    def test_hook_exception_fails_open(self):
        from nervepack_engine import cli

        def _boom(_text):
            raise RuntimeError("boom")

        with tempfile.TemporaryDirectory() as tmp_dir:
            with mock.patch.dict(cli._HOOKS, {"fake": _boom}), \
                 mock.patch.dict(os.environ, {"NERVEPACK_CLI_LOG": os.path.join(tmp_dir, "cli.log")}, clear=False), \
                 mock.patch.object(sys, "stdin", io.StringIO("{}")):
                os.environ.pop("NERVEPACK_AGENT", None)
                rc = cli.main(["hook", "fake"])
        self.assertEqual(rc, 0)

    def test_bare_invocation_prints_usage_and_exits_nonzero(self):
        from nervepack_engine import cli
        err = io.StringIO()
        with mock.patch.object(sys, "stderr", err):
            rc = cli.main([])
        self.assertEqual(rc, 2)
        self.assertIn("usage: cli.py", err.getvalue())

    def test_unknown_top_level_command_diagnoses_and_exits_nonzero(self):
        """#277/#289: a typo used to print nothing and exit 0, so a caller could
        not tell a no-op from success."""
        from nervepack_engine import cli
        err = io.StringIO()
        with mock.patch.object(sys, "stderr", err):
            rc = cli.main(["not-a-group"])
        self.assertEqual(rc, 2)
        self.assertIn("unknown command: not-a-group", err.getvalue())

    def test_unknown_setup_step_diagnoses_and_exits_nonzero(self):
        from nervepack_engine import cli
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp_dir:
            with mock.patch.dict(os.environ, {"NERVEPACK_CLI_LOG": os.path.join(tmp_dir, "cli.log")}), \
                 mock.patch.object(sys, "stderr", err):
                rc = cli.main(["setup", "bogussub"])
        self.assertEqual(rc, 2)
        self.assertIn("unknown setup step: bogussub", err.getvalue())

    def test_help_prints_usage_to_stdout_and_exits_zero(self):
        from nervepack_engine import cli
        out = io.StringIO()
        with mock.patch.object(sys, "stdout", out):
            rc = cli.main(["--help"])
        self.assertEqual(rc, 0)
        self.assertIn("usage: cli.py", out.getvalue())
        self.assertIn("open-dashboard", out.getvalue())

    def test_commands_tuple_matches_the_dispatch_chain(self):
        """_COMMANDS feeds usage output; the if-chain feeds dispatch. Nothing
        else keeps them equal, so read the chain out of the source and compare."""
        import re
        from nervepack_engine import cli
        with open(cli.__file__, encoding="utf-8") as fh:
            src = fh.read()
        body = src.split("def main(", 1)[1]
        chain = set(re.findall(r'argv\[0\] (?:==|!=) "([a-z0-9-]+)"', body))
        self.assertEqual(chain, set(cli._COMMANDS))

    def test_lint_dispatches_worker_report(self):
        from nervepack_engine import cli
        out = io.StringIO()
        with mock.patch.object(sys, "stdout", out):
            self.assertEqual(cli.main(["lint", "worker-report", "template"]), 0)
        self.assertTrue(out.getvalue().startswith("```nervepack-report\n"))
        with mock.patch.object(sys, "stderr", io.StringIO()):
            self.assertEqual(cli.main(["lint", "worker-report"]), 2)

    def test_lint_dispatches_only_the_known_checks(self):
        from nervepack_engine import cli
        self.assertIn("lint", cli._COMMANDS)
        with mock.patch.object(sys, "stderr", io.StringIO()):
            self.assertEqual(cli.main(["lint", "bogus"]), 2)
            self.assertEqual(cli.main(["lint"]), 2)

    def test_lint_dispatches_skills(self):
        from nervepack_engine import cli
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "SKILL.md")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("chmod 777 x\n")
            out = io.StringIO()
            with mock.patch.object(sys, "stdout", out):
                self.assertEqual(cli.main(["lint", "skills", path]), 0)
                self.assertEqual(cli.main(["lint", "skills", "--strict", path]), 0)
        self.assertIn("1 findings (warn 1)", out.getvalue())
        self.assertIn("cmd-chmod-777", out.getvalue())

    def test_every_registered_command_resolves(self):
        """#289 asked for a sweep of every registered command before the
        dispatcher went strict. This keeps the sweep: a hook, cron or setup name
        that drifts out of the dispatch tables fails here instead of no-opping."""
        import re
        from nervepack_engine import cli
        manifest = os.path.join(_ENGINE_SETUP, "setup", "hooks.manifest")
        tables = {"hook": cli._HOOKS, "cron": cli._CRONS,
                  "setup": dict(cli._SETUP, **{"mcp-install": None})}
        refs = set()
        with open(manifest, encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("#"):
                    continue
                refs.update(re.findall(r"cli\.py\s+(hook|cron|setup)\s+([a-z0-9-]+)", line))
        self.assertTrue(refs, "manifest parsed to no cli.py references")
        missing = sorted("%s %s" % (g, n) for g, n in refs if n not in tables[g])
        self.assertEqual(missing, [])

    def test_dispatch_prints_hook_return_value_to_stdout(self):
        from nervepack_engine import cli
        import io as _io
        from contextlib import redirect_stdout

        with mock.patch.dict(cli._HOOKS, {"fake": lambda text: "hello from hook"}), \
             mock.patch.dict(os.environ, {}, clear=False), \
             mock.patch.object(sys, "stdin", io.StringIO("{}")):
            os.environ.pop("NERVEPACK_AGENT", None)
            buf = _io.StringIO()
            with redirect_stdout(buf):
                rc = cli.main(["hook", "fake"])
        self.assertEqual(rc, 0)
        self.assertEqual(buf.getvalue(), "hello from hook")

    def test_dispatch_prints_nothing_when_hook_returns_empty(self):
        from nervepack_engine import cli
        import io as _io
        from contextlib import redirect_stdout

        with mock.patch.dict(cli._HOOKS, {"fake": lambda text: ""}), \
             mock.patch.dict(os.environ, {}, clear=False), \
             mock.patch.object(sys, "stdin", io.StringIO("{}")):
            os.environ.pop("NERVEPACK_AGENT", None)
            buf = _io.StringIO()
            with redirect_stdout(buf):
                rc = cli.main(["hook", "fake"])
        self.assertEqual(rc, 0)
        self.assertEqual(buf.getvalue(), "")

    def test_dispatch_forwards_extra_argv_to_hook(self):
        from nervepack_engine import cli
        calls = []
        with mock.patch.dict(cli._HOOKS, {"fake": lambda text, mode=None: calls.append((text, mode))}), \
             mock.patch.dict(os.environ, {}, clear=False), \
             mock.patch.object(sys, "stdin", io.StringIO('{"a":1}')):
            os.environ.pop("NERVEPACK_AGENT", None)
            rc = cli.main(["hook", "fake", "checkpoint"])
        self.assertEqual(rc, 0)
        self.assertEqual(calls, [('{"a":1}', "checkpoint")])

    def test_dispatch_with_no_extra_argv_unchanged(self):
        from nervepack_engine import cli
        calls = []
        with mock.patch.dict(cli._HOOKS, {"fake": lambda text: calls.append(text)}), \
             mock.patch.dict(os.environ, {}, clear=False), \
             mock.patch.object(sys, "stdin", io.StringIO("{}")):
            os.environ.pop("NERVEPACK_AGENT", None)
            rc = cli.main(["hook", "fake"])
        self.assertEqual(rc, 0)
        self.assertEqual(calls, ["{}"])


class TestResumeWriteDispatch(unittest.TestCase):
    """Covers cli.py's `resume-write` dispatch branch itself. All 10
    scenarios in test_resume_write.py call resume_write.write() directly,
    bypassing cli.py entirely -- these tests exercise the dispatch shape
    (argv parsing, the NERVEPACK_AGENT guard, and the fail-open exception
    wrapper) that only cli.main() implements."""

    def setUp(self):
        self.tmp_dir = tempfile.mkdtemp()
        self.pointer = os.path.join(self.tmp_dir, "pointer.json")
        self.stamp = os.path.join(self.tmp_dir, "last-write")
        self.toggles_conf = os.path.join(self.tmp_dir, "toggles.conf")
        open(self.toggles_conf, "w").close()
        self._env = mock.patch.dict(os.environ, {
            "NP_TOGGLES_CONF": self.toggles_conf,
            "NP_TOGGLES_LOCAL": os.path.join(self.tmp_dir, "local-none"),
            "NP_RESUME_POINTER": self.pointer,
            "NP_RESUME_STAMP": self.stamp,
            "NP_RESUME_LOG": os.path.join(self.tmp_dir, "resume.log"),
        })
        self._env.start()
        self.addCleanup(self._env.stop)
        import shutil
        self.addCleanup(shutil.rmtree, self.tmp_dir, True)

    def test_successful_dispatch_writes_a_real_pointer_file(self):
        from nervepack_engine import cli
        os.environ.pop("NERVEPACK_AGENT", None)
        rc = cli.main(["resume-write", "--session", "s1", "--cwd", self.tmp_dir])
        self.assertEqual(rc, 0)
        self.assertTrue(os.path.isfile(self.pointer))
        with open(self.pointer, encoding="utf-8") as fh:
            record = json.load(fh)
        self.assertEqual(record["session_id"], "s1")
        self.assertEqual(record["cwd"], self.tmp_dir)

    def test_nervepack_agent_guard_skips_dispatch_no_pointer_written(self):
        from nervepack_engine import cli
        with mock.patch.dict(os.environ, {"NERVEPACK_AGENT": "1"}):
            rc = cli.main(["resume-write", "--session", "s1", "--cwd", self.tmp_dir])
        self.assertEqual(rc, 0)
        self.assertFalse(os.path.isfile(self.pointer))

    def test_write_exception_is_caught_and_does_not_propagate(self):
        from nervepack_engine import cli
        os.environ.pop("NERVEPACK_AGENT", None)
        with mock.patch.object(cli.resume_write, "write", side_effect=RuntimeError("boom")):
            rc = cli.main(["resume-write", "--session", "s1", "--cwd", self.tmp_dir])
        self.assertEqual(rc, 0)
        self.assertFalse(os.path.isfile(self.pointer))


class TestBackcaptureSweepEndToEnd(unittest.TestCase):
    """Real subprocess invocation of cli.py — proves the full settings.json
    dispatch shape (`python3 cli.py hook backcapture-sweep` with a JSON stdin
    payload) actually reaches the ported hook and writes a real inbox record,
    using the real np_capture/np_evaluator (stubbed CLAUDE_BIN, matching the
    bash test's fake-claude approach for this one true integration check)."""

    @unittest.skipIf(
        sys.platform == "win32",
        "the claude_stub below is a shebang script exec'd directly as a "
        "subprocess argv[0]; native Windows Python can't CreateProcess a "
        "shebang script (WinError 193) — same constraint documented in "
        "tests/mcp/parity/test_model_parity.sh. Windows gets functional "
        "coverage once capture/evaluate land their own Windows-safe stub.",
    )
    def test_full_dispatch_captures_a_settled_session(self):
        cli_path = os.path.join(_ENGINE_DIR, "engine", "nervepack_engine", "cli.py")
        with tempfile.TemporaryDirectory() as tmp:
            projects_dir = os.path.join(tmp, "projects")
            proj = os.path.join(projects_dir, "proj")
            os.makedirs(proj)
            sid = "e2e-11111111"
            tpath = os.path.join(proj, sid + ".jsonl")
            with open(tpath, "w") as fh:
                fh.write(json.dumps({"type": "user", "cwd": "/home/test/proj",
                                      "message": {"role": "user", "content": "hi"}}) + "\n")
            old = time.time() - 600
            os.utime(tpath, (old, old))

            toggles_conf = os.path.join(tmp, "toggles.conf")
            with open(toggles_conf, "w") as fh:
                fh.write("memory|shared|runtime|on|\nevaluator|shared|runtime|on|\n")

            claude_stub = os.path.join(tmp, "claude")
            with open(claude_stub, "w") as fh:
                fh.write("#!/usr/bin/env bash\ncat >/dev/null\n"
                         'printf %s \'{"headline":"h","body":"b","candidate_topics":["p"],'
                         '"keywords":["a"],"struggles":[],"strategies":[],'
                         '"contribution_score":70,"helped":[],"shortfalls":[],'
                         '"suggestions":[],"assets_used":[]}\'\n')
            os.chmod(claude_stub, 0o755)

            env = dict(os.environ)
            env.update({
                "NP_TOGGLES_CONF": toggles_conf,
                "NP_TOGGLES_LOCAL": os.path.join(tmp, "local"),
                "CLAUDE_PROJECTS_DIR": projects_dir,
                "BACKCAPTURE_SEEN_DIR": os.path.join(tmp, "seen"),
                "BACKCAPTURE_QUEUE_DIR": os.path.join(tmp, "queue"),
                "BACKCAPTURE_METRICS": os.path.join(tmp, "metrics.jsonl"),
                "BACKCAPTURE_MIN_AGE_SEC": "120",
                "BACKCAPTURE_LOG": os.path.join(tmp, "bc.log"),
                "EPISODIC_INBOX": os.path.join(tmp, "ep-inbox"),
                "EPISODIC_SEEN_DIR": os.path.join(tmp, "ep-seen"),
                "EVAL_INBOX": os.path.join(tmp, "eval-inbox"),
                "NP_SIGNAL_DIR": os.path.join(tmp, "sig"),
                "CLAUDE_BIN": claude_stub,
            })
            env.pop("NERVEPACK_AGENT", None)

            result = subprocess.run(
                [sys.executable, cli_path, "hook", "backcapture-sweep"],
                input=json.dumps({"session_id": "current"}),
                env=env, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0)

            eval_inbox = os.path.join(tmp, "eval-inbox")
            self.assertTrue(os.path.isdir(eval_inbox))
            lines = []
            for fname in os.listdir(eval_inbox):
                with open(os.path.join(eval_inbox, fname)) as fh:
                    lines.extend(fh.readlines())
            self.assertEqual(len(lines), 1)
            self.assertIn(sid, lines[0])


class TestClaimCommand(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = os.path.realpath(tmp.name)
        env = mock.patch.dict(os.environ, {
            "HOME": self.tmp, "XDG_CACHE_HOME": os.path.join(self.tmp, "cache"),
            "NP_TOGGLES_LOCAL": os.path.join(self.tmp, "toggles.local"),
            "NERVEPACK_CLI_LOG": os.path.join(self.tmp, "cli.log")})
        env.start()
        self.addCleanup(env.stop)
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        subprocess.run(["git", "-C", self.repo, "init", "-q"], check=True, capture_output=True)

    def run_claim(self, *args):
        from nervepack_engine import cli
        out = io.StringIO()
        with mock.patch.object(sys, "stdout", out):
            rc = cli.main(["claim"] + list(args))
        self.assertEqual(rc, 0)
        return out.getvalue()

    def test_start_update_list_status_release_round_trip(self):
        base = ["--session", "abcd1234-x", "--cwd", self.repo]
        self.run_claim("start", "--intent", "build it", *base)
        self.run_claim("update", "--paths", "src/,docs/", "--phase", "build", *base)
        claims = json.loads(self.run_claim("list", "--json", "--cwd", self.repo))
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0]["intent"], "build it")
        self.assertEqual(claims[0]["paths"], ["src/", "docs/"])
        self.assertEqual(claims[0]["phase"], "build")
        line = self.run_claim("list", "--cwd", self.repo)
        self.assertTrue(line.startswith("abcd1234 "))
        self.assertIn("src/,docs/", line)
        self.assertEqual(self.run_claim("status", *base), "")
        self.run_claim("release", *base)
        self.assertEqual(json.loads(self.run_claim("list", "--json", "--cwd", self.repo)), [])

    def test_status_with_another_claim_shows_rank(self):
        self.run_claim("start", "--session", "first-1", "--cwd", self.repo)
        for path in os.listdir(os.path.join(self.repo, ".git", "nervepack", "claims")):
            full = os.path.join(self.repo, ".git", "nervepack", "claims", path)
            with open(full, encoding="utf-8") as fh:
                rec = json.load(fh)
            rec["started"] = 1
            with open(full, "w", encoding="utf-8") as fh:
                json.dump(rec, fh)
        self.run_claim("start", "--session", "second-2", "--cwd", self.repo)
        out = self.run_claim("status", "--session", "second-2", "--cwd", self.repo)
        self.assertIn("You are 2 in", out)

    def test_no_session_id_prints_notice(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("CLAUDE_SESSION_ID", None)
            out = self.run_claim("start", "--cwd", self.repo)
        self.assertIn("claim: no session id", out)

    def test_unknown_subcommand_and_bare_claim_exit_zero(self):
        self.assertIn("unknown subcommand", self.run_claim("bogus", "--cwd", self.repo))
        self.run_claim()

    def test_non_git_cwd_exits_zero(self):
        self.assertEqual(self.run_claim("list", "--cwd", self.tmp), "")


class TestCronDispatch(unittest.TestCase):
    def test_unknown_cron_name_fails_open(self):
        from nervepack_engine import cli
        with tempfile.TemporaryDirectory() as tmp_dir:
            with mock.patch.dict(os.environ, {"NERVEPACK_CLI_LOG": os.path.join(tmp_dir, "cli.log")}):
                rc = cli.main(["cron", "does-not-exist"])
        self.assertEqual(rc, 0)

    def test_nervepack_agent_guard_skips_cron_dispatch(self):
        from nervepack_engine import cli
        calls = []
        with mock.patch.dict(cli._CRONS, {"fake": lambda: calls.append(1)}), \
             mock.patch.dict(os.environ, {"NERVEPACK_AGENT": "1"}):
            rc = cli.main(["cron", "fake"])
        self.assertEqual(rc, 0)
        self.assertEqual(calls, [])

    def test_dispatch_calls_cron_with_no_args(self):
        from nervepack_engine import cli
        calls = []
        with mock.patch.dict(cli._CRONS, {"fake": lambda: calls.append("ran")}), \
             mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("NERVEPACK_AGENT", None)
            rc = cli.main(["cron", "fake"])
        self.assertEqual(rc, 0)
        self.assertEqual(calls, ["ran"])

    def test_cron_exception_fails_open(self):
        from nervepack_engine import cli

        def _boom():
            raise RuntimeError("boom")

        with tempfile.TemporaryDirectory() as tmp_dir:
            with mock.patch.dict(cli._CRONS, {"fake": _boom}), \
                 mock.patch.dict(os.environ, {"NERVEPACK_CLI_LOG": os.path.join(tmp_dir, "cli.log")}, clear=False):
                os.environ.pop("NERVEPACK_AGENT", None)
                rc = cli.main(["cron", "fake"])
        self.assertEqual(rc, 0)

    def test_cron_return_value_printed_to_stdout(self):
        from nervepack_engine import cli
        with mock.patch.dict(cli._CRONS, {"fake": lambda: "aggregated"}), \
             mock.patch.dict(os.environ, {}, clear=False), \
             mock.patch.object(sys, "stdout", io.StringIO()) as out:
            os.environ.pop("NERVEPACK_AGENT", None)
            rc = cli.main(["cron", "fake"])
            printed = out.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("aggregated", printed)

    def test_cron_skill_maintain_dispatches(self):
        from nervepack_engine import cli
        # Wiring check: _CRONS["skill-maintain"] is the real np_skill_maintain.maintain
        # (not invoked here -- patch.dict(cli._CRONS, ...) below, mirroring this file's
        # existing dispatch idiom, is what safely exercises the dispatch path; a
        # mock.patch on the np_skill_maintain module attribute would NOT intercept this
        # call since _CRONS already holds the function object by value from import time).
        self.assertIs(cli._CRONS.get("skill-maintain"), cli.np_skill_maintain.maintain)
        mock_maintain = mock.Mock(return_value="no-op: test")
        with mock.patch.dict(cli._CRONS, {"skill-maintain": mock_maintain}), \
             mock.patch.object(sys, "stdout", io.StringIO()) as out:
            os.environ.pop("NERVEPACK_AGENT", None)
            rc = cli.main(["cron", "skill-maintain"])
            printed = out.getvalue()
        self.assertEqual(rc, 0)
        mock_maintain.assert_called_once_with()
        self.assertIn("no-op: test", printed)



class TestASetupFailureIsAlwaysReportable(unittest.TestCase):
    """The reporting path must not raise. Doing so would replace the original
    failure with an unrelated one - a reporting path swallowing the thing it
    reports, which is the shape of bug this branch exists to surface."""

    def _write_to(self, encoding, exc):
        from nervepack_engine import cli
        stream = io.TextIOWrapper(io.BytesIO(), encoding=encoding, errors="strict")
        with mock.patch.object(cli.sys, "stderr", stream):
            cli._warn_setup_failure("install-hooks", exc)
        stream.flush()
        return stream.buffer.getvalue().decode(encoding)

    def test_a_plain_message_is_written_through(self):
        out = self._write_to("utf-8", ValueError("plain"))
        self.assertIn("install-hooks", out)
        self.assertIn("plain", out)

    def test_a_non_ascii_message_survives_an_ascii_stream(self):
        """A piped stderr still gets a legacy code page on Windows before 3.15."""
        out = self._write_to("ascii", ValueError("caf\u00e9"))
        self.assertIn("install-hooks", out)
        self.assertIn("caf", out)

    def test_it_survives_a_closed_stream(self):
        """Both channels must not be lost because reporting failed: an exception
        escaping here would skip the _bail() log write that follows."""
        from nervepack_engine import cli
        stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        stream.close()
        with mock.patch.object(cli.sys, "stderr", stream):
            cli._warn_setup_failure("install-hooks", ValueError("x"))

    def test_it_survives_a_repr_that_raises(self):
        """repr(exc) runs user-defined __repr__, which may itself raise."""
        from nervepack_engine import cli

        class Hostile(Exception):
            def __repr__(self):
                raise RuntimeError("nope")

        stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        with mock.patch.object(cli.sys, "stderr", stream):
            cli._warn_setup_failure("install-hooks", Hostile())

    def test_it_never_raises_on_an_unencodable_message(self):
        for text in ("caf\u00e9", "\u4e2d\u6587", "emoji \U0001f600"):
            with self.subTest(text=text):
                self._write_to("ascii", ValueError(text))


if __name__ == "__main__":
    unittest.main()
