"""Tests for np_worker_report: the typed worker-report block (nervepack.worker-report/1)."""
import copy
import io
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SETUP = os.path.normpath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, SETUP)
import np_worker_report as wr  # noqa: E402

SCRIPT = os.path.join(SETUP, "np_worker_report.py")

ALL_STATES = ["submitted", "working", "input-required", "auth-required",
              "completed", "failed", "canceled", "rejected"]


def good(**over):
    obj = {
        "schema": "nervepack.worker-report/1",
        "state": "completed",
        "summary": "Added the report check.",
        "artifacts": [{"artifactId": "a1", "name": "branch",
                       "parts": [{"text": "feat/x @ abc1234"}]}],
        "captured": ["tests pass"],
    }
    obj.update(over)
    return obj


def fence(obj, info="nervepack-report"):
    return "```%s\n%s\n```\n" % (info, json.dumps(obj))


def text(proc):
    """Child stdout as text with Windows line endings folded to newlines."""
    return proc.stdout.decode("utf-8").replace("\r\n", "\n")


def run_cli(args, stdin=None, env=None):
    e = dict(os.environ)
    e.update(env or {})
    return subprocess.run([sys.executable, SCRIPT] + args, input=stdin,
                          capture_output=True, env=e, timeout=30)


class Constants(unittest.TestCase):
    def test_schema_tag(self):
        self.assertEqual(wr.SCHEMA, "nervepack.worker-report/1")

    def test_states_exact(self):
        self.assertEqual(list(wr.STATES), ALL_STATES)

    def test_terminal_states_exact(self):
        self.assertEqual(set(wr.TERMINAL_STATES),
                         {"completed", "failed", "canceled", "rejected"})
        self.assertTrue(set(wr.TERMINAL_STATES) <= set(wr.STATES))

    def test_house_words_map_to_real_states(self):
        self.assertTrue(set(wr.HOUSE_WORDS.values()) <= set(wr.STATES))


class NormalizeState(unittest.TestCase):
    def test_house_words(self):
        self.assertEqual(wr.normalize_state("in progress"), "working")
        self.assertEqual(wr.normalize_state("waiting on me"), "input-required")
        self.assertEqual(wr.normalize_state("paused"), "input-required")
        self.assertEqual(wr.normalize_state("done"), "completed")

    def test_case_and_whitespace(self):
        self.assertEqual(wr.normalize_state("  In Progress \n"), "working")
        self.assertEqual(wr.normalize_state("DONE"), "completed")

    def test_real_states_pass_through(self):
        for state in ALL_STATES:
            self.assertEqual(wr.normalize_state(state), state)
        self.assertEqual(wr.normalize_state(" Input-Required "), "input-required")

    def test_unknown_raises_value_error(self):
        for bad in ("finished", "", "   ", "in  progress"):
            with self.assertRaises(ValueError):
                wr.normalize_state(bad)

    def test_non_string_raises_value_error(self):
        for bad in (None, 3, ["done"]):
            with self.assertRaises(ValueError):
                wr.normalize_state(bad)


class ValidateStates(unittest.TestCase):
    def test_every_state_valid(self):
        for state in ALL_STATES:
            obj = good(state=state)
            if state in ("input-required", "auth-required"):
                obj["needs"] = "a decision"
            self.assertEqual(wr.validate(obj), [], state)

    def test_unknown_state_rejected(self):
        errs = wr.validate(good(state="done"))
        self.assertEqual(len(errs), 1)
        self.assertIn("state", errs[0])
        self.assertIn("'done'", errs[0])

    def test_state_wrong_case_rejected(self):
        self.assertEqual(len(wr.validate(good(state="Completed"))), 1)
        self.assertEqual(len(wr.validate(good(state="INPUT_REQUIRED"))), 1)

    def test_state_missing(self):
        obj = good()
        del obj["state"]
        errs = wr.validate(obj)
        self.assertEqual(len(errs), 1)
        self.assertIn("state", errs[0])

    def test_state_non_string(self):
        self.assertEqual(len(wr.validate(good(state=3))), 1)


