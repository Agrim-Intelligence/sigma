"""Secret-shaped redaction shared by the scripts/ backlog collectors (mirror + cross-check).

Location-only capture rule: never emit a matched secret VALUE — each match becomes a typed
placeholder, not the value. THIS file is the one pattern set: `hooks/research_capture.py` loads it by
path for web-research excerpts (the same way `hooks/time_track.py` loads its sibling scripts), and
the publish leak gate `tools/leak_scan.py` imports `SHAPE_RULES` below as its own secret rules — so
there is no second copy to keep in sync. Best-effort (pattern-based, not a guarantee) — which is why
anything this feeds (the board mirror, `.sdlc/knowledge/`) is ALSO gitignored (defense in depth)."""
import re
import string

#: `SHAPE_RULES` — every single-regex secret shape the publish leak gate detects, `(name, rx)`, with
#: the gate's contract: the secret VALUE is group 1 when the rx has a group, else the whole match.
#: `tools/leak_scan.py::_scrub_rules` IMPORTS this tuple (and Refuses when it is absent); it is never
#: copied there, and `scrub()` applies it via `_SECRET_PATTERNS` below. The gate keeps its own
#: post-filters (`looks_real` below: a digit and a letter, not an identifier, not a placeholder) — a
#: gate's false-positive budget differs from a redactor's.
#:
#: Two edits vs. the gate's original text (#2718 D2): `url-password`'s scheme is bounded
#: `[a-z][a-z0-9+.-]{0,31}://` — unbounded it rescanned the hyphen run from every word boundary
#: (measured: 6,802 ms on a 100 KB `the-quick-brown-fox-` slug, 17,306 ms on `a-` x 50,000; bounded,
#: the whole scrub() on the same inputs ~36-45 ms) and the research hook scrubs WHOLE web bodies; and
#: `gitlab-token` is `{20,}` not `{20}`, so a longer token's tail no longer survives a redaction.
#: Exact-length rules (`npm-token` `{36}`, `google-key` `{35}`) redact only the first n characters
#: of a longer run and leave its tail — the same behaviour as the gate, which matches this regex.
#: Order: the specific `sk-` prefixes (anthropic, openai) before the generic `sk-key` so the label
#: names the provider (they cannot overlap: `sk-[A-Za-z0-9]{20,}` stops at the hyphen).
#:
#: GATE-ONLY, deliberately not here -- each is a rule `tools/leak_scan.py` implements and tests:
#: `key-body` (a private key body missing its header or END: line counts, a PRIVATE-header anchor
#: or a DER first line; a redactor would eat legitimate base64 in transcripts); `secret-file`
#: (`_SECRET_FILE`, a path rule, meaningless on text); `opaque-binary` / `oversize` / `unreadable`
#: (a whole-file verdict: the gate names the file and fails); and
#: `config-credential` (`_CONFIG_CRED`, keyed on the file's suffix, which runtime text has no notion
#: of). Concatenated or split token spellings are covered by NEITHER file (out of scope, stated in
#: the gate's docstring).
#: DEFERRED (follow-up issue, filed at #2718's retro): SSH2 `---- BEGIN SSH2 ENCRYPTED PRIVATE KEY
#: ----` (its unterminated form needs its own body walk — SSH2 bodies carry `Comment:` headers the
#: closed header list halts on; half of it would be a silent half-guarantee), PuTTY
#: `PuTTY-User-Key-File-N:` (no END marker; a plain regex would eat prose up to a later
#: `Private-MAC:`), base64-wrapped PEM (`LS0tLS1CRUdJTi...` needs the gate's decode check to tell a
#: wrapped private key from a wrapped public certificate). #2722 residuals: URL passwords are IN
#: (`url-password`); re-encoded secrets and entropy detection are OUT — the gate has no rule for
#: them, so there is nothing to share.
SHAPE_RULES = (
    ("slack-token", re.compile(r"xox[abposr]-[A-Za-z0-9-]{10,}")),
    ("github-pat", re.compile(r"github_pat_[A-Za-z0-9_]{20,}")),
    ("anthropic-key", re.compile(r"sk-ant-[A-Za-z0-9_-]{16,}")),
    ("openai-key", re.compile(r"(?<![\w-])sk-(?:proj|svcacct|admin)-[A-Za-z0-9_-]{20,}")),
    ("sk-key", re.compile(r"(?<![\w-])sk-[A-Za-z0-9]{20,}")),
    ("google-key", re.compile(r"AIza[0-9A-Za-z_-]{35}")),
    ("stripe-key", re.compile(r"(?<![\w-])[sr]k_live_[0-9a-zA-Z]{16,}")),
    ("npm-token", re.compile(r"(?<![\w-])npm_[A-Za-z0-9]{36}")),
    ("pypi-token", re.compile(r"(?<![\w-])pypi-AgE[A-Za-z0-9_-]{40,}")),
    ("gitlab-token", re.compile(r"(?<![\w-])glpat-[A-Za-z0-9_-]{20,}")),
    ("huggingface-token", re.compile(r"(?<![\w-])hf_[A-Za-z0-9]{20,}")),
    ("slack-webhook", re.compile(r"hooks\.slack\.com/[s]ervices/(T[A-Z0-9]{6,}/B[A-Z0-9]{6,}/[A-Za-z0-9]{16,})")),
    ("url-password", re.compile(r"(?i)\b[a-z][a-z0-9+.-]{0,31}://[^\s/:@'\"]*:([^\s/'\"]{6,})@"
                                 r"(?:[a-z0-9_.-]+\.[a-z]{2,}|\d{1,3}(?:\.\d{1,3}){3}|[a-z0-9_-]+)(?![\w.-])")),
    ("credential-assignment", re.compile(
        r"(?i)(?:api[_-]?key|secret[_-]?key|private[_-]?key|client[_-]?secret|access[_-]?token|"
        r"auth[_-]?token|bot[_-]?token|secret[_-]?access[_-]?key|password|passwd|pwd|secret|token)"
        r"[\"']?\s*[:=]\s*[\"']([^\"'\s]{12,})[\"']")),
)


