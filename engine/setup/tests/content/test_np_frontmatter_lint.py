# np-test: content | happy
"""`cli.py lint frontmatter`: advisory lint of wiki page frontmatter against
engine/setup/frontmatter-keys.json. Fixtures are built per test in a temp layer."""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

_HERE = os.path.dirname(os.path.abspath(__file__))
_SETUP = os.path.normpath(os.path.join(_HERE, "..", ".."))
_ENGINE = os.path.normpath(os.path.join(_SETUP, "..", "nervepack_engine"))
_CLI = os.path.join(_ENGINE, "cli.py")
_REGISTRY = os.path.join(_SETUP, "frontmatter-keys.json")
for _p in (_SETUP, _ENGINE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import np_frontmatter_lint as fl  # noqa: E402

MANIFEST = {
    "schema": 1,
    "index": "INDEX.md",
    "links": "wikilink",
    "routes": {
        "knowledge": {"variants": [
            {"name": "concept", "path": "wiki/concepts/{topic}/{topic}.md",
             "frontmatter": {"kind": "concept"}, "when": "no sources"},
            {"name": "topic", "path": "wiki/topics/{topic}/{topic}.md",
             "frontmatter": {"kind": "topic"}, "when": "owns sources"},
        ]},
        "reference": {"path": "wiki/topics/{topic}/{name}.md",
                      "frontmatter": {"kind": "reference"}, "when": "source"},
    },
}

REFERENCE = """---
name: rust-book
source_url: https://doc.rust-lang.org/book/
version: "1.80"
captured_date: 2026-06-22
scope: "ownership chapters"
license: "MIT"
topic: rust
kind: reference
---
body
"""
TOPIC = """---
name: rust
kind: topic
last_updated: 2026-06-24
sources:
  - rust-book
---
body
"""
CONCEPT = """---
name: nervepack
kind: concept
last_updated: 2026-06-24
sources: ["rust-book"]
---
body
"""


def _write(root, rel, text):
    path = os.path.join(root, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="npfmlint-")
        self.home = tempfile.mkdtemp(prefix="nphome-")
        _write(self.root, ".nervepack/layout.json", json.dumps(MANIFEST))
        _write(self.root, "wiki/topics/rust/rust-book.md", REFERENCE)
        _write(self.root, "wiki/topics/rust/rust.md", TOPIC)
        _write(self.root, "wiki/concepts/nervepack/nervepack.md", CONCEPT)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)
        shutil.rmtree(self.home, ignore_errors=True)

    def scan(self):
        return fl.scan(self.root, fl.load_registry(_REGISTRY))

    def codes(self):
        _, findings = self.scan()
        return sorted((f["path"], f["code"]) for f in findings)

    def cli(self, *args):
        env = dict(os.environ, HOME=self.home, USERPROFILE=self.home)
        return subprocess.run(
            [sys.executable, _CLI, "lint", "frontmatter", "--root", self.root] + list(args),
            capture_output=True, text=True, encoding="utf-8", env=env)


class TestRegistry(unittest.TestCase):
    def setUp(self):
        self.reg = fl.load_registry(_REGISTRY)

    def test_registry_declares_the_three_kinds(self):
        self.assertEqual(set(self.reg["kinds"]), {"reference", "topic", "concept"})

    def test_every_listed_key_has_a_known_type(self):
        known = {"string", "date", "list"}
        for kind, spec in self.reg["kinds"].items():
            for key in spec["required"] + spec["optional"]:
                self.assertIn(self.reg["types"].get(key), known,
                              "%s key %r has no valid type" % (kind, key))

    def test_required_and_optional_do_not_overlap(self):
        for kind, spec in self.reg["kinds"].items():
            self.assertEqual(set(spec["required"]) & set(spec["optional"]), set(), kind)

    def test_reference_requires_the_agents_md_source_keys(self):
        want = {"name", "source_url", "version", "captured_date", "scope",
                "license", "topic", "kind"}
        self.assertEqual(set(self.reg["kinds"]["reference"]["required"]), want)

    def test_bad_registry_is_rejected(self):
        d = tempfile.mkdtemp(prefix="npreg-")
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "r.json")
        with open(p, "w", encoding="utf-8") as fh:
            json.dump({"schema": 1, "kinds": {"topic": {"required": ["x"], "optional": []}},
                       "types": {}}, fh)
        with self.assertRaises(ValueError):
            fl.load_registry(p)