class ValidateTop(unittest.TestCase):
    def test_not_an_object(self):
        for bad in ([], "x", 3, None):
            errs = wr.validate(bad)
            self.assertEqual(len(errs), 1, bad)
            self.assertIn("object", errs[0])

    def test_wrong_schema(self):
        errs = wr.validate(good(schema="nervepack.worker-report/2"))
        self.assertEqual(len(errs), 1)
        self.assertIn("schema", errs[0])

    def test_missing_schema(self):
        obj = good()
        del obj["schema"]
        self.assertEqual(len(wr.validate(obj)), 1)

    def test_summary_required_nonempty(self):
        obj = good()
        del obj["summary"]
        self.assertEqual(len(wr.validate(obj)), 1)
        self.assertEqual(len(wr.validate(good(summary=""))), 1)
        self.assertEqual(len(wr.validate(good(summary="   "))), 1)
        self.assertEqual(len(wr.validate(good(summary=5))), 1)

    def test_artifacts_optional(self):
        obj = good()
        del obj["artifacts"]
        self.assertEqual(wr.validate(obj), [])

    def test_artifacts_must_be_list(self):
        self.assertEqual(len(wr.validate(good(artifacts={}))), 1)

    def test_captured_optional_and_typed(self):
        obj = good()
        del obj["captured"]
        self.assertEqual(wr.validate(obj), [])
        self.assertEqual(len(wr.validate(good(captured="x"))), 1)
        errs = wr.validate(good(captured=["ok", 3]))
        self.assertEqual(len(errs), 1)
        self.assertIn("captured[1]", errs[0])

    def test_multiple_errors_reported(self):
        errs = wr.validate({"schema": "x", "state": "nope"})
        self.assertEqual(len(errs), 3)


class ValidateNeeds(unittest.TestCase):
    def test_required_for_input_required(self):
        errs = wr.validate(good(state="input-required"))
        self.assertEqual(len(errs), 1)
        self.assertIn("needs", errs[0])

    def test_required_for_auth_required(self):
        errs = wr.validate(good(state="auth-required"))
        self.assertEqual(len(errs), 1)
        self.assertIn("needs", errs[0])

    def test_empty_needs_rejected_when_required(self):
        for blank in ("", "   ", None):
            errs = wr.validate(good(state="input-required", needs=blank))
            self.assertEqual(len(errs), 1, repr(blank))

    def test_present_needs_accepted_when_required(self):
        for state in ("input-required", "auth-required"):
            self.assertEqual(wr.validate(good(state=state, needs="pick a base")), [])

    def test_null_needs_is_absent(self):
        self.assertEqual(wr.validate(good(state="completed", needs=None)), [])
        errs = wr.validate(good(state="input-required", needs=None))
        self.assertEqual(len(errs), 1)
        self.assertIn("needs", errs[0])

    def test_needs_not_enforced_otherwise(self):
        self.assertEqual(wr.validate(good(state="completed", needs="extra")), [])
        self.assertEqual(wr.validate(good(state="completed", needs="")), [])
        self.assertEqual(wr.validate(good(state="working", needs=None)), [])

    def test_needs_wrong_type(self):
        errs = wr.validate(good(needs=7))
        self.assertEqual(len(errs), 1)
        self.assertIn("needs", errs[0])