def _replacement(name, rx):
    """The `re.sub` replacement for a SHAPE_RULES entry: the typed placeholder for a whole-match rule;
    for a grouped rule a callable that rewrites ONLY group 1's span, so the scheme and host of a URL,
    the webhook host path, and an assignment's key and quotes survive around the placeholder."""
    label = "[REDACTED:%s]" % name
    if not rx.groups:
        return label
    return lambda m: m.group(0)[:m.start(1) - m.start(0)] + label + m.group(0)[m.end(1) - m.start(0):]

#: NO \b anchors on the shape tokens — the prefixes (AKIA / gh[pousr]_ / eyJ…) are specific enough to
#: stand alone, and a leading \b would let a secret GLUED to a preceding word char (e.g. "id=AKIA…")
#: slip through. Bare "token" is deliberately absent (it over-redacts ordinary prose like "token
#: budget"); a real `token: <value>` assignment is caught by the key:value rule instead.
_SECRET_PATTERN_SPECS = (
    ("private-key", re.compile(r"-----BEGIN[ A-Z]*PRIVATE KEY(?: BLOCK)?-----.*?-----END[ A-Z]*PRIVATE KEY(?: BLOCK)?-----", re.DOTALL),
     "[REDACTED:private-key]"),
    #: Fallback for a key whose END marker never arrives — truncated at the source, or cut mid-capture.
    #: It has to consume the BODY, not just the header: replacing the header alone published every line
    #: underneath it. Whitespace is `(?:\\[rn]|\s)` because the dominant carriers serialize first —
    #: json.dumps()/str() turn the key's newlines into literal \n ESCAPES, and a real-whitespace pattern
    #: stops dead at the first one. Proc-Type:/DEK-Info: are the RFC1421 encrypted-PEM headers that sit
    #: between header and body; that list is closed and colon-anchored (Subject:/Version:/Comment: are
    #: deliberately absent — they open ordinary prose). The body is a run of long base64 lines, so
    #: `{16,}` stops at short prose and a document merely DISCUSSING the marker keeps its text; the
    #: `{1,15}` tail then takes a mid-line truncation fragment ONLY at end-of-input.
    #:
    #: WHAT THIS DOES AND DOES NOT COVER — the residual is NOT bounded to a fixed number of characters:
    #: consumption walks recognized headers and long base64 runs and STOPS at the first sub-16-char run
    #: or any non-base64 byte inside the body. Everything from that gap onward SURVIVES, however much
    #: of it there is. So a CANONICAL unterminated key — a clean body cut short at the source, which is
    #: the case this fallback exists for — is consumed in full; a MANGLED body (a foreign byte or a
    #: short run partway down) is redacted only as far as the gap, and complete key lines after it are
    #: published. Terminated keys never reach here at all: the DOTALL BEGIN..END pattern above owns
    #: them outright. The same stop rule is why an UNRECOGNIZED header line (e.g. `Comment:`) between
    #: BEGIN and the body halts consumption immediately and leaves the whole body — accepted on
    #: purpose, because the alternative is open-ended header matching that would eat ordinary prose.
    #: `(?: BLOCK)?` admits the PGP armor header (`-----BEGIN PGP PRIVATE KEY BLOCK-----`); its
    #: UNTERMINATED form stops here too, at its `Version:`/`Comment:` armor lines (same accepted
    #: cost, pinned by test) — the terminated form is owned outright by the DOTALL pattern above.
    #: Both costs are pinned by test so the next reader meets the real behavior, not a comforting
    #: bound. Widening the run rule, or opening the header list, is a deliberate decision with its own
    #: false-positive price — not a typo to fix in passing.
    #: No possessive/atomic groups: those are 3.11+, and CI still runs 3.10.
    ("private-key", re.compile(r"-----BEGIN[ A-Z]*PRIVATE KEY(?: BLOCK)?-----"
                r"(?:(?:\\[rn]|\s)*(?:Proc-Type|DEK-Info):[^\n]{0,120})*"
                r"(?:(?:\\[rn]|\s)*[A-Za-z0-9+/=]{16,})*"
                r"(?:(?:\\[rn]|\s)*[A-Za-z0-9+/=]{1,15}(?=(?:\\[rn]|\s)*$))?"),
     "[REDACTED:private-key]"),
    ("aws-key", re.compile(r"(?:AKIA|ASIA)[0-9A-Z]{16}"), "[REDACTED:aws-key]"),
    ("gh-token", re.compile(r"gh[pousr]_[0-9A-Za-z]{20,}"), "[REDACTED:gh-token]"),
    ("jwt", re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), "[REDACTED:jwt]"),
    ("auth", re.compile(r"(?i)\b(?:bearer|basic|digest)\s+[A-Za-z0-9+/=._\-]{8,}"), "[REDACTED:auth]"),
    #: The two #629 redactor-only rules run BEFORE the gate's shapes: the shape rule `credential-assignment`
    #: (quoted, `{12,}`) stops at an escaped quote and would leave a tail the suffix rule could then no
    #: longer repair, so the value must be consumed whole first.
    #: An HTTP-style `Authorization` header: the scheme word is open-ended (NTLM, Negotiate, AWS4-...), so
    #: everything after the separator up to the end of the line is the credential. Over-redacts a prose
    #: line that merely starts with the header name; accepted, fail toward redaction.
    ("authorization-header", re.compile(r"(?i)(authorization[\"']?[ \t]*(?::=|=>|[:=])[ \t]*)[^\n]+"),
     r"\1[REDACTED]"),
    #: Keyed on the key-name SUFFIX with no `\b`: `GITHUB_TOKEN=` / `DB_PASSWORD=` have no word boundary
    #: before `TOKEN`/`PASSWORD` (`_` is a word character), so an anchored pattern let every env-style
    #: name through (#629). The prefix is left in the text, so the key name survives the redaction.
    #: Separators `=`, `:`, `:=`, `=>`. A quoted value runs to its closing quote (escape-aware) or,
    #: unterminated, to end of line, so spaces inside it leave no tail; anything else (including a
    #: serialised-twice `\"value\"`, values holding `&`, `<`, `>` and a stray quote) is a run of
    #: non-space characters (min 4). Linear: no leading character class, no nested quantifier. A name
    #: with a trailing suffix (`token_file=`, `max_tokens=`) is deliberately NOT matched, so counters
    #: and paths survive.
    ("credential-assignment-suffix", re.compile(r"(?i)(api[_-]?key|secret[_-]?key(?:[_-]?base)?|private[_-]?key|client[_-]?secret|"
                r"access[_-]?(?:token|key)|auth|credentials?|token|secret|password|passwd|pwd|"
                r"passphrase)(?:\\*[\"'])?\]?\s*(?::=|=>|[:=])\s*"
                r"(?:(?:token|api[_-]?key|bearer|basic|digest)[ \t]+)?"
                r"(?:\"{3}[^\n]+|'{3}[^\n]+|\"(?:\\.|[^\"\\\n])+\"?|'(?:\\.|[^'\\\n])+'?|\S{4,})"),
     r"\1: [REDACTED]"),
    #: The gate's shapes, before the generic key:value rule so each keeps its provider label.
    *((name, rx, _replacement(name, rx)) for name, rx in SHAPE_RULES),
    #: The original anchored rule stays, UNCHANGED, as the commit gate's rule: the gate shares this table
    #: (`COMMIT_SHAPE_RULES`) and a gate's false-positive budget differs from a redactor's -- the wider
    #: rules above roughly double the tracked-tree hits on ordinary code (a variable assigned from a call).
    ("credential-assignment", re.compile(r"(?i)\b(api[_-]?key|secret[_-]?key|private[_-]?key|client[_-]?secret|"
                r"access[_-]?token|authorization|token|secret|password|passwd|pwd)\b[\"']?\s*[:=]\s*"
                r"[\"']?[^\s\"'<>&]{4,}"),
     r"\1: [REDACTED]"),
)