class TestScan(Base):
    def test_clean_fixture_has_zero_findings(self):
        files, findings = self.scan()
        self.assertEqual(files, 3)
        self.assertEqual(findings, [])

    def test_missing_required_key(self):
        _write(self.root, "wiki/topics/rust/rust-book.md",
               REFERENCE.replace("license: \"MIT\"\n", ""))
        _, findings = self.scan()
        self.assertEqual([(f["code"], f["detail"]) for f in findings],
                         [("missing-required", "license")])

    def test_unknown_key(self):
        _write(self.root, "wiki/topics/rust/rust.md",
               TOPIC.replace("kind: topic\n", "kind: topic\nmood: calm\n"))
        _, findings = self.scan()
        self.assertEqual([(f["code"], f["detail"]) for f in findings],
                         [("unknown-key", "mood")])

    def test_unknown_kind_reports_once_and_skips_key_checks(self):
        _write(self.root, "wiki/topics/rust/rust.md", "---\nname: rust\nkind: essay\n---\n")
        _, findings = self.scan()
        self.assertEqual([(f["code"], f["detail"]) for f in findings],
                         [("unknown-kind", fl.KIND_DETAIL)])

    def test_missing_kind_is_unknown_kind(self):
        _write(self.root, "wiki/topics/rust/rust.md", "---\nname: rust\n---\n")
        self.assertEqual([c for _, c in self.codes()], ["unknown-kind"])

    def test_non_iso_date_on_a_reference(self):
        _write(self.root, "wiki/topics/rust/rust-book.md",
               REFERENCE.replace("2026-06-22", "06/22/2026"))
        _, findings = self.scan()
        self.assertEqual([(f["code"], f["detail"]) for f in findings],
                         [("bad-date", "captured_date")])

    def test_impossible_calendar_date_is_bad(self):
        _write(self.root, "wiki/topics/rust/rust-book.md",
               REFERENCE.replace("2026-06-22", "2026-13-45"))
        self.assertEqual([c for _, c in self.codes()], ["bad-date"])

    def test_list_key_given_a_scalar(self):
        _write(self.root, "wiki/concepts/nervepack/nervepack.md",
               CONCEPT.replace('sources: ["rust-book"]', "sources: rust-book"))
        self.assertEqual([c for _, c in self.codes()], ["bad-list"])

    def test_empty_list_and_block_list_are_valid(self):
        _write(self.root, "wiki/concepts/nervepack/nervepack.md",
               CONCEPT.replace('["rust-book"]', "[]"))
        self.assertEqual(self.codes(), [])

    def test_block_list_is_valid(self):
        _write(self.root, "wiki/concepts/nervepack/nervepack.md",
               CONCEPT.replace('sources: ["rust-book"]', "sources:\n  - item1\n  - item2"))
        self.assertEqual(self.codes(), [])
        fm = fl.parse(CONCEPT.replace('sources: ["rust-book"]', "sources:\n  - item1\n  - item2"))
        self.assertEqual(fm["sources"], ["item1", "item2"])

    def test_file_without_frontmatter(self):
        _write(self.root, "wiki/concepts/nervepack/nervepack.md", "# just a heading\n")
        _, findings = self.scan()
        self.assertEqual([f["code"] for f in findings], ["no-frontmatter"])
        self.assertEqual(findings[0]["path"], "wiki/concepts/nervepack/nervepack.md")

    def test_unterminated_frontmatter_counts_as_none(self):
        _write(self.root, "wiki/concepts/nervepack/nervepack.md", "---\nname: x\nkind: concept\n")
        self.assertEqual([c for _, c in self.codes()], ["no-frontmatter"])

    def test_folded_scalar_and_inline_list_parse_without_noise(self):
        _write(self.root, "wiki/topics/rust/rust.md",
               "---\nname: rust\nkind: topic\ndescription: >\n  folded text\n"
               "  more: text\ntags: [a, b]\n---\n")
        _, findings = self.scan()
        self.assertEqual(sorted(f["detail"] for f in findings), ["description", "tags"])

    def test_unreadable_file_is_a_finding_not_a_crash(self):
        real = fl._read_text

        def flaky(path):
            if path.endswith("rust.md") and not path.endswith("rust-book.md"):
                raise OSError("denied")
            return real(path)
        with mock.patch.object(fl, "_read_text", side_effect=flaky):
            _, findings = self.scan()
        self.assertEqual([f["code"] for f in findings], ["unreadable"])

    def test_pages_outside_the_wiki_routes_are_not_scanned(self):
        _write(self.root, "docs/notes.md", "no frontmatter here\n")
        _write(self.root, "wiki/README.md", "# index\n")
        files, findings = self.scan()
        self.assertEqual((files, findings), (3, []))