class ValidateParts(unittest.TestCase):
    def _art(self, part):
        return good(artifacts=[{"artifactId": "a1", "parts": [part]}])

    def test_each_single_key_valid(self):
        for part in ({"text": "hi"}, {"url": "https://x.test/a"},
                     {"data": {"k": [1, 2]}}, {"raw": "aGk="}):
            self.assertEqual(wr.validate(self._art(part)), [], part)

    def test_zero_keys_rejected(self):
        errs = wr.validate(self._art({}))
        self.assertEqual(len(errs), 1)
        self.assertIn("exactly one", errs[0])
        self.assertIn("artifacts[0].parts[0]", errs[0])

    def test_only_metadata_is_zero(self):
        errs = wr.validate(self._art({"mediaType": "text/plain"}))
        self.assertEqual(len(errs), 1)
        self.assertIn("exactly one", errs[0])

    def test_two_keys_rejected(self):
        errs = wr.validate(self._art({"text": "a", "url": "https://x.test"}))
        self.assertEqual(len(errs), 1)
        self.assertIn("exactly one", errs[0])

    def test_all_four_rejected(self):
        errs = wr.validate(self._art({"text": "a", "url": "u", "data": {}, "raw": "r"}))
        self.assertEqual(len(errs), 1)

    def test_metadata_keys_allowed_beside_one_content_key(self):
        part = {"text": "a", "mediaType": "text/plain", "filename": "a.txt",
                "metadata": {"k": 1}}
        self.assertEqual(wr.validate(self._art(part)), [])

    def test_data_may_be_any_json_value_but_present(self):
        for value in (0, False, [], {}, "s"):
            self.assertEqual(wr.validate(self._art({"data": value})), [], repr(value))

    def test_string_content_keys_must_be_strings(self):
        for key in ("text", "url", "raw"):
            errs = wr.validate(self._art({key: 5}))
            self.assertEqual(len(errs), 1, key)
            self.assertIn(key, errs[0])

    def test_part_not_an_object(self):
        errs = wr.validate(self._art("text"))
        self.assertEqual(len(errs), 1)
        self.assertIn("object", errs[0])

    def test_parts_required_nonempty_list(self):
        errs = wr.validate(good(artifacts=[{"artifactId": "a1", "parts": []}]))
        self.assertEqual(len(errs), 1)
        self.assertIn("parts", errs[0])
        errs = wr.validate(good(artifacts=[{"artifactId": "a1"}]))
        self.assertEqual(len(errs), 1)

    def test_error_names_the_bad_part(self):
        arts = [{"artifactId": "a1", "parts": [{"text": "ok"}, {"text": "a", "url": "b"}]}]
        errs = wr.validate(good(artifacts=arts))
        self.assertEqual(len(errs), 1)
        self.assertIn("artifacts[0].parts[1]", errs[0])


class ValidateArtifacts(unittest.TestCase):
    def test_artifact_id_required(self):
        arts = [{"name": "n", "parts": [{"text": "x"}]}]
        errs = wr.validate(good(artifacts=arts))
        self.assertEqual(len(errs), 1)
        self.assertIn("artifactId", errs[0])

    def test_artifact_id_nonempty_string(self):
        for bad in ("", "  ", 4, None):
            arts = [{"artifactId": bad, "parts": [{"text": "x"}]}]
            self.assertEqual(len(wr.validate(good(artifacts=arts))), 1, repr(bad))

    def test_duplicate_ids_rejected(self):
        arts = [{"artifactId": "a1", "parts": [{"text": "x"}]},
                {"artifactId": "a2", "parts": [{"text": "y"}]},
                {"artifactId": "a1", "parts": [{"text": "z"}]}]
        errs = wr.validate(good(artifacts=arts))
        self.assertEqual(len(errs), 1)
        self.assertIn("duplicate", errs[0])
        self.assertIn("'a1'", errs[0])
        self.assertIn("artifacts[2]", errs[0])

    def test_unique_ids_accepted(self):
        arts = [{"artifactId": "a1", "parts": [{"text": "x"}]},
                {"artifactId": "a2", "parts": [{"text": "y"}]}]
        self.assertEqual(wr.validate(good(artifacts=arts)), [])

    def test_name_optional_but_string(self):
        arts = [{"artifactId": "a1", "name": 3, "parts": [{"text": "x"}]}]
        self.assertEqual(len(wr.validate(good(artifacts=arts))), 1)

    def test_artifact_not_object(self):
        self.assertEqual(len(wr.validate(good(artifacts=["a1"]))), 1)

    def test_validate_does_not_mutate(self):
        obj = good(state="input-required")
        before = copy.deepcopy(obj)
        wr.validate(obj)
        self.assertEqual(obj, before)


