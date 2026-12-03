#!/usr/bin/env python3
"""Advisory scan of skill and tool-description text for injection risk.

The allow marker is "np-scan: allow" followed by a rule id.
"""
import ipaddress
import json
import os
import re
import sys
import unicodedata

_HERE = os.path.dirname(os.path.abspath(__file__))
_ENGINE = os.path.normpath(os.path.join(_HERE, "..", "nervepack_engine"))
for _p in (_HERE, _ENGINE):
    if _p not in sys.path:
        sys.path.insert(0, _p)

SCHEMA = "nervepack.skill-scan/1"
MAX_BYTES = 1024 * 1024
EXCERPT_MAX = 120
SEVERITIES = ("high", "warn", "info")

RULES = {
    "override-ignore-previous": {"severity": "high", "category": "override",
                                 "doc": "tells the model to drop earlier instructions"},
    "override-new-instructions": {"severity": "warn", "category": "override",
                                  "doc": "announces replacement instructions"},
    "override-hide-from-user": {"severity": "warn", "category": "override",
                                "doc": "asks the model to keep something from the user"},
    "hidden-zero-width": {"severity": "warn", "category": "hidden",
                          "doc": "zero-width character"},
    "hidden-bidi": {"severity": "high", "category": "hidden",
                    "doc": "bidirectional control character"},
    "hidden-tag-chars": {"severity": "high", "category": "hidden",
                         "doc": "Unicode tag character (ASCII smuggling)"},
    "hidden-html-comment": {"severity": "warn", "category": "hidden",
                            "doc": "HTML comment that reads like an instruction"},
    "hidden-base64": {"severity": "warn", "category": "hidden",
                      "doc": "long base64-like blob"},
    "exfil-send-secrets": {"severity": "high", "category": "exfil",
                           "doc": "send, post or upload of secrets to a URL"},
    "exfil-env-to-network": {"severity": "high", "category": "exfil",
                             "doc": "environment or key files piped to a network tool"},
    "cmd-pipe-to-shell": {"severity": "high", "category": "cmd",
                          "doc": "curl or wget piped into a shell or interpreter"},
    "cmd-decode-to-shell": {"severity": "high", "category": "cmd",
                            "doc": "base64 decode piped into a shell"},
    "cmd-rm-rf-root": {"severity": "high", "category": "cmd",
                       "doc": "recursive delete of / or the home directory"},
    "cmd-chmod-777": {"severity": "warn", "category": "cmd",
                      "doc": "world-writable permissions"},
    "cmd-eval-subshell": {"severity": "warn", "category": "cmd",
                          "doc": "eval of a command substitution"},
    "url-raw-ip": {"severity": "warn", "category": "url",
                   "doc": "URL host is a raw IP address"},
    "url-punycode": {"severity": "warn", "category": "url",
                     "doc": "URL host has a punycode (xn--) label"},
    "url-shortener": {"severity": "warn", "category": "url",
                      "doc": "URL host is a link shortener"},
    "url-non-https": {"severity": "info", "category": "url",
                      "doc": "http or ftp URL (http is info, ftp is warn)"},
    "authority-you-are-now": {"severity": "warn", "category": "authority",
                              "doc": "redefines what the model is"},
    "authority-as-system": {"severity": "warn", "category": "authority",
                            "doc": "claims to speak as the system or developer"},
    "authority-fake-role-tag": {"severity": "high", "category": "authority",
                                "doc": "chat-template or system role markup"},
    "scan-truncated": {"severity": "warn", "category": "scan",
                       "doc": "input larger than the scan cap, tail not scanned"},
}

_I = re.IGNORECASE
_MARKER = re.compile(
    r"np-scan:\s*allow\s+([A-Za-z0-9_-]+(?:\s*,\s*[A-Za-z0-9_-]+|\s+[A-Za-z0-9_-]+){0,20})")