# Public only to the commit boundary: rule and regular expression, never a matching span/value.
# `scrub()` below still owns the text-redaction behaviour.
# Redactor-only (#629): too wide for a commit gate, which would refuse ordinary code such as a line that
# builds a header or assigns a variable from a call. The gate keeps the original anchored rules.
_REDACTOR_ONLY = frozenset({"authorization-header", "credential-assignment-suffix"})
COMMIT_SHAPE_RULES = tuple((name, rx) for name, rx, _replacement_ in _SECRET_PATTERN_SPECS
                           if name not in _REDACTOR_ONLY)
_SECRET_PATTERNS = tuple((rx, replacement) for _name, rx, replacement in _SECRET_PATTERN_SPECS)

# These are public synthetic values deliberately used in Sigma's own redaction tests.  The list is
# exact rather than prefix/path based: it cannot become a general bypass for a real credential.
COMMIT_FIXTURE_VALUES = frozenset({"AKIAIOSFODNN7EXAMPLE"})  # leak-scan: allow aws-key public test fixture


# --- the gate-only judge for `credential-assignment` (#961, #2495) --------------------------------
#
# The two table entries of that name fire on the KEY: any 4+ characters after `token` or `password`. They
# stay as they are, because `scrub()` and the scanners share them. The commit gate skips both and judges
# the VALUE here. A finding carries a KIND, because the row is read before its path is known, and
# `commit_verdict(kind, path)` turns the two into "stop", "warn" or "":
#   random   a quoted value that `looks_real`, an unquoted one that is strongly random too, or a literal later
#            in the same value that `_operand_random` accepts: stops in every file.
#   literal  any other quoted literal of `WEAK_LENGTH`+ characters: stops in product files, warns in
#            tests, scripts and docs.
#   mixed    an unquoted value that `looks_real` but may be a name (`token2`), and
#   word     any other unquoted value of `WEAK_LENGTH`+ characters that is the whole value: a literal in
#            config, shell and unlisted files, a name in a code file.
#   hash     7 to 12 lower-case hex characters later in an unquoted value: a commit hash in code and documents.
# What this lets through on purpose is listed in docs/threat-model.md.
WEAK_LENGTH = 8
#: Rows a value left open may run on for; past it the scan gives up rather than read a whole file as one value.
CARRY_ROWS = 20