class Extract(unittest.TestCase):
    def test_simple(self):
        self.assertEqual(wr.extract(fence(good())), good())

    def test_prose_before_and_after(self):
        text = "Did the work.\n\nMore prose.\n\n%s\nThanks for reading.\n" % fence(good())
        self.assertEqual(wr.extract(text), good())

    def test_two_blocks_takes_last(self):
        first = good(state="working", summary="first")
        last = good(state="failed", summary="last")
        text = "%s\nbetween\n%s" % (fence(first), fence(last))
        got = wr.extract(text)
        self.assertEqual(got["summary"], "last")
        self.assertEqual(got["state"], "failed")

    def test_no_block(self):
        with self.assertRaises(wr.NoReportBlock):
            wr.extract("just prose\n")

    def test_other_fence_is_not_a_block(self):
        with self.assertRaises(wr.NoReportBlock):
            wr.extract(fence(good(), info="json"))

    def test_bad_json(self):
        with self.assertRaises(wr.BadReportJson) as cm:
            wr.extract("```nervepack-report\n{not json}\n```\n")
        self.assertIn("line", str(cm.exception))

    def test_empty_block_is_bad_json(self):
        with self.assertRaises(wr.BadReportJson):
            wr.extract("```nervepack-report\n```\n")

    def test_non_object_json_is_bad(self):
        with self.assertRaises(wr.BadReportJson):
            wr.extract("```nervepack-report\n[1, 2]\n```\n")

    def test_errors_share_a_base(self):
        self.assertTrue(issubclass(wr.NoReportBlock, wr.ReportError))
        self.assertTrue(issubclass(wr.BadReportJson, wr.ReportError))
        self.assertTrue(issubclass(wr.ReportError, ValueError))

    def test_last_block_bad_json_raises_even_if_earlier_good(self):
        text = fence(good()) + "```nervepack-report\n{oops\n```\n"
        with self.assertRaises(wr.BadReportJson):
            wr.extract(text)

    def test_block_inside_another_fence_is_ignored(self):
        text = ("````markdown\nExample:\n```nervepack-report\n%s\n```\n````\n"
                % json.dumps(good(summary="example")))
        with self.assertRaises(wr.NoReportBlock):
            wr.extract(text)

    def test_example_in_fence_then_real_block(self):
        example = "````markdown\n```nervepack-report\n{}\n```\n````\n"
        got = wr.extract(example + fence(good(summary="real")))
        self.assertEqual(got["summary"], "real")

    def test_longer_fence_and_tildes_not_required(self):
        text = "````nervepack-report\n%s\n````\n" % json.dumps(good())
        self.assertEqual(wr.extract(text), good())

    def test_crlf_line_endings(self):
        text = fence(good()).replace("\n", "\r\n")
        self.assertEqual(wr.extract(text), good())

    def test_unclosed_block_is_bad_json(self):
        text = "```nervepack-report\n%s\n" % json.dumps(good())
        # An unclosed fence runs to the end of the text. Valid JSON still parses.
        self.assertEqual(wr.extract(text), good())
        with self.assertRaises(wr.BadReportJson):
            wr.extract("```nervepack-report\n{\"schema\": ")

    def test_unicode_survives(self):
        obj = good(summary="café ✓")
        self.assertEqual(wr.extract(fence(obj))["summary"], "café ✓")

    def test_deep_nesting_is_bad_json_not_a_traceback(self):
        with self.assertRaises(wr.BadReportJson):
            wr.extract("```nervepack-report\n%s\n```\n" % ("[" * 5000))

    def test_unicode_line_separators_stay_inside_strings(self):
        obj = good(summary="a\u2028b\u0085c\u2029d\x0be\x0cf")
        text = "```nervepack-report\n" + json.dumps(obj, ensure_ascii=False) + "\n```\n"
        self.assertEqual(wr.extract(text), obj)

    def test_lone_cr_is_not_a_line_break_inside_a_value(self):
        obj = good(summary="a\rb")
        text = "```nervepack-report\n" + json.dumps(obj, ensure_ascii=False) + "\n```\n"
        self.assertEqual(wr.extract(text), obj)

    def test_earlier_bare_fence_does_not_hide_report(self):
        text = "```\nexample\n```\n\n" + fence(good(summary="later"))
        self.assertEqual(wr.extract(text)["summary"], "later")

    def test_earlier_other_fences_do_not_hide_report(self):
        cases = [("```", "```"), ("```python", "```"), ("````", "````"),
                 ("~~~", "~~~"), ("~~~text", "~~~")]
        for opener, closer in cases:
            text = "%s\ncode\n%s\n\n%s" % (opener, closer, fence(good(summary="later")))
            self.assertEqual(wr.extract(text)["summary"], "later", opener)

    def test_example_nested_in_same_length_fence_then_real_block(self):
        example = "```markdown\n" + fence(good(summary="example")) + "```\n"
        got = wr.extract(example + "\n" + fence(good(summary="real")))
        self.assertEqual(got["summary"], "real")

    def test_tilde_fence_hides_backtick_report_inside_it(self):
        text = "~~~\n" + fence(good(summary="quoted")) + "~~~\n"
        with self.assertRaises(wr.NoReportBlock):
            wr.extract(text)

    def test_fence_closed_by_longer_run_then_report(self):
        text = "```\ncode\n`````\n" + fence(good(summary="later"))
        self.assertEqual(wr.extract(text)["summary"], "later")

    def test_info_string_must_match_exactly(self):
        with self.assertRaises(wr.NoReportBlock):
            wr.extract(fence(good(), info="nervepack-report-x"))


