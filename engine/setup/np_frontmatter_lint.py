#!/usr/bin/env python3
"""Advisory frontmatter lint for wiki pages: `cli.py lint frontmatter`.

Checks pages under the layer's wiki routes against frontmatter-keys.json.
Exits 0 whatever it finds, and 1 only with --strict. stdlib only.
"""
import datetime
import json
import os
import re
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ENGINE = os.path.normpath(os.path.join(_HERE, "..", "nervepack_engine"))
for _p in (_HERE, _ENGINE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import np_frontmatter  # noqa: E402

DEFAULT_REGISTRY = os.path.join(_HERE, "frontmatter-keys.json")
TYPES = ("string", "date", "list")
_KEY = re.compile(r"^([A-Za-z_][\w-]*):[ \t]*(.*)$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# Other route kinds (skill, prompt, roadmap) have their own validators.
_WIKI_KINDS = ("knowledge", "reference")
HEAD_BYTES = 64 * 1024
# Findings carry key names and fixed strings only, never frontmatter values or paths.
KIND_DETAIL = "kind missing or not in registry"
UNREADABLE_DETAIL = "cannot read file"


def load_registry(path):
    """The registry dict. Raises ValueError when unreadable or malformed."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            reg = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ValueError("cannot read registry %s: %s" % (path, exc))
    if not isinstance(reg, dict):
        raise ValueError("registry %s must be a JSON object" % path)
    types, kinds = reg.get("types"), reg.get("kinds")
    if not isinstance(types, dict) or not isinstance(kinds, dict) or not kinds:
        raise ValueError("registry %s needs 'types' and 'kinds' objects" % path)
    for key, typ in types.items():
        if typ not in TYPES:
            raise ValueError("registry type for %r is %r, want one of %s" % (key, typ, TYPES))
    for kind, spec in kinds.items():
        if not isinstance(spec, dict):
            raise ValueError("registry kind %r must be an object" % kind)
        for field in ("required", "optional"):
            keys = spec.get(field)
            if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys):
                raise ValueError("registry kind %r needs a %r list of strings" % (kind, field))
        for key in spec["required"] + spec["optional"]:
            if key not in types:
                raise ValueError("registry kind %r lists %r, which has no type" % (kind, key))
    return reg


def _read_text(path):
    """The first HEAD_BYTES of the file, decoded. Frontmatter lives in the head."""
    with open(path, "rb") as fh:
        return fh.read(HEAD_BYTES).decode("utf-8", errors="replace")


def parse(text):
    """{key: str | list} from the leading frontmatter block, or None if absent.

    Reads flat `key: value`, inline `[a, b]`, and `- item` block lists.
    Continuation lines of folded scalars are skipped.
    """
    lines = text.lstrip("\ufeff").splitlines()
    if not lines or lines[0].rstrip() != "---":
        return None
    end = next((i for i, ln in enumerate(lines[1:], 1) if ln.rstrip() == "---"), None)
    if end is None:
        return None
    out, current = {}, None
    for line in lines[1:end]:
        match = _KEY.match(line)
        if match:
            current = match.group(1)
            raw = match.group(2).strip()
            if raw.startswith("[") and raw.endswith("]"):
                out[current] = [x.strip() for x in raw[1:-1].split(",") if x.strip()]
            else:
                out[current] = np_frontmatter.unquote(raw)
        elif current and line.strip().startswith("- "):
            if out[current] == "":
                out[current] = []
            if isinstance(out[current], list):
                out[current].append(line.strip()[2:].strip())
    return out


def _f(path, code, detail):
    return {"path": path, "code": code, "detail": detail}


def _valid_date(value):
    if not isinstance(value, str) or not _DATE.match(value):
        return False
    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _check_page(rel, text, registry):
    fm = parse(text)
    if fm is None:
        return [_f(rel, "no-frontmatter", "")]
    kind = fm.get("kind")
    spec = registry["kinds"].get(kind) if isinstance(kind, str) else None
    if spec is None:
        return [_f(rel, "unknown-kind", KIND_DETAIL)]
    out = [_f(rel, "missing-required", key) for key in spec["required"] if key not in fm]
    known = set(spec["required"]) | set(spec["optional"])
    for key, value in fm.items():
        if key not in known:
            out.append(_f(rel, "unknown-key", key))
            continue
        typ = registry["types"][key]
        if typ == "date" and not _valid_date(value):
            out.append(_f(rel, "bad-date", key))
        elif typ == "list" and not isinstance(value, list):
            out.append(_f(rel, "bad-list", key))
    return out


def wiki_dirs(root):
    """Directories under `root` that the layer's layout routes wiki pages into."""
    import np_layout
    layout, _source = np_layout.resolve(root)
    routes = layout.get("routes") or {}
    dirs = []
    for kind in _WIKI_KINDS:
        spec = routes.get(kind)
        if not isinstance(spec, dict):
            continue
        for entry in np_layout.variants(layout, kind) or [spec]:
            template = (entry or {}).get("path") or ""
            prefix = template.split("{", 1)[0].rstrip("/")
            if "/" in prefix and not prefix.endswith(".md") and prefix not in dirs:
                dirs.append(prefix)
    return dirs


def _inside(path, real_root):
    """True when path stays under real_root once symlinks resolve."""
    return os.path.realpath(path).startswith(real_root.rstrip(os.sep) + os.sep)


def scan(root, registry):
    """(files_scanned, findings) for one layer root."""
    files, findings = 0, []
    real_root = os.path.realpath(root)
    try:
        dirs = wiki_dirs(root)
    except Exception as exc:  # noqa: BLE001 - a bad manifest must not crash an advisory lint
        sys.stderr.write("lint frontmatter: layout resolution failed (%s)\n" % type(exc).__name__)
        dirs = None
    if dirs is not None and not dirs:
        sys.stderr.write("lint frontmatter: no wiki routes resolved under %s\n" % root)
    dirs = dirs or []
    for rel_dir in dirs:
        base = os.path.join(root, *rel_dir.split("/"))
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            for name in sorted(filenames):
                if not name.endswith(".md"):
                    continue
                full = os.path.join(dirpath, name)
                rel = os.path.relpath(full, root).replace(os.sep, "/")
                if not _inside(full, real_root) or not os.path.isfile(full):
                    continue
                files += 1
                try:
                    text = _read_text(full)
                except (OSError, UnicodeError):
                    findings.append(_f(rel, "unreadable", UNREADABLE_DETAIL))
                    continue
                findings.extend(_check_page(rel, text, registry))
    return files, findings


def _roots(explicit):
    if explicit:
        return [explicit]
    import np_content
    return list(np_content.merge_roots())


def _parse_args(argv):
    opts = {"root": None, "registry": DEFAULT_REGISTRY, "json": False, "strict": False}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("--root", "--registry"):
            if i + 1 >= len(argv) or argv[i + 1].startswith("--"):
                raise ValueError("%s needs a value" % arg)
            opts[arg[2:]] = argv[i + 1]
            i += 2
        elif arg in ("--json", "--strict"):
            opts[arg[2:]] = True
            i += 1
        else:
            raise ValueError("unknown argument: %s" % arg)
    return opts


def _emit(text):
    """Write to stdout; a non-UTF-8 stream gets backslash escapes, not a crash."""
    try:
        sys.stdout.write(text)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "ascii"
        sys.stdout.write(text.encode(enc, "backslashreplace").decode(enc))


def run(argv):
    try:
        opts = _parse_args(argv)
    except ValueError as exc:
        sys.stderr.write("lint frontmatter: %s\nusage: cli.py lint frontmatter "
                         "[--root DIR] [--registry FILE] [--json] [--strict]\n" % exc)
        return 2
    try:
        registry = load_registry(opts["registry"])
    except ValueError as exc:
        msg = str(exc)
        if not msg.startswith("cannot read registry"):
            msg = "cannot read registry: " + msg
        sys.stderr.write("lint frontmatter: %s\n" % msg)
        return 1 if opts["strict"] else 0
    total, findings, roots_failed = 0, [], False
    try:
        roots = _roots(opts["root"])
    except Exception as exc:  # noqa: BLE001 - an unresolved root must not crash an advisory lint
        sys.stderr.write("lint frontmatter: could not resolve content roots (%s)\n"
                         % type(exc).__name__)
        roots, roots_failed = [], True
    for root in roots:
        n, found = scan(root, registry)
        total += n
        findings.extend(found)
    counts = {}
    for f in findings:
        counts[f["code"]] = counts.get(f["code"], 0) + 1
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    except Exception:  # noqa: BLE001 - reconfigure is best-effort; the report must still print
        pass
    if opts["json"]:
        _emit(json.dumps({"schema": 1, "files": total, "findings": findings,
                                     "counts": dict(sorted(counts.items()))}, indent=2) + "\n")
    else:
        for f in findings:
            tail = (": " + f["detail"]) if f["detail"] else ""
            _emit("%s: %s%s\n" % (f["path"], f["code"], tail))
        summary = ", ".join("%s %d" % kv for kv in sorted(counts.items()))
        _emit("%d files, %d findings%s\n"
                         % (total, len(findings), (" (" + summary + ")") if summary else ""))
    return 1 if ((findings or roots_failed) and opts["strict"]) else 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