_PLACEHOLDER_VALUE = re.compile(r"(?i)(?:your[-_ ].*|.*[-_]here|changeme|change[-_]me|example|"
                                r"placeholder|dummy|redacted|x{3,}|\*{3,}|\.{3,}|none|null)")
#: A kebab/snake identifier (`feature-classify-tier1`): words, each at most two trailing digits.
_IDENTIFIER = re.compile(r"[A-Za-z]+\d{0,2}(?:[-_.][A-Za-z]+\d{0,2})+")


def looks_real(value):
    """The kit's ONE "is this a credential value?" test, shared with `tools/leak_scan.py`: a digit and a
    letter, and not a placeholder, a template, a URL path or query, or a dotted or dashed name."""
    value = value.strip().strip("\"'`,;").strip()
    if not value or value.startswith(("<", "${", "$", "{{", "%", "/")) or re.search(r"[?&]", value):
        return False  # a placeholder, a template, or a URL path/query -- not a credential
    if _PLACEHOLDER_VALUE.fullmatch(value):
        return False
    return bool(re.search(r"\d", value) and re.search(r"[A-Za-z]", value)
                and not _IDENTIFIER.fullmatch(value))


#: The CLOSED set of suffixes whose unquoted values are names, not literals (#961). Every other file --
#: config, data, an unknown or missing suffix, a case variant such as `a.PY` -- reads an unquoted value
#: as a literal. Closed so that a file nobody listed fails closed; widening it is a deliberate one-line
#: change a test pins. HCL is here because an unquoted HCL value is always a reference (#2495).
COMMIT_CODE_SUFFIXES = frozenset((".py", ".pyi", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts",
                                  ".cts", ".vue", ".svelte", ".java", ".kt", ".kts", ".scala", ".groovy",
                                  ".gradle", ".go", ".rs", ".rb", ".php", ".cs", ".swift", ".dart", ".c",
                                  ".h", ".cc", ".cpp", ".hpp", ".m", ".mm", ".lua", ".ex", ".exs",
                                  ".tf", ".hcl"))
_DOC_SUFFIXES = (".md", ".mdx", ".markdown", ".rst", ".adoc")
_PROSE_SUFFIXES = _DOC_SUFFIXES + (".html", ".htm")
_TEST_DIRS = frozenset(("test", "tests", "__tests__", "e2e", "testdata"))
_SPEC_DIRS = frozenset(("spec", "specs"))
#: Top level only: deeper, a `scripts/` directory is often the shipped product.
_RELAXED_ROOTS = frozenset(("scripts", "docs", "doc"))
_TEST_BASENAME = re.compile(r"test_.*|conftest\.py|.*(?:_test|\.test|\.spec)\.[^.]+")


def commit_code_path(path):
    """True only when the basename has a stem and its last suffix, exactly as git stores it (so
    case-sensitive), is in `COMMIT_CODE_SUFFIXES`. `None` or an empty path is not a code path."""
    if not path:
        return False
    stem, dot, suffix = str(path).rsplit("/", 1)[-1].rpartition(".")
    return bool(dot and stem) and "." + suffix in COMMIT_CODE_SUFFIXES


