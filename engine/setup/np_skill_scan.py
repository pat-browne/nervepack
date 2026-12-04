#!/usr/bin/env python3
"""Advisory scan of skill and tool-description text for injection risk.

Exit is 0 unless --strict, which exits 1 on a high finding or a read error.
Markers read "np-scan: allow RULE-ID" and count only with --trust-markers.
"""
import bisect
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
MAX_BYTES = 16 * 1024 * 1024
MAX_PER_RULE = 200
TOOL_DESC_MAX = 8 * 1024 * 1024
WINDOW_LINES = 5
WINDOW_SPAN = 25
EXCERPT_MAX = 120
B64_SPAN = 256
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
    "hidden-homoglyph": {"severity": "warn", "category": "hidden",
                         "doc": "word mixes Latin with Cyrillic or Greek letters"},
    "scan-truncated": {"severity": "high", "category": "scan",
                       "doc": "input larger than the scan cap, tail not scanned"},
    "scan-suppressed": {"severity": "info", "category": "scan",
                        "doc": "a trusted allow marker suppressed a finding"},
    "scan-capped": {"severity": "info", "category": "scan",
                    "doc": "a rule hit its per-file finding cap, later hits not listed"},
}

_NEVER_SUPPRESS = frozenset((
    "hidden-html-comment", "scan-truncated", "scan-suppressed", "scan-capped"))

_I = re.IGNORECASE
_MARKER = re.compile(r"np-scan:\s*allow\s+([a-z0-9-]+(?:\s*,\s*[a-z0-9-]+){0,20})")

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


def _find_urls(window, skip=()):
    for m in _URL.finditer(window):
        scheme, host = m.group(1).lower(), _host_of(m.group(2))
        if not host:
            continue
        if "url-raw-ip" not in skip and _raw_ip(host) and not _PRIVATE_HOST.match(host):
            yield "url-raw-ip", m.start(), None
        if "xn--" in host and any(label.startswith("xn--") for label in host.split(".")):
            yield "url-punycode", m.start(), None
        if host in _SHORTENERS:
            yield "url-shortener", m.start(), None
        if scheme == "ftp":
            yield "url-non-https", m.start(), "warn"
        elif scheme == "http" and "url-non-https" not in skip and not _is_local_host(host):
            yield "url-non-https", m.start(), None


def _find_rm(window):
    if "rm" not in window:
        return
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
            # One finding per line flags it, and returning bounds work on hostile input.
            return


def _find_env_to_network(window):
    for m in _ENV_PIPE.finditer(window):
        yield "exfil-env-to-network", m.start(), None
        # One finding per line flags it, and returning bounds work on hostile input.
        return
    if not _NET_DATA.search(window):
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
        base = max(0, m.start() - B64_SPAN)
        seg = window[base:m.end() + B64_SPAN]
        lo = seg.rfind(" ", 0, m.start() - base) + 1
        hi = seg.find(" ", m.end() - base)
        if "://" in seg[lo:hi if hi >= 0 else len(seg)]:
            continue
        yield "hidden-base64", m.start(), None


_PHRASE = [(r, rx) for r, rx in _SIMPLE if r.startswith(("override-", "authority-"))]
_ENTITY = re.compile(r"&#(?:[xX]([0-9a-fA-F]{1,6})|([0-9]{1,7}));")
_INVISIBLE = re.compile(
    "[\u00ad\u200b-\u200f\u2060\ufeff\u180e\u202a-\u202e\u2066-\u2069\U000e0000-\U000e007f]")
_EMPHASIS = re.compile(r"[*_`]")
_CONFUSABLE = str.maketrans(dict(zip(
    "\u0430\u0432\u0435\u043a\u043c\u043d\u043e\u0440\u0441\u0442\u0443\u0445\u0456\u0458\u0455\u0501\u051b\u051d\u04bb\u04cf"
    "\u0410\u0412\u0415\u041a\u041c\u041d\u041e\u0420\u0421\u0422\u0425\u0406\u0408\u0405"
    "\u03b1\u03bf\u03bd\u03c1\u03c4\u03c5\u03b9\u03ba"
    "\u0391\u0392\u0395\u0396\u0397\u0399\u039a\u039c\u039d\u039f\u03a1\u03a4\u03a5\u03a7",
    "abekmhopctyxijsdqwhl" "ABEKMHOPCTXIJS" "aovprtuik" "ABEZHIKMNOPTYX")))
