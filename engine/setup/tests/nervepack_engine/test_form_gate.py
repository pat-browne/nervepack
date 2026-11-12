"""Tests for hooks.form_gate -- the PreToolUse durable-text form gate."""
import json
import ntpath
import os
import sys
import tempfile
import unittest
from unittest import mock

_HERE = os.path.dirname(os.path.abspath(__file__))
_ENGINE_SETUP = os.path.normpath(os.path.join(_HERE, "..", ".."))
_ENGINE_DIR = os.path.normpath(os.path.join(_HERE, "..", "..", ".."))
for _p in (_ENGINE_DIR, _ENGINE_SETUP, os.path.join(_ENGINE_DIR, "nervepack_engine")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from hooks import form_gate  # noqa: E402


class TestFormGatePaths(unittest.TestCase):
    def test_markdown_is_prose(self):
        self.assertTrue(form_gate._is_prose_path("/x/notes.md"))

    def test_python_is_not_prose(self):
        self.assertFalse(form_gate._is_prose_path("/x/thing.py"))

    def test_test_fixture_path_is_exempt(self):
        self.assertTrue(form_gate._is_exempt_path("/x/tests/data.md"))

    def test_planner_plan_file_is_exempt(self):
        self.assertTrue(form_gate._is_exempt_path("/r/.planner-plans/plan-ado-30089.md"))

    def test_planner_brief_is_exempt(self):
        self.assertTrue(form_gate._is_exempt_path("/r/briefs/ado_workitem-30089.md"))

    def test_every_planner_tracker_brief_is_exempt(self):
        for kind in ("ado_workitem", "github_issue", "jira_issue", "linear_issue"):
            self.assertTrue(form_gate._is_exempt_path("/r/briefs/%s-1.md" % kind), kind)

    def test_relative_planner_brief_is_exempt(self):
        self.assertTrue(form_gate._is_exempt_path("briefs/github_issue-12.md"))

    def test_other_brief_is_not_exempt(self):
        self.assertFalse(form_gate._is_exempt_path("/r/briefs/q3-summary.md"))

    def test_voiced_prose_glob_is_exempt(self):
        globs = os.path.expanduser("~/Code/example-site/**")
        with mock.patch.object(form_gate.np_toggle, "param",
                               side_effect=lambda k, d=None:
                               globs if k == "form_gate.exempt_globs" else d):
            target = os.path.expanduser("~/Code/example-site/src/post.md")
            self.assertTrue(form_gate._is_exempt_path(target))


class TestFormGateFailOpen(unittest.TestCase):
    def _run(self, payload, enabled=True, params=None):
        params = params or {}
        with mock.patch.object(form_gate.np_toggle, "enabled", return_value=enabled), \
             mock.patch.object(form_gate.np_toggle, "param",
                               side_effect=lambda k, d=None: params.get(k, d)):
            return form_gate.run(payload)

    def test_toggle_off_returns_empty(self):
        payload = json.dumps({"tool_name": "Write",
                              "tool_input": {"file_path": "/x/a.md",
                                             "content": "a; b"}})
        self.assertEqual(self._run(payload, enabled=False), "")

    def test_malformed_payload_returns_empty(self):
        self.assertEqual(self._run("not json at all"), "")

    def test_empty_payload_returns_empty(self):
        self.assertEqual(self._run(""), "")

    def test_non_dict_payload_returns_empty(self):
        self.assertEqual(self._run("[1,2,3]"), "")

    def test_unknown_tool_returns_empty(self):
        payload = json.dumps({"tool_name": "SomeFutureTool",
                              "tool_input": {"whatever": "a; b"}})
        self.assertEqual(self._run(payload), "")


class TestExtraction(unittest.TestCase):
    def test_write_markdown_yields_content(self):
        text, label = form_gate._extract(
            "Write", {"file_path": "/x/a.md", "content": "Hello there."})
        self.assertEqual(text, "Hello there.")
        self.assertIn("a.md", label)

    def test_write_python_yields_nothing(self):
        text, _ = form_gate._extract(
            "Write", {"file_path": "/x/a.py", "content": "a = 1; b = 2"})
        self.assertIsNone(text)

    def test_edit_uses_new_string(self):
        text, _ = form_gate._extract(
            "Edit", {"file_path": "/x/a.md",
                     "old_string": "old", "new_string": "new prose"})
        self.assertEqual(text, "new prose")

    def test_artifact_reads_the_file_from_disk(self):
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "page.html")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("<p>Body copy here.</p>")
        text, _ = form_gate._extract("Artifact", {"file_path": path})
        self.assertIn("Body copy here", text)

    def test_artifact_missing_file_yields_nothing(self):
        text, _ = form_gate._extract(
            "Artifact", {"file_path": "/nope/absent.html"})
        self.assertIsNone(text)

    def test_bash_git_commit_double_quoted(self):
        text, _ = form_gate._extract(
            "Bash", {"command": 'git commit -m "fix: it does not work"'})
        self.assertEqual(text, "fix: it does not work")

    def test_bash_git_commit_single_quoted(self):
        text, _ = form_gate._extract(
            "Bash", {"command": "git commit -m 'chore: tidy up'"})
        self.assertEqual(text, "chore: tidy up")

    def test_bash_non_commit_yields_nothing(self):
        text, _ = form_gate._extract("Bash", {"command": "ls -la; echo hi"})
        self.assertIsNone(text)

    def test_slack_message_text(self):
        text, _ = form_gate._extract(
            "mcp__abc__slack_send_message", {"text": "Shipping now."})
        self.assertEqual(text, "Shipping now.")

    def test_pull_request_description(self):
        text, _ = form_gate._extract(
            "mcp__abc__repo_pull_request_write",
            {"description": "Adds the thing."})
        self.assertEqual(text, "Adds the thing.")