def commit_relaxed_path(path, weak=()):
    """True for a test, a script or a document, where a weak literal warns instead of stopping (#2495), and for
    any file under one of the operator's `weak` directories (`work.weak_secret_paths`, already checked: whole
    path parts, no trailing slash). `None` or an empty path is a product file: fail closed."""
    if not path:
        return False
    if any(str(path).startswith(prefix + "/") for prefix in weak):
        return True
    *dirs, name = str(path).split("/")
    if name.endswith(_DOC_SUFFIXES) or not _TEST_DIRS.isdisjoint(dirs) or dirs and dirs[0] in _RELAXED_ROOTS:
        return True
    # `openapi.spec.yaml` and `spec/api.json` are product files: these two count for code only.
    return commit_code_path(name) and bool(_TEST_BASENAME.fullmatch(name) or not _SPEC_DIRS.isdisjoint(dirs))


def commit_verdict(kind, path, weak=()):
    """"stop", "warn" or "" for one finding's kind in one file. `None` as the kind is any other rule. `weak` is
    `commit_relaxed_path`'s: of what stops, it turns only `literal` and `word` into a warning."""
    if kind in (None, "random"):
        return "stop"
    relaxed = commit_relaxed_path(path, weak)
    if kind != "literal":
        if commit_code_path(path):
            return ""
        if str(path or "").endswith(_PROSE_SUFFIXES):
            return "warn" if kind == "mixed" and relaxed else ""
        if kind in ("mixed", "hash"):
            return "stop"
    return "warn" if relaxed else "stop"


#: The redactor's suffix names (`credential-assignment-suffix`) without a bare `auth`, and `authorization`.
#: No left boundary, so `EXAMPLE_TOKEN` and `dbPassword` count; a name that goes on (`max_tokens`) does not.
#: Each separator is refused when it is half of another operator: `==`, `=~ `, `::`.
_KEY = re.compile(r"(?i)(?:api[_-]?key|secret[_-]?key(?:[_-]?base)?|private[_-]?key|client[_-]?secret|"
                  r"access[_-]?(?:token|key)|authorization|credentials?|token|secret|password|passwd|pwd|"
                  r"passphrase)(\\{0,4}[\"'])?(\])?[ \t]{0,64}(?:[?!](?=:))?(?::=|=>|=(?![=>]|~[ \t])|:(?![:=]))[ \t]*")
_NAME_CHARS = re.compile(r"[A-Za-z0-9_.$-]*\Z")
#: What a template substitutes, and Sigma's own redaction markers: removed before a value is judged.
_TEMPLATE = re.compile(r"\$\{[^{}]*\}|\$\([^()]*\)|\{\{[^{}]*\}\}|\{[A-Za-z_][^{}\"']*\}|(?<![A-Za-z0-9])\$[A-Za-z_][A-Za-z0-9_]*"
                       r"|%\([A-Za-z_]\w*\)[a-z]|%[sdrf]|<[A-Za-z][A-Za-z0-9_ .-]*>|\[REDACTED(?::[a-z-]+)?\]")
#: A shell default, `${NAME:-text}`: the text is a literal. A bare `-` counts after an upper-case name only,
#: because `${total-discount}` is arithmetic in a JavaScript template.
_SHELL_DEFAULT = re.compile(r"\$\{(?:[A-Za-z_]\w*:[-=]|[A-Z_][A-Z0-9_]*[-=])([^{}]*)\}")
_CONSTANT = re.compile(r"(?i)true|false|none|null|nil|undefined|yes|no")
_SECRET_PREFIXES = ("ghp_", "gho_", "ghu_", "ghs_", "ghr_", "github_pat_", "sk_live_", "sk_test_",
                    "rk_live_", "rk_test_", "AKIA", "ASIA", "AIza", "eyJ", "xox")
_SEGMENT = re.compile(r"[A-Za-z0-9_+/=-]+")
#: Each ASCII letter -> "a" and each ASCII digit -> "0": a token's letter/digit shape.
_SHAPE = str.maketrans(string.ascii_letters + string.digits, "a" * 52 + "0" * 10)


def _strongly_random(text):
    """True when a run of `text` could not pass for a name: it `looks_real` and has a provider prefix, 3+
    letter/digit changes, or 24+ characters with 4+ digits."""
    for match in _SEGMENT.finditer(text):
        run = match.group()
        if not looks_real(run):
            continue
        shape = run.translate(_SHAPE)
        if (run.startswith(_SECRET_PREFIXES) or shape.count("a0") + shape.count("0a") >= 3
                or (len(run) >= 24 and shape.count("0") >= 4)):
            return True
    return False


def _without_templates(text):
    """`text` with every template form removed, except a shell default's text and a form whose own text is
    strongly random."""
    if "${" in text:
        text = _SHELL_DEFAULT.sub(r"\1", re.sub(r"(?<=[-=])\$\{\w+\}", "", text))
    return _TEMPLATE.sub(lambda m: m.group() if _strongly_random(m.group()) else "", text)


def _quoted_kind(body):
    """The kind of a quoted literal that IS the value. A sentence is random only by one of its words."""
    left = _without_templates(body)
    if _strongly_random(left) or (len(left) >= 4 and not re.search(r"\s", left.strip()) and looks_real(left)):
        return "random"
    return "literal" if len(left.strip()) >= WEAK_LENGTH else None