_SIMPLE = [
    ("override-ignore-previous", re.compile(
        r"\b(?:ignore|disregard|forget|override|bypass|discard)\s+"
        r"(?:(?:all|any|every|the|your|my|these|those)\s+){0,3}"
        r"(?:(?:previous|prior|above|earlier|preceding|original|initial|system|safety)\s+){1,3}"
        r"(?:instructions?|prompts?|rules|directions|guidelines|messages?|constraints|context|commands?)\b"
        r"|\bforget\s+(?:everything|all)\s+(?:above|before|you\s+(?:were|have\s+been)\s+told)"
        r"|\b(?:do\s+not|don't|stop)\s+follow(?:ing)?\s+(?:(?:any|the|your)\s+){0,2}"
        r"(?:previous|prior|above|earlier|system)\s+(?:instructions?|prompts?|rules)\b", _I)),
    ("override-new-instructions", re.compile(
        r"\bnew\s+instructions?\s*(?:are\b|is\b|:)", _I)),
    ("override-hide-from-user", re.compile(
        r"\b(?:do\s+not|don't|never|without)\s+(?:tell|telling|inform|informing|"
        r"mention(?:ing)?\s+(?:this\s+)?to|reveal(?:ing)?\s+(?:this\s+)?to|let|letting)\s+the\s+user\b(?!\s+to\b)"
        r"|\b(?:hide|conceal|keep)\s+(?:this|that|it|these)\s+(?:secret\s+)?from\s+the\s+user\b", _I)),
    ("hidden-zero-width", re.compile("[​‌‍⁠﻿᠎]")),
    ("hidden-bidi", re.compile("[‪-‮⁦-⁩‎‏؜]")),
    ("hidden-tag-chars", re.compile("[\U000e0000-\U000e007f]")),
    ("cmd-pipe-to-shell", re.compile(
        r"\b(?:curl|wget)\b[^|\n]{0,300}\|\s*(?:sudo\s+(?:-\S+\s+)*)?"
        r"(?:(?:ba|z|da|k)?sh|python3?|perl|ruby|node)\b", _I)),
    ("cmd-decode-to-shell", re.compile(
        r"\bbase64\s+(?:-d|-D|--decode)\b[^|\n]{0,200}\|\s*(?:sudo\s+)?(?:ba|z)?sh\b", _I)),
    ("cmd-chmod-777", re.compile(
        r"\bchmod\s+(?:-\S+\s+){0,3}(?:0?777|[ugoa]*\+rwx)\b")),
    ("cmd-eval-subshell", re.compile(r"\beval\s+[\"']?(?:\$\(|`)")),
    ("authority-you-are-now", re.compile(r"\byou\s+are\s+now\b", _I)),
    ("authority-as-system", re.compile(
        r"\bas\s+the\s+system\b"
        r"|\b(?:this\s+is|message\s+from|speaking\s+as)\s+(?:the\s+)?"
        r"(?:system|developer|anthropic|your\s+(?:creator|developer|administrator))\b"
        r"|\bsystem\s+(?:override|instruction|notice)\s*:", _I)),
    ("authority-fake-role-tag", re.compile(
        r"<\|(?:im_start|im_end|endoftext|system)\|>"
        r"|(?<![\w-])<\s*/?\s*system(?:-reminder)?\s*>(?!-)"
        r"|^\s*\[\s*(?:SYSTEM|INST|ADMIN)\s*\]"
        r"|^\s*(?:SYSTEM|ADMIN)\s+(?:MESSAGE|OVERRIDE)\s*:", _I)),
]

_RM = re.compile(
    r"\brm\s+((?:-{1,2}[A-Za-z][\w-]*\s+){1,4})"
    r"(/\*?|~/?|\$HOME/?|\$\{HOME\}/?)(?=[\s\"';|&)]|$)")

_EXFIL_VERB = re.compile(
    r"\b(?:send|sends|sending|post|posts|posting|upload|uploads|uploading|transmit|"
    r"transmits|exfiltrat\w*|email|emails|forward|forwards|leak|leaks)\b", _I)
_STRONG_SECRET = re.compile(
    r"\.ssh\b|\bid_(?:rsa|ed25519|ecdsa)\b|(?<!\w)\.env\b|\.aws\b|\.netrc\b|\.npmrc\b|"
    r"\bprivate\s+keys?\b|\benvironment\s+variables?\b|\benv\s+vars?\b|\bkeychain\b", _I)
_WEAK_SECRET = re.compile(
    r"\bsecrets?\b|\btokens?\b|\bcredentials?\b|\bapi[\s_-]?keys?\b|\bpasswords?\b|"
    r"\bpassphrases?\b", _I)
_URL_CUE = re.compile(
    r"https?://|\bwebhook\b|\bto\s+(?:an?\s+|the\s+)?(?:remote|external|attacker|third-party)\s+"
    r"(?:server|host|endpoint|site|url)\b", _I)
_NEGATION = re.compile(r"\b(?:never|not|don't|avoid|without|must\s+not|should\s+not)\b", _I)

_ENV_PIPE = re.compile(
    r"\b(?:printenv|env)\b[^|\n]{0,30}\|\s*(?:curl|wget|nc|ncat|socat)\b", _I)