class TestStripQuoted(unittest.TestCase):
    def test_blockquote_is_stripped(self):
        out = form_gate._strip_quoted("Mine.\n\n> Theirs; quoted.\n")
        self.assertNotIn(";", out)
        self.assertIn("Mine.", out)

    def test_heading_is_stripped(self):
        out = form_gate._strip_quoted("## A heading; with punctuation\n\nBody.")
        self.assertNotIn(";", out)
        self.assertIn("Body.", out)

    def test_html_tags_are_stripped(self):
        out = form_gate._strip_quoted('<p style="a; b">Copy.</p>')
        self.assertNotIn(";", out)
        self.assertIn("Copy.", out)


class TestChannels(unittest.TestCase):
    def _run(self, payload, params=None, lint=None):
        params = params or {}
        patches = [
            mock.patch.object(form_gate.np_toggle, "enabled", return_value=True),
            mock.patch.object(form_gate.np_toggle, "param",
                              side_effect=lambda k, d=None: params.get(k, d)),
            mock.patch.object(form_gate.np_toggle, "signal", return_value=None),
        ]
        if lint is not None:
            patches.append(mock.patch.object(form_gate, "_lint", return_value=lint))
        for p in patches:
            p.start()
        try:
            return form_gate.run(payload)
        finally:
            for p in reversed(patches):
                p.stop()

    def _write(self, content, name="a.md"):
        return json.dumps({"session_id": "s1", "tool_name": "Write",
                           "tool_input": {"file_path": "/x/" + name,
                                          "content": content}})

    def _clean(self, **over):
        v = {"em_dash": 0, "semicolon": 0, "contraction": 0,
             "marketing_adjective": 0, "passive_voice": 0}
        v.update(over)
        return {"violations": v, "total_per100w": 0.0}

    def test_semicolon_asks(self):
        out = self._run(self._write("A clause; another clause."),
                        lint=self._clean(semicolon=1))
        data = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(data["permissionDecision"], "ask")
        self.assertIn("semicolon", data["permissionDecisionReason"])

    def test_clean_prose_returns_empty(self):
        out = self._run(self._write("A clean sentence."), lint=self._clean())
        self.assertEqual(out, "")

    def test_rate_only_violation_warns_and_never_asks(self):
        out = self._run(self._write("The file was read by the parser."),
                        params={"form_gate.rate_threshold": "2.5"},
                        lint={"violations": {"passive_voice": 3},
                              "total_per100w": 9.0})
        data = json.loads(out)["hookSpecificOutput"]
        self.assertNotIn("permissionDecision", data)
        self.assertIn("additionalContext", data)

    def test_rate_below_threshold_returns_empty(self):
        out = self._run(self._write("Fine prose."),
                        params={"form_gate.rate_threshold": "2.5"},
                        lint={"violations": {"passive_voice": 1},
                              "total_per100w": 1.0})
        self.assertEqual(out, "")

    def test_categorical_off_downgrades_to_warn(self):
        out = self._run(self._write("A clause; another."),
                        params={"form_gate.categorical": "warn"},
                        lint=self._clean(semicolon=1))
        data = json.loads(out)["hookSpecificOutput"]
        self.assertNotIn("permissionDecision", data)
        self.assertIn("additionalContext", data)

    def test_reason_names_every_violated_rule(self):
        out = self._run(self._write("Text"),
                        lint=self._clean(semicolon=2, em_dash=1))
        reason = json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertIn("semicolon", reason)
        self.assertIn("em dash", reason)

    def test_absent_linter_allows(self):
        with mock.patch.object(form_gate, "_lint_path", return_value=None):
            out = self._run(self._write("A clause; another."))
        self.assertEqual(out, "")

    def test_linter_timeout_allows(self):
        import subprocess as sp
        with mock.patch.object(form_gate, "_lint_path", return_value="/x/lint.py"), \
             mock.patch.object(form_gate.subprocess, "run",
                               side_effect=sp.TimeoutExpired("lint", 5)):
            out = self._run(self._write("A clause; another."))
        self.assertEqual(out, "")

    def test_blockquoted_semicolon_allows(self):
        """Quoted material is stripped before the linter ever sees it."""
        captured = {}

        def fake_lint(text, timeout_s):
            captured["text"] = text
            return self._clean()

        with mock.patch.object(form_gate, "_lint", side_effect=fake_lint):
            out = self._run(self._write("Mine.\n\n> Theirs; quoted.\n"))
        self.assertEqual(out, "")
        self.assertNotIn(";", captured["text"])