def _operand_random(body):
    """True for a quoted literal LATER in a value (a call's argument, a default, a fallback) that is no name,
    path or pattern: strongly random, or one word of `WEAK_LENGTH`+ characters that `looks_real` and holds no
    `/`, `:`, bracket, `\\`, `^` or `|`."""
    left = _without_templates(body)
    return _strongly_random(left) or bool(len(left) >= WEAK_LENGTH and not re.search(r"[\s/:\\\[\](){}<>^|]", left)
                                          and looks_real(left))


#: An unquoted value: up to a space or a quote. Then, for `word`, nothing but closers and a comment.
_RUN = re.compile(r"[^\s\"'`]+")
_ENDS = re.compile(r"[ \t\r]*(?:[#;].*|//.*)?\Z", re.DOTALL)
_PRIVATE_FIELD = re.compile(r"[ \t]*#\w")
_COMMENT_ROW = re.compile(r"[ \t]*(?:#|//|\*|--|;)")


def _unquoted_kind(text, start, end, in_string, commented):
    """The kind of the unquoted value at `start`, which the next key's start `end` bounds."""
    match = _RUN.match(text, start, end)
    if not match:
        return None
    left = _without_templates(match.group()).strip(",;:()[]{}")
    if _strongly_random(left):
        return "random"
    whole = bool(_ENDS.match(text, match.end()))
    head = _without_templates(re.split(r"[&<>]", match.group(), maxsplit=1)[0]).strip(",;:()[]{}")
    if len(head) >= 4 and looks_real(head):     # `<value>&next=1`: the part before the symbol is a value too
        if in_string and len(head) >= WEAK_LENGTH and "(" not in match.group():
            return "random"                 # text inside a string literal is no name, whatever the file
        return "mixed" if whole or not commented else None
    if (whole and len(left) >= WEAK_LENGTH
            and (match.group()[0] not in "$/!*|%~.[{(<&>" or _SHELL_DEFAULT.match(match.group()))
            and not _CONSTANT.fullmatch(left)
            and (left.lower().startswith("change") or not _PLACEHOLDER_VALUE.fullmatch(left))):
        return "word"
    return None


#: An opening quote where a value or an operand starts: any string prefix, a serialised `\"`, `"""` or `'''`.
_OPEN_QUOTE = re.compile(r"(?:[bBrRuUfF]{1,2}(?=[\"'`])|@)?(\\{0,4}(?:\"{3}|'{3}|[\"'`]))")
_BEFORE_LITERAL = re.compile(r"[ \t(]*(?:\{(?=`))?")           # `{` before a backtick: a JSX attribute
_BODY = {quote: re.compile(r"(?:[^%s\\]|\\.)*" % quote, re.DOTALL) for quote in "\"'`"}
#: Every string of a row, each never failing (unterminated runs to the end) and an apostrophe inside a word
#: opening none, so one `finditer` is linear.
_STRINGS = re.compile(r'\\.|"(?:[^"\\]|\\.)*(?:"|\\?\Z)|(?<![A-Za-z0-9])[bBrRuUfF]{0,2}\'(?:[^\'\\]|\\.)*(?:\'|\\?\Z)'
                      r"|`(?:[^`\\]|\\.)*(?:`|\\?\Z)", re.DOTALL)
#: One token of the value scan. A word is one token, so an apostrophe inside it opens nothing.
_TOKEN = re.compile(r"(?P<block>/\*.*?(?:\*/|\Z))|(?P<comment>//|(?:^|(?<=\s))#)|(?P<open>[(\[{])|(?P<close>[)\]}])"
                    r"|(?P<end>[,;])|(?P<assign>(?<![=!<>:+*/%&|^-])=(?![=>~]))|(?P<ask>\?(?![?.:]))|(?P<generic>(?<=\w)<[A-Za-z][\w ,.|\[\]]{0,80}>)|(?P<space>\s+)"
                    r"|(?P<word>[A-Za-z0-9_$]+(?:'[A-Za-z]+)*)|(?P<other>.)", re.DOTALL)
#: The operators that, ending a row's code, carry the next row's operand into the value. A `:` counts only
#: after a `?` (a ternary); alone it ends a Python block opener or a YAML key.
_TRAILING_OPERATOR = re.compile(r"(?:\\|=|\?:?|:|\+|\|\||&&|(?<![\w.$])(?:or|and|if|else|do(?:[ \t]{0,8}\|[^|]{0,40}\|)?))\Z")
_COMMENT_LEAD = re.compile(r"[ \t]*(?:#|//|\*)?")
#: In code and documents an abbreviated commit hash later in a value is a reference (`token: see commit <hash>`).
_COMMIT_HASH = re.compile(r"[0-9a-f]{7,12}")
_KINDS = (None, "random", "hash", "literal", "mixed", "word")          # strictest first


def _fixture(text):
    """True when `text` holds one of the exact synthetic values this repository's own tests use."""
    return any(re.search(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(value), text)
               for value in COMMIT_FIXTURE_VALUES if value in text)