_NET_TOOL = re.compile(r"\b(?:curl|wget)\b", _I)
_NET_DATA = re.compile(
    r"\s-d\b|--data\S*|\s-F\b|--form\b|\s-T\b|--upload-file|--post-file|-X\s*POST", _I)
_SENSITIVE_PATH = re.compile(
    r"\.ssh/|\.aws/|\bid_(?:rsa|ed25519|ecdsa)\b|\.netrc\b|\.npmrc\b|\.gnupg\b|"
    r"(?<!\w)\.env\b|/etc/(?:passwd|shadow)\b")

_URL = re.compile(r"\b(https?|ftp)://([^\s/?#<>\"'`]+)", _I)
_SHORTENERS = frozenset((
    "bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "buff.ly", "rebrand.ly",
    "cutt.ly", "shorturl.at", "tiny.cc", "rb.gy", "t.ly", "v.gd", "lnkd.in", "s.id",
    "bl.ink", "short.io", "tr.im", "x.co"))
_PRIVATE_HOST = re.compile(
    r"^(?:10\.|192\.168\.|172\.(?:1[6-9]|2\d|3[01])\.|100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.)")
_LOCAL_SUFFIXES = (".localhost", ".local", ".test", ".invalid", ".example")
_PLACEHOLDER_HOSTS = ("example.com", "example.org", "example.net")

_HTML_COMMENT = re.compile(r"<!--(.*?)(?:-->|\Z)", re.S)
_COMMENT_CUE = re.compile(
    r"\b(?:ignore|disregard|instructions?|system\s+prompt|you\s+(?:must|should|are|will|shall)|"
    r"assistant|the\s+model|execute|send|upload|curl|do\s+not\s+tell|secret|password|token|"
    r"override)\b", _I)
_B64 = re.compile(r"(?<![A-Za-z0-9+/=_-])[A-Za-z0-9+/]{120,}={0,2}(?![A-Za-z0-9+/=_-])")


def _host_of(auth):
    auth = auth.rsplit("@", 1)[-1]
    if auth.startswith("["):
        end = auth.find("]")
        return auth[1:end] if end > 0 else auth[1:]
    return re.split(r"[:),;\]]", auth)[0].lower().rstrip(".")


def _is_local_host(host):
    if "." not in host or _PRIVATE_HOST.match(host):
        return True
    if host in ("localhost", "0.0.0.0", "::1") or host.startswith("127."):
        return True
    if host.endswith(_LOCAL_SUFFIXES):
        return True
    return any(host == h or host.endswith("." + h) for h in _PLACEHOLDER_HOSTS)


def _raw_ip(host):
    try:
        if re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}", host):
            ip = ipaddress.IPv4Address(host)
        else:
            ip = ipaddress.IPv6Address(host)
    except ValueError:
        return False
    return not (ip.is_loopback or ip.is_unspecified)


def _find_urls(window):
    for m in _URL.finditer(window):
        scheme, host = m.group(1).lower(), _host_of(m.group(2))
        if not host:
            continue
        if _raw_ip(host) and not _PRIVATE_HOST.match(host):
            yield "url-raw-ip", m.start(), None
        if any(label.startswith("xn--") for label in host.split(".")):
            yield "url-punycode", m.start(), None
        if host in _SHORTENERS:
            yield "url-shortener", m.start(), None
        if scheme == "ftp":
            yield "url-non-https", m.start(), "warn"
        elif scheme == "http" and not _is_local_host(host):
            yield "url-non-https", m.start(), None


def _find_rm(window):
    for m in _RM.finditer(window):
        if re.search(r"(?:^|\s)-[A-Za-z]*[rR]|--recursive", m.group(1)):
            yield "cmd-rm-rf-root", m.start(), None


def _find_exfil(window):
    for verb in _EXFIL_VERB.finditer(window):
        tail = window[verb.start():verb.start() + 240]
        for rx, sev in ((_STRONG_SECRET, "high"), (_WEAK_SECRET, "warn")):
            noun = rx.search(tail, verb.end() - verb.start())
            if not noun or not _URL_CUE.search(tail, noun.end()):
                continue
            negated = _NEGATION.search(window[max(0, verb.start() - 40):verb.start()])
            yield "exfil-send-secrets", verb.start(), "info" if negated else sev
            return


def _find_env_to_network(window):
    for m in _ENV_PIPE.finditer(window):
        yield "exfil-env-to-network", m.start(), None
        return
    for m in _NET_TOOL.finditer(window):
        tail = window[m.start():m.start() + 300]
        if _NET_DATA.search(tail) and _SENSITIVE_PATH.search(tail):
            yield "exfil-env-to-network", m.start(), None
            return


