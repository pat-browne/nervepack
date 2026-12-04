#!/usr/bin/env python3
"""Typed worker report block (nervepack.worker-report/1), stdlib only.

Spec: change-specs/feat-worker-report.md. Usage: check FILE|- [--json], template.
Exit 0 valid, 1 invalid report, 2 usage error or unreadable input.
"""
import json
import re
import sys

SCHEMA = "nervepack.worker-report/1"
INFO_STRING = "nervepack-report"
MAX_REPORT_BYTES = 10 * 1024 * 1024

STATES = ("submitted", "working", "input-required", "auth-required",
          "completed", "failed", "canceled", "rejected")
TERMINAL_STATES = ("completed", "failed", "canceled", "rejected")
NEEDS_STATES = ("input-required", "auth-required")

HOUSE_WORDS = {
    "in progress": "working",
    "waiting on me": "input-required",
    "paused": "input-required",
    "done": "completed",
}

CONTENT_KEYS = ("text", "url", "data", "raw")
_STRING_CONTENT_KEYS = ("text", "url", "raw")

_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


class ReportError(ValueError):
    """Base class for extract() failures."""


class NoReportBlock(ReportError):
    """The text holds no nervepack-report block."""


class ReportTooLarge(ReportError):
    """The input is larger than MAX_REPORT_BYTES."""


class BadReportJson(ReportError):
    """The last nervepack-report block is not a JSON object."""


def _closes(match, char, count):
    return (match is not None and match.group(1)[0] == char
            and len(match.group(1)) >= count and not match.group(2).strip())


def _blocks(text):
    """Yield (start_line, body) for each nervepack-report fence.

    A closed fence of another kind hides nothing after it. A report fence
    inside a longer open backtick fence, or inside a tilde fence, is ignored.
    """
    lines = [ln[:-1] if ln.endswith("\r") else ln for ln in text.split("\n")]
    outer = None
    i = 0
    while i < len(lines):
        m = _FENCE.match(lines[i])
        if not m:
            i += 1
            continue
        char, count, info = m.group(1)[0], len(m.group(1)), m.group(2).strip()
        if char == "`" and "`" in info:  # inline code, not a fence
            i += 1
            continue
        if outer is not None and _closes(m, *outer):
            outer = None
            i += 1
            continue
        is_report = char == "`" and info == INFO_STRING
        if is_report and (outer is None or (outer[0] == "`" and count >= outer[1])):
            start, body = i + 1, []
            i += 1
            while i < len(lines) and not _closes(_FENCE.match(lines[i]), "`", count):
                body.append(lines[i])
                i += 1
            i += 1
            yield start, "\n".join(body)
            continue
        if outer is None:
            outer = (char, count)
        i += 1


def extract(report_text):
    """Return the last nervepack-report block as a dict, or raise ReportError."""
    found = None
    for found in _blocks(report_text):
        pass
    if found is None:
        raise NoReportBlock("no %s block found" % INFO_STRING)
    start, body = found
    try:
        obj = json.loads(body)
    except RecursionError:
        raise BadReportJson("%s block (from line %d) is nested too deeply"
                            % (INFO_STRING, start))
    except ValueError as exc:
        raise BadReportJson("%s block (from line %d) is not valid JSON: %s"
                            % (INFO_STRING, start, exc))
    if not isinstance(obj, dict):
        raise BadReportJson("%s block (from line %d) must be a JSON object"
                            % (INFO_STRING, start))
    return obj


def normalize_state(word):
    """Map a state or house word to a state. Raise ValueError for anything else."""
    key = word.strip().lower() if isinstance(word, str) else None
    if key in STATES:
        return key
    if key in HOUSE_WORDS:
        return HOUSE_WORDS[key]
    raise ValueError("not a state or house word: %r" % (word,))


def _blank(val):
    return not isinstance(val, str) or not val.strip()


def _check_part(where, part, errors):
    if not isinstance(part, dict):
        errors.append("%s: part must be an object" % where)
        return
    present = [k for k in CONTENT_KEYS if k in part]
    if len(present) != 1:
        errors.append("%s: part needs exactly one of %s, found %d"
                      % (where, "/".join(CONTENT_KEYS), len(present)))
        return
    key = present[0]
    if key in _STRING_CONTENT_KEYS and not isinstance(part[key], str):
        errors.append("%s: %s must be a string" % (where, key))