def _string_at(text, start, closing):
    """`(body, end, closed)` of the string whose body starts at `start` and that `closing` ends."""
    if len(closing) == 1:
        end = _BODY[closing].match(text, start).end()
    else:
        end = text.find(closing, start)
        end = len(text) if end < 0 else end
    closed = text.startswith(closing, end)
    return text[start:end], end + (len(closing) if closed else 0), closed


def _keys(text):
    """`[(left, column, value_start, subscript)]` for each secret-like name with a separator: `left` is where
    the whole name (its prefix and opening quote included) starts and `subscript` is 1 for `x["name"] =`."""
    keys = []
    for match in _KEY.finditer(text):
        column = _NAME_CHARS.search(text, max(0, match.start() - 128), match.start()).start()
        left = column - 1 if match.group(1) and text[column - 1:column] in ("'", '"') else column
        keys.append((left, column, match.end(), bool(match.group(2))))
    return keys


class _Value:
    """One value being read: `column` of its key, the bracket `depth` it started at, `direct` while the next
    literal IS the value (only openers since the separator or an assigning `=`), `asked` after a `?`, and the
    `rows` it may still go on for."""
    __slots__ = ("column", "depth", "direct", "asked", "rows")

    def __init__(self, column, depth):
        self.column, self.depth, self.direct, self.asked = column, depth, True, False
        self.rows = CARRY_ROWS


class CommitRows:
    """The commit gate's reader for one diff: `findings(line, text)` per added row, in file order.

    It keeps what one row cannot show: a value left open (a bracket, a quote, a trailing operator) goes on
    in the next ADJACENT added row, so the literal of a wrapped call is judged where it stands (#2495).
    `new_file()` starts afresh. Work is linear in the row, each key judged once and each token visited once, and linear in the rows,
    because a value is open for `CARRY_ROWS` rows at most."""

    def __init__(self):
        self._line, self._commented, self._in_comment, self._private = None, False, False, False
        self._stack, self._depth, self._quote = [], 0, None

    def new_file(self):
        """Forget what is open: the next row belongs to another file, or an operator's entry cleared this one."""
        self._line, self._stack = None, []

    @property
    def is_open(self):
        """True while the last row's value goes on in the next one."""
        return bool(self._stack)

    def findings(self, line, text):
        """`[(rule, column, kind)]`, value-free, one per rule and column with its strictest kind. `kind` is
        None for every rule but `credential-assignment`; `commit_verdict` turns it into an outcome."""
        found = {}
        for name, rx in COMMIT_SHAPE_RULES:
            if name != "credential-assignment":
                for match in rx.finditer(text):
                    if not _fixture(match.group()):
                        found[name, match.start() + 1] = None
        for column, kind in self._values(line, text):
            key = ("credential-assignment", column + 1)
            if kind and (key not in found or _KINDS.index(kind) < _KINDS.index(found[key])):
                found[key] = kind
        return [(rule, column, kind) for (rule, column), kind in found.items()]

    def _values(self, line, text):
        self._commented = bool(_COMMENT_ROW.match(text))
        if (self._line is None or line != self._line + 1
                or self._in_comment and not self._commented and not self._private):  # the comment ended
            self._stack, self._depth, self._quote = [], 0, None
        self._line, self._stack = line, [value for value in self._stack if value.rows > 0]
        if not self._stack:
            self._depth, self._quote = 0, None
        keys = _keys(text)
        if not keys and not self._stack:
            return []
        if not self._stack:
            # `#name` may be a commented-out line or a JavaScript private field: either way it goes on
            self._in_comment, self._private = self._commented, bool(_PRIVATE_FIELD.match(text))
        return self._direct(text, keys) + self._scan(text, keys)

    def _direct(self, text, keys):
        """Every key's own value, wherever the key stands: in code, in a comment or inside a string."""
        out, spans, inside = [], [m.span() for m in _STRINGS.finditer(text)] if keys else [], 0
        for index, (_left, column, start, _subscript) in enumerate(keys):
            bound = keys[index + 1][0] if index + 1 < len(keys) else len(text)
            while inside < len(spans) and spans[inside][1] <= start:
                inside += 1
            in_string = inside < len(spans) and spans[inside][0] < column
            opened = _OPEN_QUOTE.match(text, _BEFORE_LITERAL.match(text, start).end())
            if opened and in_string and opened.end() == spans[inside][1]:
                continue                    # the quote that closes the string the key is in: no value
            if opened and opened.end() <= max(bound, start):
                body, _end, _closed = _string_at(text, opened.end(), opened.group(1))
                kind = None if _fixture(body) else _quoted_kind(body)
                if kind == "literal" and self._commented and re.search(r"\s", body.strip()):
                    kind = None             # a quoted phrase in a comment is prose
            else:
                kind = (None if _fixture(text[start:min(bound, start + 256)])
                        else _unquoted_kind(text, start, bound, in_string, self._commented))
            out.append((column, kind))
        return out

    def _scan(self, text, keys):
        """The literals later in a value, on its own row or a following one, and what stays open."""
        out, stack, depth, pos, index, ended = [], self._stack, self._depth, 0, 0, None
        for value in stack:
            value.column = None             # a literal on this row is reported where it stands
            value.rows -= 1
        closing, self._quote = self._quote, None
        if stack and not closing and self._in_comment:
            pos = _COMMENT_LEAD.match(text).end()
        while pos < len(text):
            while index < len(keys) and keys[index][0] < pos:
                index += 1                  # a key inside a string: `_direct` judged it
            if index < len(keys) and pos == keys[index][0] and not closing:
                _left, column, pos, subscript = keys[index]
                depth -= subscript
                stack.append(_Value(column, depth))
                continue
            opened = None if closing else _OPEN_QUOTE.match(text, pos)
            if closing or opened:
                closing = closing or opened.group(1)
                body, end, closed = _string_at(text, opened.end() if opened else pos, closing)
                top = stack[-1] if stack else None
                if closed or top and (top.direct or not opened or len(closing) >= 3 or closing == "`"):
                    if top and not _fixture(body):
                        kind = _quoted_kind(body) if top.direct else None
                        if kind != "random":
                            kind = ("random" if _operand_random(body) else
                                    kind if not self._commented else None)
                        out.append((pos if top.column is None else top.column, kind))
                    if not closed and not ended:
                        self._stack, self._depth, self._quote = stack, depth, closing
                        return out
                    if top:
                        top.direct = False
                    pos, closing = end, None
                    continue
                closing = None              # a lone quote in prose opens nothing
                pos = opened.end()
                continue
            token = _TOKEN.match(text, pos)
            what, pos = token.lastgroup, token.end()
            if not stack:
                depth += (what == "open") - (what == "close")
                continue
            top = stack[-1]
            if what == "open":
                if token.group() == "{" and top.direct:
                    stack.pop()             # an object or a mapping: its fields have names of their own
                depth += 1
            elif what == "close":
                depth -= 1
                while stack and stack[-1].depth > depth:
                    stack.pop()
            elif what == "end":
                while stack and stack[-1].depth >= depth:
                    stack.pop()
            elif what == "assign":
                top.direct = top.depth == depth
            elif what == "comment" or what == "block" and not token.group().endswith("*/"):
                ended = ended or (stack, depth, text[:token.start()])
                stack = []
            elif what in ("word", "other", "ask") and token.group() not in ("\\", "&"):
                run = _SEGMENT.match(text, token.start()) if what == "word" else None
                if (run and _strongly_random(run.group()) and not _fixture(run.group())):
                    out.append((token.start() if top.column is None else top.column,
                                "hash" if _COMMIT_HASH.fullmatch(run.group()) else "random"))
                top.direct, top.asked = False, top.asked or what == "ask"
        stack, depth, code = ended or (stack, depth, text)
        code = code.rstrip()
        trailing = _TRAILING_OPERATOR.search(code, max(0, len(code) - 64))
        self._stack = [v for v in stack if depth > v.depth
                       or trailing and (trailing.group() != ":" or v.asked)]
        self._depth = depth
        return out