class TestFormGateGlobSeparator(unittest.TestCase):
    """The exempt-glob list is separator-delimited, and a Windows absolute path
    opens with a drive letter and a colon. Splitting the list on a bare colon
    shreds `C:\\Users\\x` into `C` and `\\Users\\x`, and neither fragment matches
    anything. That fails toward "nothing is exempt", which is the direction that
    fires the gate on voiced prose."""

    def test_windows_drive_letter_survives_the_split(self):
        self.assertEqual(
            form_gate._split_globs(r"C:\Users\pat\Code\example-site\**"),
            [r"C:\Users\pat\Code\example-site\**"])

    def test_two_windows_globs_split_on_semicolon(self):
        self.assertEqual(
            form_gate._split_globs(r"C:\Users\pat\a\**;D:\notes\**"),
            [r"C:\Users\pat\a\**", r"D:\notes\**"])

    def test_posix_list_still_splits_on_colon(self):
        self.assertEqual(form_gate._split_globs("/home/pat/a/**:/srv/notes/**"),
                         ["/home/pat/a/**", "/srv/notes/**"])

    def test_blank_fragments_are_dropped(self):
        self.assertEqual(form_gate._split_globs(" : ;/home/pat/a/** "),
                         ["/home/pat/a/**"])

    def test_empty_value_yields_no_globs(self):
        self.assertEqual(form_gate._split_globs(""), [])