def _check_artifacts(artifacts, errors):
    if not isinstance(artifacts, list):
        errors.append("artifacts: must be a list")
        return
    seen = set()
    for i, art in enumerate(artifacts):
        where = "artifacts[%d]" % i
        if not isinstance(art, dict):
            errors.append("%s: must be an object" % where)
            continue
        aid = art.get("artifactId")
        if _blank(aid):
            errors.append("%s: artifactId is required and must be a non-empty string"
                          % where)
        elif aid in seen:
            errors.append("%s: duplicate artifactId %r" % (where, aid))
        else:
            seen.add(aid)
        if "name" in art and not isinstance(art["name"], str):
            errors.append("%s: name must be a string" % where)
        parts = art.get("parts")
        if not isinstance(parts, list) or not parts:
            errors.append("%s: parts is required and must be a non-empty list" % where)
            continue
        for j, part in enumerate(parts):
            _check_part("%s.parts[%d]" % (where, j), part, errors)


def validate(obj):
    """Return a list of error strings. Empty when the report is valid."""
    if not isinstance(obj, dict):
        return ["report must be a JSON object"]
    errors = []
    if obj.get("schema") != SCHEMA:
        errors.append("schema: must be %r, got %r" % (SCHEMA, obj.get("schema")))
    state = obj.get("state")
    if state not in STATES:
        errors.append("state: %r is not one of %s" % (state, ", ".join(STATES)))
    if _blank(obj.get("summary")):
        errors.append("summary: required, must be a non-empty string")
    if "artifacts" in obj:
        _check_artifacts(obj["artifacts"], errors)
    needs = obj.get("needs")
    if state in NEEDS_STATES:
        if _blank(needs):
            errors.append("needs: required and non-empty when state is %s" % state)
    elif needs is not None and not isinstance(needs, str):
        errors.append("needs: must be a string")
    if "captured" in obj:
        captured = obj["captured"]
        if not isinstance(captured, list):
            errors.append("captured: must be a list")
        else:
            for i, item in enumerate(captured):
                if not isinstance(item, str):
                    errors.append("captured[%d]: must be a string" % i)
    return errors


def render(obj):
    """Return the fenced block text for obj."""
    return "```%s\n%s\n```\n" % (INFO_STRING, json.dumps(obj, indent=2, ensure_ascii=False))


def template():
    """An empty valid report for a brief to paste."""
    return {"schema": SCHEMA, "state": "completed", "summary": "one line",
            "artifacts": [], "needs": "", "captured": []}


def _emit(text):
    """Write to stdout. A non-UTF-8 stream gets backslash escapes, not a crash."""
    try:
        sys.stdout.write(text)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "ascii"
        sys.stdout.write(text.encode(enc, "backslashreplace").decode(enc))


USAGE = "usage: np_worker_report.py check FILE|- [--json] | template\n"


def _read(path):
    limit = MAX_REPORT_BYTES + 1
    if path == "-":
        data = sys.stdin.buffer.read(limit)
    else:
        with open(path, "rb") as fh:
            data = fh.read(limit)
    if len(data) > MAX_REPORT_BYTES:
        raise ReportTooLarge("report exceeds %d MiB (%d bytes)"
                             % (MAX_REPORT_BYTES // (1024 * 1024), MAX_REPORT_BYTES))
    return data.decode("utf-8", errors="replace")


def _check(args):
    as_json = "--json" in args
    rest = [a for a in args if a != "--json"]
    if len(rest) != 1 or rest[0].startswith("--"):
        sys.stderr.write(USAGE)
        return 2
    obj, errors = None, []
    try:
        obj = extract(_read(rest[0]))
        errors = validate(obj)
    except ReportError as exc:
        errors = [str(exc)]
    except OSError as exc:
        sys.stderr.write("np_worker_report: cannot read %s: %s\n"
                         % (rest[0], exc.strerror or type(exc).__name__))
        return 2
    state = obj.get("state") if isinstance(obj, dict) else None
    if not isinstance(state, str):
        state = None
    if as_json:
        _emit(json.dumps({"schema": SCHEMA, "valid": not errors,
                          "errors": errors, "state": state}) + "\n")
    elif errors:
        for err in errors:
            _emit(err + "\n")
    else:
        _emit("ok %s\n" % state)
    return 1 if errors else 0


def _run(argv):
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    except Exception:  # noqa: BLE001 - best effort
        pass
    if argv == ["template"]:
        _emit(render(template()))
        return 0
    if argv and argv[0] == "check":
        return _check(argv[1:])
    sys.stderr.write(USAGE)
    return 2


def run(argv):
    try:
        return _run(argv)
    except Exception as exc:  # noqa: BLE001 - last resort, never a traceback
        name = type(exc).__name__
        sys.stderr.write("worker-report: internal error (%s)\n" % name)
        if "--json" in argv:
            _emit(json.dumps({"schema": SCHEMA, "valid": False,
                              "errors": ["internal error (%s)" % name],
                              "state": None}) + "\n")
        return 1


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