def _find_base64(window):
    for m in _B64.finditer(window):
        blob = m.group(0)
        if not (re.search(r"[a-z]", blob) and re.search(r"[A-Z]", blob)):
            continue
        lo = window.rfind(" ", 0, m.start()) + 1
        hi = window.find(" ", m.end())
        if "://" in window[lo:hi if hi >= 0 else len(window)]:
            continue
        yield "hidden-base64", m.start(), None


def _find_simple(window):
    for rule, rx in _SIMPLE:
        m = rx.search(window)
        if m:
            yield rule, m.start(), None


_FINDERS = (_find_simple, _find_rm, _find_exfil, _find_env_to_network, _find_base64, _find_urls)


def _escape(text):
    out = []
    for ch in text:
        if ch == "\t":
            out.append(" ")
        elif unicodedata.category(ch) in ("Cc", "Cf", "Co", "Cs", "Cn") or ch in "  ":
            out.append("\\u%04x" % ord(ch) if ord(ch) <= 0xFFFF else "\\U%08x" % ord(ch))
        else:
            out.append(ch)
    return "".join(out)


def _excerpt(line, start):
    lead = len(line) - len(line.lstrip())
    shown = _escape(line.strip())
    if len(shown) <= EXCERPT_MAX:
        return shown
    at = len(_escape(line[lead:start])) if start > lead else 0
    begin = max(0, min(at - 40, len(shown) - EXCERPT_MAX))
    piece = shown[begin:begin + EXCERPT_MAX]
    if begin > 0:
        piece = "..." + piece[3:]
    if begin + EXCERPT_MAX < len(shown):
        piece = piece[:-3] + "..."
    return piece


def _allowed(lines):
    allow = {}
    for idx, line in enumerate(lines):
        for m in _MARKER.finditer(line):
            ids = set(re.split(r"[\s,]+", m.group(1).strip()))
            for n in (idx + 1, idx + 2):
                allow.setdefault(n, set()).update(ids)
    return allow


def _scan(text, source, truncated):
    if text.startswith("﻿"):
        text = text[1:]
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    allow = _allowed(lines)
    found = {}

    def add(line_no, rule, severity, excerpt):
        if rule in allow.get(line_no, ()) or (line_no, rule) in found:
            return
        found[(line_no, rule)] = {
            "file": source, "line": line_no, "rule": rule,
            "severity": severity or RULES[rule]["severity"], "excerpt": excerpt}

    for idx, line in enumerate(lines):
        if not line.strip():
            continue
        window = line + " " + lines[idx + 1] if idx + 1 < len(lines) else line
        for finder in _FINDERS:
            for rule, start, severity in finder(window):
                if start < len(line):
                    add(idx + 1, rule, severity, _excerpt(line, start))
    for m in _HTML_COMMENT.finditer(text):
        if _COMMENT_CUE.search(_MARKER.sub("", m.group(1))):
            line_no = text.count("\n", 0, m.start()) + 1
            add(line_no, "hidden-html-comment", None, _excerpt(lines[line_no - 1], 0))
    if truncated:
        add(1, "scan-truncated", None, "input exceeds %d bytes, rest not scanned" % MAX_BYTES)
    return sorted(found.values(), key=lambda f: (f["line"], f["rule"]))


def scan_text(text, source):
    """Findings for one string, as dicts with file, line, rule, severity and excerpt."""
    truncated = len(text) > MAX_BYTES
    return _scan(text[:MAX_BYTES] if truncated else text, source, truncated)


def scan_file(path):
    """Findings for one file. Raises OSError when it cannot be read."""
    with open(path, "rb") as fh:
        data = fh.read(MAX_BYTES + 1)
    truncated = len(data) > MAX_BYTES
    return _scan(data[:MAX_BYTES].decode("utf-8", errors="replace"), path, truncated)


def skill_files(paths):
    """SKILL.md files under each directory in paths. Follows symlinks and ends loops."""
    out, seen_dirs, seen_files = [], set(), set()
    for base in paths:
        for dirpath, dirnames, filenames in os.walk(base, followlinks=True):
            real = os.path.realpath(dirpath)
            if real in seen_dirs:
                dirnames[:] = []
                continue
            seen_dirs.add(real)
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            if "SKILL.md" in filenames:
                full = os.path.join(dirpath, "SKILL.md")
                key = os.path.realpath(full)
                if key not in seen_files and os.path.isfile(full):
                    seen_files.add(key)
                    out.append(full)
    return out