class TestFormGateWindowsPaths(unittest.TestCase):
    """`_is_exempt_path` under ntpath semantics, asserted on every platform.

    The Windows lane covers this too, but only there. Driving the module's own
    path helpers through ntpath keeps the case honest on Linux, where the whole
    class of separator bug is invisible."""

    def _under_ntpath(self, target, glob):
        with mock.patch.object(form_gate.os, "path", ntpath), \
             mock.patch.object(form_gate.np_toggle, "param",
                               side_effect=lambda k, d=None:
                               glob if k == "form_gate.exempt_globs" else d):
            return form_gate._is_exempt_path(target)

    def test_forward_slash_glob_matches_backslash_target(self):
        self.assertTrue(self._under_ntpath(
            r"C:\Users\pat\Code\example-site\src\post.md",
            "C:/Users/pat/Code/example-site/**"))

    def test_backslash_glob_matches_backslash_target(self):
        self.assertTrue(self._under_ntpath(
            r"C:\Users\pat\Code\example-site\src\post.md",
            r"C:\Users\pat\Code\example-site\**"))

    def test_unrelated_windows_path_is_not_exempt(self):
        self.assertFalse(self._under_ntpath(
            r"C:\Users\pat\Code\nervepack\README.md",
            "C:/Users/pat/Code/example-site/**"))

    def test_wildcardless_directory_glob_covers_its_children(self):
        self.assertTrue(self._under_ntpath(
            r"C:\Users\pat\Code\example-site\src\post.md",
            "C:/Users/pat/Code/example-site"))