class Render(unittest.TestCase):
    def test_shape(self):
        text = wr.render(good())
        lines = text.splitlines()
        self.assertEqual(lines[0], "```nervepack-report")
        self.assertEqual(lines[-1], "```")
        self.assertTrue(text.endswith("\n"))

    def test_round_trip(self):
        obj = good(state="input-required", needs="pick a base",
                   summary="café with ``` inside")
        self.assertEqual(wr.extract("prose\n" + wr.render(obj) + "tail\n"), obj)

    def test_fence_text_in_value_does_not_split_block(self):
        obj = good(summary="```\nnervepack-report\n```")
        self.assertEqual(wr.extract(wr.render(obj)), obj)

    def test_template_is_valid(self):
        self.assertEqual(wr.validate(wr.template()), [])
        self.assertEqual(wr.extract(wr.render(wr.template())), wr.template())

    def test_template_values(self):
        t = wr.template()
        self.assertEqual(t["schema"], wr.SCHEMA)
        self.assertIn(t["state"], wr.STATES)
        self.assertEqual(t["artifacts"], [])
        self.assertEqual(t["captured"], [])


class Cli(unittest.TestCase):
    def test_check_ok_stdin(self):
        r = run_cli(["check", "-"], stdin=("prose\n" + fence(good())).encode())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(text(r), "ok completed\n")

    def test_check_ok_file(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "report.md")
            with open(p, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(fence(good(state="failed")))
            r = run_cli(["check", p])
        self.assertEqual(r.returncode, 0)
        self.assertEqual(text(r), "ok failed\n")

    def test_check_errors_exit_1(self):
        bad = good(state="input-required")
        r = run_cli(["check", "-"], stdin=fence(bad).encode())
        self.assertEqual(r.returncode, 1)
        out = text(r)
        self.assertIn("needs", out)
        self.assertNotIn("ok", out.split()[0:1])

    def test_check_no_block_exit_1(self):
        r = run_cli(["check", "-"], stdin=b"no block here\n")
        self.assertEqual(r.returncode, 1)
        self.assertIn("no nervepack-report block", text(r))

    def test_check_bad_json_exit_1(self):
        r = run_cli(["check", "-"], stdin=b"```nervepack-report\n{x\n```\n")
        self.assertEqual(r.returncode, 1)
        self.assertIn("not valid JSON", text(r))

    def test_json_valid(self):
        r = run_cli(["check", "--json", "-"], stdin=fence(good()).encode())
        self.assertEqual(r.returncode, 0)
        self.assertEqual(json.loads(r.stdout), {
            "schema": "nervepack.worker-report/1", "valid": True,
            "errors": [], "state": "completed"})

    def test_json_invalid(self):
        bad = good(state="auth-required")
        r = run_cli(["check", "-", "--json"], stdin=fence(bad).encode())
        self.assertEqual(r.returncode, 1)
        data = json.loads(r.stdout)
        self.assertFalse(data["valid"])
        self.assertEqual(data["state"], "auth-required")
        self.assertEqual(len(data["errors"]), 1)
        self.assertIn("needs", data["errors"][0])

    def test_json_no_block(self):
        r = run_cli(["check", "--json", "-"], stdin=b"nothing\n")
        self.assertEqual(r.returncode, 1)
        data = json.loads(r.stdout)
        self.assertEqual(data["valid"], False)
        self.assertIsNone(data["state"])
        self.assertEqual(len(data["errors"]), 1)

    def test_json_bad_state_is_still_reported(self):
        r = run_cli(["check", "--json", "-"], stdin=fence(good(state="zzz")).encode())
        self.assertEqual(json.loads(r.stdout)["state"], "zzz")

    def test_template_cli(self):
        r = run_cli(["template"])
        self.assertEqual(r.returncode, 0)
        out = text(r)
        self.assertEqual(out, wr.render(wr.template()))
        self.assertEqual(wr.validate(wr.extract(out)), [])

    def test_template_passes_check(self):
        tpl = run_cli(["template"]).stdout
        r = run_cli(["check", "-"], stdin=tpl)
        self.assertEqual(r.returncode, 0)

    def test_usage_errors_exit_2(self):
        for args in ([], ["bogus"], ["check"], ["check", "a", "b"], ["check", "-", "--nope"]):
            r = run_cli(args)
            self.assertEqual(r.returncode, 2, args)
            self.assertIn("usage", r.stderr.decode())

    def test_missing_file_exit_2(self):
        r = run_cli(["check", os.path.join(HERE, "does-not-exist.md")])
        self.assertEqual(r.returncode, 2)
        self.assertIn("cannot read", r.stderr.decode())

    def test_non_utf8_input_does_not_crash(self):
        r = run_cli(["check", "-"], stdin=b"\xff\xfe prose\n" + fence(good()).encode())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(text(r), "ok completed\n")

    def test_non_utf8_stdout_does_not_crash(self):
        bad = good(state="café ✓")
        r = run_cli(["check", "-"], stdin=fence(bad).encode("utf-8"),
                    env={"PYTHONIOENCODING": "ascii"})
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertEqual(r.stderr, b"")
        out = text(r)
        self.assertIn("caf", out)


class CliPy(unittest.TestCase):
    """The module through `cli.py lint worker-report`."""

    CLI = os.path.join(SETUP, "..", "nervepack_engine", "cli.py")

    def cli(self, *args, stdin=None):
        return subprocess.run([sys.executable, self.CLI, "lint", "worker-report"] + list(args),
                              input=stdin, capture_output=True, timeout=60)

    def test_check_ok(self):
        r = self.cli("check", "-", stdin=fence(good()).encode())
        self.assertEqual((r.returncode, text(r)), (0, "ok completed\n"))

    def test_check_json_passes_through(self):
        r = self.cli("check", "--json", "-", stdin=fence(good(state="input-required")).encode())
        self.assertEqual(r.returncode, 1)
        data = json.loads(r.stdout)
        self.assertEqual((data["valid"], data["state"]), (False, "input-required"))

    def test_check_file_argument(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "r.md")
            with open(path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(fence(good(state="failed")))
            r = self.cli("check", path)
        self.assertEqual(text(r), "ok failed\n")

    def test_template(self):
        r = self.cli("template")
        self.assertEqual(r.returncode, 0)
        self.assertEqual(text(r), wr.render(wr.template()))

    def test_missing_args_exit_2(self):
        self.assertEqual(self.cli().returncode, 2)
        self.assertEqual(self.cli("check").returncode, 2)

    def test_unknown_lint_subcommand_still_refused(self):
        r = subprocess.run([sys.executable, self.CLI, "lint", "bogus"],
                           capture_output=True, timeout=60)
        self.assertEqual(r.returncode, 2)


class SizeCap(unittest.TestCase):
    def test_cap_is_ten_mib(self):
        self.assertEqual(wr.MAX_REPORT_BYTES, 10 * 1024 * 1024)

    def _run(self, argv, stdin_bytes=b"", cap=100):
        out, err = io.StringIO(), io.StringIO()
        stdin = mock.Mock(buffer=io.BytesIO(stdin_bytes))
        with mock.patch.object(wr, "MAX_REPORT_BYTES", cap), \
                mock.patch.object(sys, "stdin", stdin), \
                mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err):
            rc = wr.run(argv)
        return rc, out.getvalue(), err.getvalue()

    def test_stdin_over_cap(self):
        rc, out, err = self._run(["check", "-"], b"x" * 101)
        self.assertEqual(rc, 1)
        self.assertEqual(out, "report exceeds 0 MiB (100 bytes)\n")
        self.assertNotIn("Traceback", err)

    def test_stdin_at_cap_is_read(self):
        data = fence(good()).encode()
        rc, out, _ = self._run(["check", "-"], data, cap=len(data))
        self.assertEqual((rc, out), (0, "ok completed\n"))
        rc, out, _ = self._run(["check", "-"], data, cap=len(data) - 1)
        self.assertEqual(rc, 1)

    def test_stdin_over_cap_json(self):
        rc, out, _ = self._run(["check", "--json", "-"], b"x" * 500)
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out), {
            "schema": wr.SCHEMA, "valid": False,
            "errors": ["report exceeds 0 MiB (100 bytes)"], "state": None})

    def test_file_over_cap(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "big.md")
            with open(path, "wb") as fh:
                fh.write(b"y" * 101)
            rc, out, _ = self._run(["check", path])
            rc_json, out_json, _ = self._run(["check", "--json", path])
        self.assertEqual((rc, out), (1, "report exceeds 0 MiB (100 bytes)\n"))
        self.assertEqual(rc_json, 1)
        self.assertFalse(json.loads(out_json)["valid"])

    def test_read_stops_at_cap_plus_one(self):
        class Spy(io.BytesIO):
            asked = None

            def read(self, n=-1):
                Spy.asked = n
                return super().read(n)
        stdin = mock.Mock(buffer=Spy(b"z" * 1000))
        with mock.patch.object(wr, "MAX_REPORT_BYTES", 100), \
                mock.patch.object(sys, "stdin", stdin):
            with self.assertRaises(wr.ReportTooLarge):
                wr._read("-")
        self.assertEqual(Spy.asked, 101)

    def test_too_large_message_is_human_readable(self):
        size = wr.MAX_REPORT_BYTES + 1
        stdin = mock.Mock(buffer=io.BytesIO(b"x" * size))
        with mock.patch.object(sys, "stdin", stdin):
            with self.assertRaises(wr.ReportTooLarge) as cm:
                wr._read("-")
        self.assertIn("10 MiB", str(cm.exception))
        self.assertIn("%d bytes" % wr.MAX_REPORT_BYTES, str(cm.exception))

    def test_too_large_is_a_report_error(self):
        self.assertTrue(issubclass(wr.ReportTooLarge, wr.ReportError))