class TestCli(Base):
    def test_advisory_exits_zero_even_with_findings(self):
        _write(self.root, "wiki/concepts/nervepack/nervepack.md", "# bare\n")
        r = self.cli()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("no-frontmatter", r.stdout)

    def test_strict_exits_one_on_a_finding(self):
        _write(self.root, "wiki/concepts/nervepack/nervepack.md", "# bare\n")
        self.assertEqual(self.cli("--strict").returncode, 1)

    def test_strict_exits_zero_when_clean(self):
        r = self.cli("--strict")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_json_shape_and_counts(self):
        _write(self.root, "wiki/concepts/nervepack/nervepack.md", "# bare\n")
        _write(self.root, "wiki/topics/rust/rust-book.md",
               REFERENCE.replace("2026-06-22", "soon"))
        r = self.cli("--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        data = json.loads(r.stdout)
        self.assertEqual(set(data), {"schema", "files", "findings", "counts"})
        self.assertEqual(data["files"], 3)
        self.assertEqual(data["counts"], {"bad-date": 1, "no-frontmatter": 1})
        for f in data["findings"]:
            self.assertEqual(set(f), {"path", "code", "detail"})

    def test_custom_registry_flag(self):
        d = tempfile.mkdtemp(prefix="npreg-")
        self.addCleanup(shutil.rmtree, d, True)
        with open(_REGISTRY, encoding="utf-8") as fh:
            reg = json.load(fh)
        reg["kinds"]["topic"]["required"].append("last_updated")
        reg["kinds"]["topic"]["optional"].remove("last_updated")
        p = os.path.join(d, "r.json")
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(reg, fh)
        _write(self.root, "wiki/topics/rust/rust.md", "---\nname: rust\nkind: topic\n---\n")
        data = json.loads(self.cli("--json", "--registry", p).stdout)
        self.assertEqual(data["counts"], {"missing-required": 1})

    def test_unreadable_registry_is_advisory_unless_strict(self):
        missing = os.path.join(self.home, "nope.json")
        self.assertEqual(self.cli("--registry", missing).returncode, 0)
        self.assertEqual(self.cli("--registry", missing, "--strict").returncode, 1)

    def test_unknown_lint_subcommand_is_refused(self):
        r = subprocess.run([sys.executable, _CLI, "lint", "bogus"],
                           capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 2)

    def test_run_writes_to_stdout_in_process(self):
        out = io.StringIO()
        with mock.patch.object(sys, "stdout", out):
            rc = fl.run(["--root", self.root])
        self.assertEqual(rc, 0)
        self.assertIn("0 findings", out.getvalue())


class TestArgParsing(unittest.TestCase):
    def test_value_flag_refuses_a_flag_as_its_value(self):
        with self.assertRaises(ValueError) as cm:
            fl._parse_args(["--root", "--json"])
        self.assertIn("--root needs a value", str(cm.exception))

    def test_value_flag_refuses_a_missing_value(self):
        with self.assertRaises(ValueError) as cm:
            fl._parse_args(["--registry"])
        self.assertIn("--registry needs a value", str(cm.exception))

    def test_value_flag_takes_a_plain_value(self):
        self.assertEqual(fl._parse_args(["--root", "/x", "--json"])["root"], "/x")


class TestReviewFixes(Base):
    def test_list_valued_kind_is_one_unknown_kind_and_exit_zero(self):
        _write(self.root, "wiki/topics/rust/rust.md",
               "---\nname: rust\nkind: [topic, concept]\n---\n")
        _, findings = self.scan()
        self.assertEqual([f["code"] for f in findings], ["unknown-kind"])
        r = self.cli()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("unknown-kind", r.stdout)

    def test_no_frontmatter_value_reaches_the_output(self):
        s = "SECRETVAL"
        _write(self.root, "wiki/topics/rust/rust-book.md",
               REFERENCE.replace("2026-06-22", s))
        _write(self.root, "wiki/topics/rust/rust.md",
               "---\nname: rust\nkind: " + s + "\n---\n")
        _write(self.root, "wiki/concepts/nervepack/nervepack.md",
               CONCEPT.replace('sources: ["rust-book"]', "sources: " + s)
               .replace("kind: concept\n", "kind: concept\nmood: " + s + "\n"))
        for args in ([], ["--json"]):
            r = self.cli(*args)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotIn(s, r.stdout + r.stderr)
        self.assertGreaterEqual(len(json.loads(self.cli("--json").stdout)["findings"]), 4)

    def test_unreadable_detail_is_a_fixed_string(self):
        def boom(path):
            raise OSError("denied /abs/secret/path")
        with mock.patch.object(fl, "_read_text", side_effect=boom):
            _, findings = self.scan()
        self.assertTrue(findings)
        for f in findings:
            self.assertEqual(f["detail"], fl.UNREADABLE_DETAIL)

    def test_malformed_registry_shapes_are_advisory(self):
        shapes = ["[]", "null",
                  '{"types":{"x":"string"},"kinds":{"k":[]}}',
                  '{"types":{"a":"string"},"kinds":{"k":{"required":[{"a":1}],"optional":[]}}}']
        for text in shapes:
            p = os.path.join(self.home, "r.json")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(text)
            r = self.cli("--registry", p)
            self.assertEqual(r.returncode, 0, text + r.stderr)
            self.assertIn("cannot read registry", r.stderr)
            self.assertEqual(self.cli("--registry", p, "--strict").returncode, 1, text)

    def test_frontmatter_not_closed_inside_the_head_is_none(self):
        pad = "".join("x%d: 1\n" % i for i in range(fl.HEAD_BYTES // 6))
        _write(self.root, "wiki/concepts/nervepack/nervepack.md",
               "---\nname: n\nkind: concept\n" + pad + "---\nbody\n")
        self.assertEqual([c for _, c in self.codes()], ["no-frontmatter"])

    def test_long_body_after_closed_frontmatter_is_fine(self):
        _write(self.root, "wiki/concepts/nervepack/nervepack.md",
               CONCEPT + "y" * (fl.HEAD_BYTES * 3))
        self.assertEqual(self.codes(), [])

    def test_symlink_leaving_the_root_is_skipped(self):
        outside = tempfile.mkdtemp(prefix="npout-")
        self.addCleanup(shutil.rmtree, outside, True)
        target = os.path.join(outside, "t.md")
        with open(target, "w", encoding="utf-8") as fh:
            fh.write("no frontmatter\n")
        try:
            os.symlink(target, os.path.join(self.root, "wiki", "concepts", "nervepack", "out.md"))
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        files, findings = self.scan()
        self.assertEqual((files, findings), (3, []))

    def test_fifo_is_skipped(self):
        if not hasattr(os, "mkfifo"):
            self.skipTest("no mkfifo")
        os.mkfifo(os.path.join(self.root, "wiki", "concepts", "nervepack", "pipe.md"))
        files, findings = self.scan()
        self.assertEqual((files, findings), (3, []))

    def test_four_dash_line_does_not_close_frontmatter(self):
        _write(self.root, "wiki/concepts/nervepack/nervepack.md",
               "---\nname: n\nkind: concept\n----\nbody\n")
        self.assertEqual([c for _, c in self.codes()], ["no-frontmatter"])

    def test_missing_root_and_manifestless_root_hint_on_stderr(self):
        missing = os.path.join(self.home, "nope")
        for root in (missing, self.home):
            r = subprocess.run([sys.executable, _CLI, "lint", "frontmatter", "--root", root],
                               capture_output=True, text=True, encoding="utf-8",
                               env=dict(os.environ, HOME=self.home, USERPROFILE=self.home))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("no wiki routes resolved", r.stderr)

    def test_crlf_page_is_clean(self):
        _write(self.root, "wiki/concepts/nervepack/nervepack.md", CONCEPT)
        path = os.path.join(self.root, "wiki", "concepts", "nervepack", "nervepack.md")
        with open(path, "wb") as fh:
            fh.write(CONCEPT.replace("\n", "\r\n").encode("utf-8"))
        self.assertEqual(self.codes(), [])

    def test_bom_page_is_clean(self):
        path = os.path.join(self.root, "wiki", "concepts", "nervepack", "nervepack.md")
        with open(path, "wb") as fh:
            fh.write(b"\xef\xbb\xbf" + CONCEPT.encode("utf-8"))
        self.assertEqual(self.codes(), [])


    def _run_with_failing_reconfigure(self, exc):
        class Stream(io.StringIO):
            def reconfigure(self, **_kw):
                raise exc

        out = Stream()
        with mock.patch.object(sys, "stdout", out):
            rc = fl.run(["--root", self.root])
        self.assertEqual(rc, 0)
        self.assertIn("0 findings", out.getvalue())

    def test_reconfigure_typeerror_does_not_abort_the_report(self):
        self._run_with_failing_reconfigure(TypeError("bad kwargs"))

    def test_reconfigure_oserror_does_not_abort_the_report(self):
        self._run_with_failing_reconfigure(OSError("closed"))

    def test_layout_failure_names_the_type_not_the_message(self):
        err = io.StringIO()
        with mock.patch.object(fl, "wiki_dirs", side_effect=KeyError("SECRET-VALUE")), \
                mock.patch.object(sys, "stderr", err):
            files, findings = self.scan()
        self.assertEqual((files, findings), (0, []))
        self.assertIn("layout resolution failed (KeyError)", err.getvalue())
        self.assertNotIn("SECRET-VALUE", err.getvalue())

    def test_layout_failure_does_not_also_print_the_no_routes_message(self):
        err = io.StringIO()
        with mock.patch.object(fl, "wiki_dirs", side_effect=KeyError("x")), \
                mock.patch.object(sys, "stderr", err):
            self.scan()
        self.assertIn("layout resolution failed", err.getvalue())
        self.assertNotIn("no wiki routes", err.getvalue())

    def test_resolved_layout_without_routes_still_prints_no_routes(self):
        err = io.StringIO()
        with mock.patch.object(fl, "wiki_dirs", return_value=[]), \
                mock.patch.object(sys, "stderr", err):
            self.scan()
        self.assertIn("no wiki routes resolved", err.getvalue())
        self.assertNotIn("layout resolution failed", err.getvalue())

    def _run_ascii_stdout(self, *args):
        _write(self.root, "wiki/topics/rust/caf\u00e9.md", "no frontmatter\n")
        raw = io.BytesIO()
        out = io.TextIOWrapper(raw, encoding="ascii")
        out.reconfigure = mock.Mock(side_effect=OSError("closed"))
        with mock.patch.object(sys, "stdout", out):
            rc = fl.run(["--root", self.root] + list(args))
        out.flush()
        return rc, raw.getvalue().decode("ascii")

    def test_non_ascii_path_prints_on_non_utf8_stdout_text_mode(self):
        rc, text = self._run_ascii_stdout()
        self.assertEqual(rc, 0)
        self.assertIn("1 findings", text)
        self.assertIn("caf", text)

    def test_non_ascii_path_prints_on_non_utf8_stdout_json_mode(self):
        rc, text = self._run_ascii_stdout("--json")
        self.assertEqual(rc, 0)
        paths = [f["path"] for f in json.loads(text)["findings"]]
        self.assertEqual(paths, ["wiki/topics/rust/caf\u00e9.md"])


class TestRootsFailure(Base):
    def _run(self, exc, *args):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(fl, "_roots", wraps=fl._roots), \
             mock.patch("np_content.merge_roots", side_effect=exc), \
             mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err):
            rc = fl.run(list(args))
        return rc, out.getvalue(), err.getvalue()

    def test_roots_failure_is_advisory_without_a_traceback(self):
        for exc in (RuntimeError("boom"), OSError("disk")):
            rc, out, err = self._run(exc)
            self.assertEqual(rc, 0)
            self.assertEqual(err.count("could not resolve content roots"), 1)
            self.assertNotIn("Traceback", err + out)

    def test_roots_failure_under_strict_exits_one_like_a_bad_registry(self):
        rc, _, err = self._run(RuntimeError("boom"), "--strict")
        self.assertEqual(rc, 1)
        self.assertIn("could not resolve content roots", err)

    def test_roots_failure_keeps_json_valid(self):
        rc, out, _ = self._run(RuntimeError("boom"), "--json")
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out)["files"], 0)

    def test_explicit_root_never_calls_merge_roots(self):
        with mock.patch("np_content.merge_roots", side_effect=AssertionError("called")):
            out = io.StringIO()
            with mock.patch.object(sys, "stdout", out):
                self.assertEqual(fl.run(["--root", self.root]), 0)
        self.assertIn("0 findings", out.getvalue())


if __name__ == "__main__":
    unittest.main()