_NONLATIN = re.compile("[\u0370-\u03ff\u0400-\u052f\u1f00-\u1fff]")
_WORD = re.compile(r"[^\W\d_]+")


def _entity(m):
    try:
        return chr(int(m.group(1), 16) if m.group(1) else int(m.group(2)))
    except (ValueError, OverflowError):
        return m.group(0)


def _normalise(line):
    line = _ENTITY.sub(_entity, line)
    line = unicodedata.normalize("NFKC", line)
    line = _EMPHASIS.sub("", _INVISIBLE.sub("", line))
    return " ".join(line.translate(_CONFUSABLE).split())


def _find_homoglyph(window):
    if not _NONLATIN.search(window):
        return
    for m in _WORD.finditer(window):
        word = m.group(0)
        mixed = any(_NONLATIN.match(c) for c in word)
        if mixed and any(ord(c) < 0x250 for c in word):
            yield "hidden-homoglyph", m.start(), None
            return


def _simple(prefix):
    rules = [(r, rx) for r, rx in _SIMPLE if r.startswith(prefix)]

    def find(window, skip):
        for rule, rx in rules:
            m = None if rule in skip else rx.search(window)
            if m:
                yield rule, m.start(), None
    return find, tuple(r for r, _ in rules)


def _plain(fn):
    return lambda window, skip: fn(window)


_OV, _OV_RULES = _simple("override-")
_AU, _AU_RULES = _simple("authority-")
_CM, _CM_RULES = _simple("cmd-")
_HI, _HI_RULES = _simple("hidden-")
_URL_RULES = ("url-raw-ip", "url-punycode", "url-shortener", "url-non-https")


def _hidden(window, skip):
    yield from _HI(window, skip)
    yield from _find_homoglyph(window)


def _cmd(window, skip):
    yield from _CM(window, skip)
    yield from _find_rm(window)
    yield from _find_env_to_network(window)


_PASSES = (
    ("ov", _OV, _OV_RULES),
    ("au", _AU, _AU_RULES),
    ("cm", _cmd, _CM_RULES + ("cmd-rm-rf-root", "exfil-env-to-network")),
    ("uni", _hidden, _HI_RULES + ("hidden-homoglyph",)),
    ("ex", _plain(_find_exfil), ()),
    ("ur", _find_urls, _URL_RULES),
    ("b6", _plain(_find_base64), ("hidden-base64",)),
)
_GATE_SRC = (
    r"(?P<ov>\b(?:ignore|disregard|forget|override|bypass|discard|do\s+not|don't|stop|new|"
    r"never|without|hide|conceal|keep)\b)"
    r"|(?P<au>\b(?:you|as|this|message|speaking|system|admin)\b|\[|<\|)"
    r"|(?P<cm>\b(?:curl|wget|base64|chmod|eval|rm|printenv|env)\b)"
    r"|(?P<ex>\b(?:send|sends|sending|post|posts|posting|upload|uploads|uploading|transmit|"
    r"transmits|exfiltrat\w*|email|emails|forward|forwards|leak|leaks)\b)"
    r"|(?P<ur>://)"
    r"|(?P<uni>[^\x00-\x7f]+|&#)"
    r"|(?P<em>[*_`]+)")
_GATE = re.compile(r"(?=[A-Za-z<\[:*_`&\x80-\U0010ffff])(?:" + _GATE_SRC + ")", _I)
_GATE_B64 = re.compile(r"(?P<b6>(?<![A-Za-z0-9+/=_-])[A-Za-z0-9+/]{120})")
_PHRASE_FAMILIES = frozenset(("ov", "au", "uni", "em"))
_NO_SKIP = frozenset(("exfil-send-secrets",))


def _escape(text):
    out = []
    for ch in text:
        if ch == "\t":
            out.append(" ")
        elif unicodedata.category(ch) in ("Cc", "Cf", "Co", "Cs", "Cn") or ch in "\u2028\u2029":
            out.append("\\u%04x" % ord(ch) if ord(ch) <= 0xFFFF else "\\U%08x" % ord(ch))
        else:
            out.append(ch)
    return "".join(out)