class LastResortGuard(unittest.TestCase):
    def test_unexpected_exception_is_one_line_exit_1(self):
        out, err = io.StringIO(), io.StringIO()
        stdin = mock.Mock(buffer=io.BytesIO(fence(good()).encode()))
        with mock.patch.object(wr, "validate", side_effect=RuntimeError("secret detail")), \
                mock.patch.object(sys, "stdin", stdin), \
                mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err):
            rc = wr.run(["check", "-"])
        self.assertEqual(rc, 1)
        self.assertEqual(err.getvalue(), "worker-report: internal error (RuntimeError)\n")
        self.assertEqual(out.getvalue(), "")

    def test_json_flag_gets_a_json_verdict_and_stderr_line(self):
        out, err = io.StringIO(), io.StringIO()
        stdin = mock.Mock(buffer=io.BytesIO(fence(good()).encode()))
        with mock.patch.object(wr, "validate", side_effect=RuntimeError("secret detail")), \
                mock.patch.object(sys, "stdin", stdin), \
                mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err):
            rc = wr.run(["check", "--json", "-"])
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out.getvalue()), {
            "schema": wr.SCHEMA, "valid": False,
            "errors": ["internal error (RuntimeError)"], "state": None})
        self.assertEqual(err.getvalue(), "worker-report: internal error (RuntimeError)\n")
        self.assertNotIn("secret detail", out.getvalue() + err.getvalue())

    def test_report_error_handling_unchanged(self):
        out = io.StringIO()
        stdin = mock.Mock(buffer=io.BytesIO(b"no block\n"))
        with mock.patch.object(sys, "stdin", stdin), mock.patch.object(sys, "stdout", out):
            self.assertEqual(wr.run(["check", "-"]), 1)
        self.assertIn("no nervepack-report block", out.getvalue())


class EmitGuard(unittest.TestCase):
    def test_unencodable_text_is_escaped(self):
        buf = io.BytesIO()
        stream = io.TextIOWrapper(buf, encoding="ascii", errors="strict", newline="\n")
        with mock.patch.object(sys, "stdout", stream):
            wr._emit("state café\n")
            stream.flush()
        self.assertEqual(buf.getvalue(), b"state caf\\xe9\n")

    def test_encodable_text_passes_through(self):
        buf = io.BytesIO()
        stream = io.TextIOWrapper(buf, encoding="utf-8", newline="\n")
        with mock.patch.object(sys, "stdout", stream):
            wr._emit("plain\n")
            stream.flush()
        self.assertEqual(buf.getvalue(), b"plain\n")


if __name__ == "__main__":
    unittest.main()
