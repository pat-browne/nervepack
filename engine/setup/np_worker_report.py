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

_FENCE = re.compile(r"^ {0,3}(`{3,})(.*)$")


class ReportError(ValueError):
    """Base class for extract() failures."""


class NoReportBlock(ReportError):
    """The text holds no nervepack-report block."""


class BadReportJson(ReportError):
    """The last nervepack-report block is not a JSON object."""


def _blocks(text):
    """Yield (start_line, body) for each top-level nervepack-report fence."""
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        m = _FENCE.match(lines[i])
        if not m:
            i += 1
            continue
        ticks, info = len(m.group(1)), m.group(2).strip()
        if "`" in info:  # inline code, not a fence
            i += 1
            continue
        start, body = i + 1, []
        i += 1
        while i < len(lines):
            close = _FENCE.match(lines[i])
            if close and len(close.group(1)) >= ticks and not close.group(2).strip():
                break
            body.append(lines[i])
            i += 1
        i += 1
        if info == INFO_STRING:
            yield start, "\n".join(body)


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
    except ValueError as exc:
        raise BadReportJson("%s block (from line %d) is not valid JSON: %s"
                            % (INFO_STRING, start, exc))
    if not isinstance(obj, dict):
        raise BadReportJson("%s block (from line %d) must be a JSON object"
                            % (INFO_STRING, start))
    return obj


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
    if path == "-":
        data = sys.stdin.buffer.read()
    else:
        with open(path, "rb") as fh:
            data = fh.read()
    return data.decode("utf-8", errors="replace")


def _check(args):
    as_json = "--json" in args
    rest = [a for a in args if a != "--json"]
    if len(rest) != 1 or rest[0].startswith("--"):
        sys.stderr.write(USAGE)
        return 2
    try:
        text = _read(rest[0])
    except OSError as exc:
        sys.stderr.write("np_worker_report: cannot read %s: %s\n"
                         % (rest[0], exc.strerror or type(exc).__name__))
        return 2
    obj, errors = None, []
    try:
        obj = extract(text)
        errors = validate(obj)
    except ReportError as exc:
        errors = [str(exc)]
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


def run(argv):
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


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