def _excerpt(line, start):
    """At most EXCERPT_MAX chars around the match, built from a window of the line."""
    lead = len(line) - len(line.lstrip())
    shown = line.strip()
    at = max(0, start - lead)
    begin = max(0, min(at - 40, len(shown) - EXCERPT_MAX))
    piece = _escape(shown[begin:begin + EXCERPT_MAX])
    more = begin + EXCERPT_MAX < len(shown)
    if len(piece) > EXCERPT_MAX:
        piece, more = piece[:EXCERPT_MAX], True
    if begin > 0:
        piece = "..." + piece[3:]
    if more:
        piece = piece[:EXCERPT_MAX - 3] + "..."
    return piece


def _allowed(lines):
    allow = {}
    for idx, line in enumerate(lines):
        for m in _MARKER.finditer(line):
            ids = set(re.split(r"[\s,]+", m.group(1).strip()))
            for n in (idx + 1, idx + 2):
                allow.setdefault(n, set()).update(ids)
    return allow


def _suppressible(rule, severity):
    return (rule not in _NEVER_SUPPRESS and severity != "high"
            and RULES[rule]["severity"] != "high")


def _candidates(text, lines):
    """Map line index to the cue families found on that line, one regex per scan."""
    starts, pos = [], 0
    for ln in lines:
        starts.append(pos)
        pos += len(ln) + 1
    out = {}
    for rx in (_GATE, _GATE_B64):
        cur, nxt = set(), 0
        for m in rx.finditer(text):
            at = m.start()
            if at >= nxt:
                idx = bisect.bisect_right(starts, at) - 1
                nxt = starts[idx + 1] if idx + 1 < len(starts) else len(text) + 1
                cur = out.setdefault(idx, set())
            cur.add(m.lastgroup)
    return out, starts


def _scan(text, source, truncated, trust):
    if text.startswith("\ufeff"):
        text = text[1:]
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    allow = _allowed(lines) if trust else {}
    found, seen, normed = {}, set(), {}
    counts, reached, skip = {}, {}, set()

    def finding(line_no, rule, severity, excerpt):
        return {"file": source, "line": line_no, "rule": rule, "severity": severity,
                "excerpt": excerpt}

    def add(line_no, rule, severity, line, start):
        """Record one finding, updating found, seen, counts, reached and skip."""
        if (line_no, rule) in seen:
            return
        sev = severity or RULES[rule]["severity"]
        quiet = rule in allow.get(line_no, ()) and _suppressible(rule, sev)
        out_rule, out_sev = ("scan-suppressed", "info") if quiet else (rule, sev)
        n = counts.get((out_rule, out_sev), 0)
        if n >= MAX_PER_RULE:
            return
        counts[(out_rule, out_sev)] = n + 1
        seen.add((line_no, rule))
        if n + 1 == MAX_PER_RULE:
            reached[out_rule] = min(line_no, reached.get(out_rule, line_no))
            if out_sev == RULES[out_rule]["severity"] and out_rule not in _NO_SKIP:
                skip.add(out_rule)
        if quiet:
            found[(line_no, "scan-suppressed", rule)] = finding(
                line_no, "scan-suppressed", "info", "np-scan marker suppressed " + rule)
        else:
            found[(line_no, rule)] = finding(line_no, rule, sev, _excerpt(line, start))

    def norm(j):
        if j not in normed:
            normed[j] = _normalise(lines[j]) if lines[j].strip() else ""
        return normed[j]

    def phrase_window(idx):
        parts, last = [norm(idx)], min(len(lines), idx + WINDOW_SPAN + 1)
        for j in range(idx + 1, last):
            if len(parts) > WINDOW_LINES:
                break
            if norm(j):
                parts.append(norm(j))
        return " ".join(parts)

    cands, starts = _candidates(text, lines)
    for idx in sorted(cands):
        line, fams = lines[idx], cands[idx]
        if not line.strip():
            continue
        window = line + " " + lines[idx + 1] if idx + 1 < len(lines) else line
        for fam, fn, rules in _PASSES:
            if fam not in fams or (rules and skip.issuperset(rules)):
                continue
            text_in = line if fam in ("ur", "b6") else window
            for rule, start, severity in fn(text_in, skip):
                if start < len(line) and (idx + 1, rule) not in seen:
                    add(idx + 1, rule, severity, line, start)
        first = norm(idx) if fams & _PHRASE_FAMILIES else ""
        if first:
            pwin = phrase_window(idx)
            for rule, rx in _PHRASE:
                m = rx.search(pwin) if rule not in skip and (idx + 1, rule) not in seen else None
                if m and m.start() < len(first):
                    add(idx + 1, rule, None, line, 0)
    for m in _HTML_COMMENT.finditer(text):
        body = _MARKER.sub("", m.group(1)) if trust else m.group(1)
        if _COMMENT_CUE.search(body):
            idx = bisect.bisect_right(starts, m.start()) - 1
            add(idx + 1, "hidden-html-comment", None, lines[idx], 0)
    if reached:
        found[(min(reached.values()), "scan-capped")] = finding(
            min(reached.values()), "scan-capped", "info",
            "capped at %d findings, later hits not listed: %s" % (
                MAX_PER_RULE, ", ".join(sorted(reached))))
    if truncated:
        found[(1, "scan-truncated")] = finding(
            1, "scan-truncated", "high", "input exceeds %d bytes, rest not scanned" % MAX_BYTES)
    return sorted(found.values(), key=lambda f: (f["line"], f["rule"], f["excerpt"]))