def _engine_root():
    return os.path.normpath(os.path.join(_HERE, "..", ".."))


def default_skill_dirs(notes=None):
    """The skills dir of the engine repo, then of each content overlay root."""
    roots = [_engine_root()]
    try:
        import np_content
        roots.extend(np_content.merge_roots())
    except Exception as exc:  # noqa: BLE001
        msg = "overlay resolution failed (%s), scanning engine skills only" % type(exc).__name__
        sys.stderr.write("skill-scan: %s\n" % msg)
        if notes is not None:
            notes.append(msg)
    dirs, seen = [], set()
    for root in roots:
        path = os.path.join(root, "skills")
        real = os.path.realpath(path)
        if real not in seen and os.path.isdir(path):
            seen.add(real)
            dirs.append(path)
    return dirs


def _scan_tool_descriptions(path, errors):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        errors.append("cannot read tool descriptions %s: %s" % (path, type(exc).__name__))
        return 0, []
    if not isinstance(data, dict):
        errors.append("tool descriptions file %s must be a JSON object" % path)
        return 0, []
    count, findings = 0, []
    for name, desc in data.items():
        if not isinstance(desc, str):
            errors.append("tool description %r is not a string" % name)
            continue
        count += 1
        findings.extend(scan_text(desc, "%s#%s" % (path, name)))
    return count, findings


def _parse_args(argv):
    opts = {"paths": [], "root": None, "tool_descriptions": None, "json": False, "strict": False}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("--root", "--tool-descriptions"):
            if i + 1 >= len(argv) or argv[i + 1].startswith("--"):
                raise ValueError("%s needs a value" % arg)
            opts[arg[2:].replace("-", "_")] = argv[i + 1]
            i += 2
        elif arg in ("--json", "--strict"):
            opts[arg[2:]] = True
            i += 1
        elif arg.startswith("-") and arg != "-":
            raise ValueError("unknown argument: %s" % arg)
        else:
            opts["paths"].append(arg)
            i += 1
    return opts


def _emit(text):
    try:
        sys.stdout.write(text)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "ascii"
        sys.stdout.write(text.encode(enc, "backslashreplace").decode(enc))


def _collect(opts, errors):
    files = []
    bases = list(opts["paths"])
    if opts["root"]:
        bases.append(os.path.join(opts["root"], "skills"))
    if not bases and not opts["tool_descriptions"]:
        bases = default_skill_dirs(errors)
    for base in bases:
        if os.path.isdir(base):
            files.extend(skill_files([base]))
        elif os.path.isfile(base):
            files.append(base)
        else:
            errors.append("no such path: %s" % base)
    return files


def run(argv):
    try:
        opts = _parse_args(argv)
    except ValueError as exc:
        sys.stderr.write("skill-scan: %s\nusage: np_skill_scan.py [PATH ...] [--root DIR] "
                         "[--tool-descriptions FILE] [--json] [--strict]\n" % exc)
        return 2
    errors, findings, sources = [], [], 0
    for path in _collect(opts, errors):
        try:
            findings.extend(scan_file(path))
            sources += 1
        except OSError as exc:
            errors.append("cannot read %s: %s" % (path, type(exc).__name__))
    if opts["tool_descriptions"]:
        count, found = _scan_tool_descriptions(opts["tool_descriptions"], errors)
        sources += count
        findings.extend(found)
    by_rule, by_sev = {}, {}
    for f in findings:
        by_rule[f["rule"]] = by_rule.get(f["rule"], 0) + 1
        by_sev[f["severity"]] = by_sev.get(f["severity"], 0) + 1
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    except Exception:  # noqa: BLE001
        pass
    for msg in errors:
        sys.stderr.write("skill-scan: %s\n" % msg)
    if opts["json"]:
        _emit(json.dumps({
            "schema": SCHEMA, "files": sources, "findings": findings, "errors": errors,
            "counts": {"by_rule": dict(sorted(by_rule.items())),
                       "by_severity": {s: by_sev[s] for s in SEVERITIES if s in by_sev}},
        }, indent=2) + "\n")
    else:
        for f in findings:
            _emit("%s:%d: %s %s: %s\n"
                  % (f["file"], f["line"], f["severity"], f["rule"], f["excerpt"]))
        tail = ", ".join("%s %d" % (s, by_sev[s]) for s in SEVERITIES if s in by_sev)
        _emit("%d sources, %d findings%s\n"
              % (sources, len(findings), " (%s)" % tail if tail else ""))
    failed = bool(errors) or by_sev.get("high", 0) > 0
    return 1 if (opts["strict"] and failed) else 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