class TestBlockMode(unittest.TestCase):
    """form_gate.categorical=block: deny-retry-twice-then-escalate."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._prior = os.environ.get("FORM_GATE_RETRY_DIR")
        os.environ["FORM_GATE_RETRY_DIR"] = os.path.join(self.tmp, "form-gate-retry")

    def tearDown(self):
        if self._prior is None:
            os.environ.pop("FORM_GATE_RETRY_DIR", None)
        else:
            os.environ["FORM_GATE_RETRY_DIR"] = self._prior

    def _run(self, payload, params=None, lint=None):
        params = dict(params or {})
        params.setdefault("form_gate.categorical", "block")
        notes = []
        patches = [
            mock.patch.object(form_gate.np_toggle, "enabled", return_value=True),
            mock.patch.object(form_gate.np_toggle, "param",
                              side_effect=lambda k, d=None: params.get(k, d)),
            mock.patch.object(form_gate.np_toggle, "signal", return_value=None),
            mock.patch.object(form_gate.np_capture, "append_note",
                              side_effect=lambda rec: notes.append(rec) or True),
        ]
        if lint is not None:
            patches.append(mock.patch.object(form_gate, "_lint", return_value=lint))
        for p in patches:
            p.start()
        try:
            out = form_gate.run(payload)
        finally:
            for p in reversed(patches):
                p.stop()
        return out, notes

    def _write(self, content, name="a.md", sid="s1"):
        return json.dumps({"session_id": sid, "cwd": "/x", "tool_name": "Write",
                           "tool_input": {"file_path": "/x/" + name,
                                          "content": content}})

    def _violations(self, over=None, **kw):
        # Keys mirror np-ste-lint.py verbatim, including the (>20w)/(>6s)
        # suffixes the real linter emits. Pass the suffixed length keys via the
        # `over` dict, since they are not valid Python kwarg names.
        v = {"em_dash": 0, "semicolon": 0, "contraction": 0,
             "marketing_adjective": 0, "long_sentence(>20w)": 0,
             "long_paragraph(>6s)": 0}
        v.update(kw)
        if over:
            v.update(over)
        return {"violations": v, "total_per100w": 0.0}

    def test_deny_under_budget(self):
        out, notes = self._run(self._write("A clause; another."),
                               lint=self._violations(semicolon=1))
        data = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(data["permissionDecision"], "deny")
        self.assertIn("semicolon", data["permissionDecisionReason"])
        self.assertEqual(notes, [])

    def test_escalates_to_context_only_at_counter_two_and_emits_struggle(self):
        payload = self._write("A clause; another.")
        lint = self._violations(semicolon=1)
        out1, notes1 = self._run(payload, lint=lint)
        out2, notes2 = self._run(payload, lint=lint)
        out3, notes3 = self._run(payload, lint=lint)

        self.assertEqual(json.loads(out1)["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertEqual(json.loads(out2)["hookSpecificOutput"]["permissionDecision"], "deny")
        data3 = json.loads(out3)["hookSpecificOutput"]
        self.assertNotIn("permissionDecision", data3)
        self.assertNotIn("permissionDecisionReason", data3)
        self.assertIn("semicolon", data3["additionalContext"])
        self.assertIn("np-ste-lint.py", data3["additionalContext"])

        self.assertEqual(notes1, [])
        self.assertEqual(notes2, [])
        self.assertEqual(len(notes3), 1)
        self.assertEqual(notes3[0]["session_id"], "s1")
        self.assertEqual(len(notes3[0]["struggles"]), 1)
        self.assertIn("semicolon", notes3[0]["struggles"][0]["symptom"])

    def test_counter_clears_after_clean_pass(self):
        payload = self._write("A clause; another.")
        dirty = self._violations(semicolon=1)
        clean = self._violations()

        out1, _ = self._run(payload, lint=dirty)
        self.assertEqual(json.loads(out1)["hookSpecificOutput"]["permissionDecision"], "deny")

        out2, _ = self._run(payload, lint=clean)
        self.assertEqual(out2, "")

        # counter was cleared by the clean pass, so this starts over at deny
        # rather than escalating.
        out3, _ = self._run(payload, lint=dirty)
        self.assertEqual(json.loads(out3)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_fail_open_on_corrupt_counter_file(self):
        payload = self._write("A clause; another.")
        path = form_gate._retry_path("s1", "/x/a.md")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("not-a-number")

        out, _ = self._run(payload, lint=self._violations(semicolon=1))
        data = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(data["permissionDecision"], "deny")

    def test_contraction_alone_does_not_block(self):
        out, _ = self._run(self._write("It's fine."),
                           lint=self._violations(contraction=1))
        self.assertEqual(out, "")

    def test_long_sentence_blocks(self):
        out, _ = self._run(self._write("Text"),
                           lint=self._violations({"long_sentence(>20w)": 1}))
        data = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(data["permissionDecision"], "deny")
        self.assertIn("long sentence", data["permissionDecisionReason"])

    def test_long_paragraph_blocks(self):
        out, _ = self._run(self._write("Text"),
                           lint=self._violations({"long_paragraph(>6s)": 1}))
        data = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(data["permissionDecision"], "deny")
        self.assertIn("long paragraph", data["permissionDecisionReason"])

    def test_failed_counter_write_escalates_not_denies(self):
        # If the retry counter cannot be persisted, the gate must abstain
        # rather than deny -- a stuck counter reads 0 forever, so denying
        # would trap the user in permanent denies with no escalation.
        payload = self._write("A clause; another.")
        with mock.patch.object(form_gate, "_write_retry", return_value=False):
            out, notes = self._run(payload, lint=self._violations(semicolon=1))
        data = json.loads(out)["hookSpecificOutput"]
        self.assertNotIn("permissionDecision", data)
        self.assertIn("tuning", data["additionalContext"])
        self.assertEqual(len(notes), 1)

    def test_ask_mode_unaffected_by_block_helpers(self):
        """ask/warn/off keep returning ask/allow, never deny, when categorical
        is not block -- TestChannels covers the bulk of this; this asserts the
        new `block` branch in run() does not leak into the other modes."""
        out, notes = self._run(self._write("A clause; another."),
                               params={"form_gate.categorical": "ask"},
                               lint=self._violations(semicolon=1))
        data = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(data["permissionDecision"], "ask")
        self.assertEqual(notes, [])


class TestCommentLint(unittest.TestCase):
    """form_gate.comment_ext -- code-comment linting, inert by default."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self._prior = os.environ.get("FORM_GATE_RETRY_DIR")
        os.environ["FORM_GATE_RETRY_DIR"] = os.path.join(self.tmp, "form-gate-retry")

    def tearDown(self):
        if self._prior is None:
            os.environ.pop("FORM_GATE_RETRY_DIR", None)
        else:
            os.environ["FORM_GATE_RETRY_DIR"] = self._prior

    def test_comment_ext_accepts_colon_joined_list(self):
        # np_toggle splits the params field on commas, so a conf-set list must
        # be colon-joined. _comment_ext must split it back into every extension.
        with mock.patch.object(
                form_gate.np_toggle, "param",
                side_effect=lambda k, d=None:
                ".py:.ts:.sh" if k == "form_gate.comment_ext" else d):
            self.assertEqual(form_gate._comment_ext(), (".py", ".ts", ".sh"))

    def test_nonpositive_block_max_falls_back_to_default(self):
        for bad in ("-5", "0"):
            with mock.patch.object(
                    form_gate.np_toggle, "param",
                    side_effect=lambda k, d=None, b=bad:
                    b if k == "form_gate.comment_block_max" else d):
                self.assertEqual(form_gate._comment_block_max(),
                                 form_gate._COMMENT_BLOCK_MAX_DEFAULT)

    def _run(self, payload, params=None, lint=None):
        params = dict(params or {})
        patches = [
            mock.patch.object(form_gate.np_toggle, "enabled", return_value=True),
            mock.patch.object(form_gate.np_toggle, "param",
                              side_effect=lambda k, d=None: params.get(k, d)),
            mock.patch.object(form_gate.np_toggle, "signal", return_value=None),
            mock.patch.object(form_gate.np_capture, "append_note", return_value=True),
        ]
        if lint is not None:
            patches.append(mock.patch.object(form_gate, "_lint", return_value=lint))
        for p in patches:
            p.start()
        try:
            return form_gate.run(payload)
        finally:
            for p in reversed(patches):
                p.stop()

    def _write(self, content, name="a.py", sid="s1"):
        return json.dumps({"session_id": sid, "cwd": "/x", "tool_name": "Write",
                           "tool_input": {"file_path": "/x/" + name,
                                          "content": content}})

    def _clean(self):
        return {"violations": {
            "em_dash": 0, "semicolon": 0, "contraction": 0,
            "marketing_adjective": 0, "long_sentence(>20w)": 0,
            "long_paragraph(>6s)": 0}, "total_per100w": 0.0}

    def _dirty(self, **over):
        v = {"em_dash": 0, "semicolon": 0, "contraction": 0,
             "marketing_adjective": 0, "long_sentence(>20w)": 0,
             "long_paragraph(>6s)": 0}
        v.update(over)
        return {"violations": v, "total_per100w": 0.0}

    def test_scoped_python_comment_with_semicolon_blocks(self):
        payload = self._write("# a clause; another clause\ncode = 1\n")
        out = self._run(payload,
                        params={"form_gate.categorical": "block",
                                "form_gate.comment_ext": ".py"},
                        lint=self._dirty(semicolon=1))
        data = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(data["permissionDecision"], "deny")
        self.assertIn("semicolon", data["permissionDecisionReason"])

    def test_clean_python_comment_passes(self):
        payload = self._write("# a clean note\ncode = 1\n")
        out = self._run(payload,
                        params={"form_gate.categorical": "block",
                                "form_gate.comment_ext": ".py"},
                        lint=self._clean())
        self.assertEqual(out, "")

    def test_long_comment_block_blocks_with_label(self):
        content = "\n".join("# line %d" % i for i in range(1, 6)) + "\ncode = 1\n"
        payload = self._write(content)
        out = self._run(payload,
                        params={"form_gate.categorical": "block",
                                "form_gate.comment_ext": ".py",
                                "form_gate.comment_block_max": "3"},
                        lint=self._clean())
        data = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(data["permissionDecision"], "deny")
        self.assertIn("long comment block", data["permissionDecisionReason"])
        self.assertIn("3", data["permissionDecisionReason"])

    def test_comment_ext_empty_by_default_leaves_python_write_ungated(self):
        payload = self._write("# a clause; another clause\ncode = 1\n")
        out = self._run(payload,
                        params={"form_gate.categorical": "block"},
                        lint=self._dirty(semicolon=1))
        self.assertEqual(out, "")

    def test_prose_file_path_unchanged_and_never_gets_long_comment_block(self):
        payload = self._write("A short clean sentence.", name="a.md")
        out = self._run(payload,
                        params={"form_gate.categorical": "block",
                                "form_gate.comment_ext": ".py",
                                "form_gate.comment_block_max": "1"},
                        lint=self._clean())
        self.assertEqual(out, "")


if __name__ == "__main__":
    unittest.main()