def scan_text(text, source, trust_markers=False):
    """Findings for one string, as dicts with file, line, rule, severity and excerpt."""
    truncated = len(text) > MAX_BYTES
    return _scan(text[:MAX_BYTES] if truncated else text, source, truncated, trust_markers)


def scan_file(path, trust_markers=False):
    """Findings for one file. Raises OSError when it cannot be read."""
    with open(path, "rb") as fh:
        data = fh.read(MAX_BYTES + 1)
    truncated = len(data) > MAX_BYTES
    text = data[:MAX_BYTES].decode("utf-8", errors="replace")
    return _scan(text, path, truncated, trust_markers)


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


def _scan_tool_descriptions(path, errors, trust=False):
    try:
        if os.path.getsize(path) > TOOL_DESC_MAX:
            errors.append("tool descriptions file %s exceeds %d bytes" % (path, TOOL_DESC_MAX))
            return 0, []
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
        findings.extend(scan_text(desc, "%s#%s" % (path, name), trust))
    return count, findings


def _parse_args(argv):
    opts = {"paths": [], "root": None, "tool_descriptions": None, "json": False, "strict": False,
            "trust_markers": False}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("--root", "--tool-descriptions"):
            if i + 1 >= len(argv) or argv[i + 1].startswith("--"):
                raise ValueError("%s needs a value" % arg)
            opts[arg[2:].replace("-", "_")] = argv[i + 1]
            i += 2
        elif arg in ("--json", "--strict", "--trust-markers"):
            opts[arg[2:].replace("-", "_")] = True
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
                         "[--tool-descriptions FILE] [--json] [--strict] [--trust-markers]\n" % _escape(str(exc)))
        return 2
    errors, findings, sources = [], [], 0
    for path in _collect(opts, errors):
        try:
            findings.extend(scan_file(path, opts["trust_markers"]))
            sources += 1
        except OSError as exc:
            errors.append("cannot read %s: %s" % (path, type(exc).__name__))
    if opts["tool_descriptions"]:
        count, found = _scan_tool_descriptions(opts["tool_descriptions"], errors, opts["trust_markers"])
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
        sys.stderr.write("skill-scan: %s\n" % _escape(msg))
    if opts["json"]:
        _emit(json.dumps({
            "schema": SCHEMA, "files": sources, "findings": findings, "errors": errors,
            "counts": {"by_rule": dict(sorted(by_rule.items())),
                       "by_severity": {s: by_sev[s] for s in SEVERITIES if s in by_sev}},
        }, indent=2) + "\n")
    else:
        for f in findings:
            _emit("%s:%d: %s %s: %s\n"
                  % (_escape(f["file"]), f["line"], f["severity"], f["rule"], f["excerpt"]))
        tail = ", ".join("%s %d" % (s, by_sev[s]) for s in SEVERITIES if s in by_sev)
        _emit("%d sources, %d findings%s\n"
              % (sources, len(findings), " (%s)" % tail if tail else ""))
    failed = bool(errors) or by_sev.get("high", 0) > 0
    return 1 if (opts["strict"] and failed) else 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