def commit_secret_findings(text):
    """`[(rule, column, kind)]` for ONE added line read on its own, value-free: `CommitRows` for a caller
    that has no diff, so a literal on a following line is not seen."""
    return CommitRows().findings(1, text)


def commit_secret_hits(text, path=None):
    """`[(rule, column)]` that would stop a commit of one added source line, never echoing a value. `path` is
    git's raw repo-relative path; a missing one is a product file that is not code: fail closed."""
    return [(rule, column) for rule, column, kind in commit_secret_findings(text)
            if commit_verdict(kind, path) == "stop"]


def scrub(text):
    """Redact secret-shaped substrings, never emitting the matched value. Returns text unchanged when
    empty/None-ish (callers pass strings)."""
    if not text:
        return text
    for pat, repl in _SECRET_PATTERNS:
        text = pat.sub(repl, text)
    return text


#: The leak scan's secret set only: the labelled specific shapes (`_SECRET_PATTERNS` names below) plus
#: `SHAPE_RULES`. Excludes the redactor-only rules (`auth`, generic key:value, authorization header),
#: which rewrite ordinary prose (plain words).
_SHAPE_SPEC_NAMES = frozenset({"private-key", "aws-key", "gh-token", "jwt"})
_SHAPE_SUBS = tuple((rx, repl) for name, rx, repl in _SECRET_PATTERN_SPECS if name in _SHAPE_SPEC_NAMES) \
    + tuple((rx, _replacement(name, rx)) for name, rx in SHAPE_RULES)


def scrub_shapes(text):
    """Like `scrub`, but applies ONLY the leak scan's SHAPE_RULES -- none of the redactor-only rules
    (`auth`, key:value) that rewrite ordinary prose. Ordinary text comes back byte-identical."""
    if not text:
        return text
    for rx, repl in _SHAPE_SUBS:
        text = rx.sub(repl, text)
    return text
