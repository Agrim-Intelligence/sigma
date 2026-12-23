"""#2495: the commit gate's `credential-assignment` rule judges the value, not the name beside it.

Every secret here is made up at run time by `random`; none is written in this file. The rows go through
`work._added_secret_hits` or a real `work.py commit`, the way production judges them, so on the code
before #2495 each test fails by an assertion. The tests named `..._is_unchanged` are pins: they hold
before and after."""
import hashlib
import json
import pathlib
import random
import string
import subprocess
import sys
import time

import pytest

import test_work as tw
from test_commit_gate_961 import COMMITTED, RULE, S, _cfg, _commit, _mod, _sha

ROOT = pathlib.Path(__file__).resolve().parent.parent
RNG = random.Random(2495)
CODE, CONFIG, ENV, TEST, SCRIPT, DOC = ("src/app.py", "deploy/app.yml", ".env", "tests/test_app.py",
                                        "scripts/run.py", "docs/guide.md")
EVERYWHERE = (CODE, "web/app.ts", CONFIG, ENV, "Dockerfile", TEST, SCRIPT, DOC, "README.md")
PRODUCT, RELAXED = (CODE, "web/app.ts", CONFIG, ENV, "Dockerfile"), (TEST, SCRIPT, DOC, "README.md")
NAMES = ("token", "password", "api_key", "client_secret", "EXAMPLE_SERVICE_TOKEN", "DB_PASSWORD",
         "AWS_SECRET_ACCESS_KEY", "dbPassword", "my-app-secret", "app.passphrase")


def _secret(length=32, alphabet=string.ascii_letters + string.digits):
    """A made-up random value with at least 3 letter/digit changes, as nearly every real one has."""
    while True:
        value = "".join(RNG.choice(alphabet) for _ in range(length))
        kinds = [c.isdigit() for c in value]
        if sum(a != b for a, b in zip(kinds, kinds[1:])) >= 3 and not value[0].isdigit():
            return value


def _word(length=12):
    """A made-up weak value: lower-case letters only."""
    return "".join(RNG.choice(string.ascii_lowercase) for _ in range(length))


def _dated():
    """A made-up word with a year on it: it looks real, and is not strongly random."""
    return _word(6) + str(RNG.randint(1990, 2030))


def _rows(monkeypatch, tmp_path, rows, name=CODE):
    """The `(line, column)` places the gate refuses for consecutive added rows of one file."""
    monkeypatch.setattr(tw.work, "_staged_added_rows",
                        tw._fake_rows({name: [(n, row) for n, row in enumerate(rows, 1)]}))
    found = tw.work._added_secret_hits(tmp_path)
    return [(line, column) for rule, line, column in found.get(name, []) if rule == RULE]


@pytest.fixture
def stops(monkeypatch, tmp_path):
    return lambda name, *rows: [line for line, _column in _rows(monkeypatch, tmp_path, rows, name)]


@pytest.fixture
def warns(monkeypatch, tmp_path, capsys):
    """`(result, the WARNING rows of stderr)` of `work.commit` over fake rows of one file."""
    def go(name, *rows, cfg=tw.ON):
        capsys.readouterr()
        out, _run = _commit(monkeypatch, tmp_path, cfg, {name: list(enumerate(rows, 1))})
        return out, "".join(row for row in capsys.readouterr().err.splitlines(True) if "WARNING" in row)
    return go


# --- 1. a value that looks random refuses, everywhere ----------------------------------------------

@pytest.mark.parametrize("name", NAMES)
def test_a_random_value_is_refused_under_every_name_quoted_or_not(stops, name):
    for path in EVERYWHERE:
        for row in (f'{name} = "{_secret()}"', f"{name}: '{_secret(20)}'", f"{name}={_secret()}",
                    f"export {name}={_secret(24)}", f'"{name}": "{_secret(40)}",'):
            assert stops(path, row) == [1], (path, len(row))


def test_every_separator_and_quote_form_is_judged(stops):
    v = _secret
    for path, row in ((CODE, f'cfg["password"] = "{v()}"'), (CODE, f'token = f"{v()}"'),
                      (CODE, f'token = ("{v()}")'), (CODE, f'token = """{v()}"""'),
                      ("a.go", f'token := "{v()}"'), ("a.rb", f'"password" => "{v()}"'),
                      ("a.ts", f'token?: string = "{v()}"'), ("a.ts", f'token!: string = "{v()}"'),
                      ("a.ts", f"const token = `{v()}`"), (CODE, f'body = "{{\\"token\\": \\"{v()}\\"}}"'),
                      (CODE, f'run("DB_PASSWORD={v()}")'), (CODE, f"# TOKEN={v()}"),
                      (CODE, f'dsn = "host=x password={"ab" + v(6)}4 user=y"')):
        assert stops(path, row) == [1], (path, row.split(v()[:1])[0][:12])


def test_a_random_literal_later_in_the_same_value_is_refused(stops):
    for path in (CODE, TEST):
        for row in (f'token = os.getenv("NAME", "{_secret()}")', f'token = cfg.x or "{_secret()}"',
                    f'token: str = "{_secret()}"', f'token: Optional[str] = "{_secret()}"',
                    f'token = f(password=cfg.x, default="{_secret()}")',
                    f'token = os.getenv("NAME", "{_dated()}")', f"token = f(name) or {_secret()}"):
            assert stops(path, row) == [1], row[:20]
    for row in ('token = get("https://api.example.com/v1/token")', 'token = get("api/v1/token")',
                'token = run("password = getBase64EncodedValue()")', 'token = f(name, "step 1 of 2")',
                f'token = f(name, "{_word(4)}123")'):       # a path, a sentence, and 7 characters
        assert stops(CODE, row) == [], row


def test_the_strong_test_has_three_ways_to_fire_on_an_unquoted_value_in_code(stops):
    alternating = "a1" + "b2" + "c" * 3                       # 3 letter/digit changes, 7 characters
    long_digits = "q" * 21 + "1234"                            # one change, 25 characters, 4 digits
    prefixed = "sk_test_" + _word(8) + "123"                    # one change, a provider prefix
    for value in (alternating, long_digits, prefixed):
        assert stops(CODE, f"token = {value}") == [1], len(value)
    for name in ("q" * 21 + "123", "q" * 19 + "1234", "sha256", "token2"):    # one short of each clause
        assert stops(CODE, f"token = {name}") == [], len(name)


# --- 2. a weak literal refuses in product code and config ------------------------------------------

def test_a_weak_quoted_literal_refuses_in_product_files_and_warns_elsewhere(stops, warns):
    short = _word(4) + "12"
    for path in EVERYWHERE:                                    # a word and a year looks real: never only a warning
        assert stops(path, f'password = "{_dated()}"') == [1], path
        assert stops(path, f'password = "{short}"') == [1], path
        assert stops(path, f'run("DB_PASSWORD={_dated()}")') == [1], path
    for value in (_word(8), _word(12), "changeme", "correct horse battery", _word(4) + "&" + _word(4)):
        for path in PRODUCT:
            assert stops(path, f'password = "{value}"') == [1], (path, len(value))
        for path in RELAXED:
            out, err = warns(path, f'password = "{value}"')
            assert out == COMMITTED, (path, len(value))
            assert err.count(RULE) == 1 and f"{path}:1:1" in err and value not in err
    for path in PRODUCT:
        assert stops(path, f'password = "{_word(7)}"') == [], path


def test_an_annotated_or_chained_default_is_a_literal_beside_the_name(stops):
    for path, row in (("a.ts", 'const password: string = "%s";'), (CODE, 'password: Optional[str] = "%s"'),
                      (CODE, 'def f(password: str = "%s"):'), (CODE, 'token = cfg.x = "%s"'),
                      (CODE, 'secret: Dict[str, str] = b"%s"'), (CODE, 'token = ("%s")')):
        assert stops(path, row % _word()) == [1], row
    assert stops(CODE, 'def f(password: str, mode: str = "%s"):' % _word()) == []
    assert stops(CODE, 'token = client.get(name="%s")' % _word()) == []


def test_an_unquoted_weak_value_is_a_literal_in_config_and_a_name_in_code(stops, warns):
    for path in (CONFIG, ENV, "Dockerfile", "run.sh", "app.properties"):
        for value in (_word(8), "12345678", "abc12"):
            assert stops(path, f"password: {value}") == [1], (path, value)
            assert stops(path, f"password={value}  # note") == [1], (path, value)
        assert stops(path, f"password: {_word(7)}") == [], path
    for path in (CODE, "web/app.ts", "infra/main.tf", TEST):
        for value in (_word(8), "token2"):
            assert stops(path, f"password = {value}") == [], (path, value)
    out, err = warns("tests/app.yml", f"password: {_word(8)}")
    assert out == COMMITTED and "tests/app.yml:1:1" in err
    assert stops("tests/app.yml", "password: abc12") == [1]
    out, err = warns(DOC, "password: abc12")
    assert out == COMMITTED and f"{DOC}:1:1" in err


# --- 3. ordinary code and prose do not refuse ------------------------------------------------------

ORDINARY = {
    CODE: ("password = new_password", "token = self.token", "token = cfg.section.name", "api_key = keys[0]",
           "token = make_token()", "token = os.environ['APP_TOKEN']", 'token = os.getenv("APP_TOKEN_V2", "")',
           'token = data.get("token")', "client = Client(token=token, secret=secret)", "token = await fetch_it()",
           "def f(token: AuthToken, secret: SecretStr | None = None) -> bool:", "    token: str", "token = None",
           'header = {"Authorization": f"Bearer {token}"}', 'token = f"{prefix}{name}"', 'token = "%s" % value',
           'token = "%(name)s"', 'if token == "%s":' % ("w" * 9), "max_tokens = 4096", 'token_file = "/etc/app/file"',
           "token = os.getenv(", "password = password or default_password", "# the token: a string the client sends",
           "token = a_very_long_function_name_that_goes_on_and_on", "token = getBase64EncodedTokenValue()",
           '"""Return the token: it never expires."""', "secret = (", 'token = "[REDACTED]"', "token = 12345678",
           "token = a1_b2_c3", 'TOKEN = re.compile(r"^Name:[A-Za-z0-9_-]+$")', "print('token=' + name_of_it + 'x')", '# the "token": "a quoted phrase here"'),
    "web/app.ts": ("const token = props.token;", "token: string;", "  token?: AuthToken;", "token: `Bearer ${token}`,",
                   "const token = process.env.APP_TOKEN ?? fallback;", "secret: { name: string }", "token => use(token)",
                   'const token = `${a}.${b}`;', "Token::new(value)", "let t = token::A1b2C3d4();"),
    "infra/main.tf": ("password = var.db_password", 'password = "${var.pw}"'),
    CONFIG: ("token: ${{ secrets.APP_TOKEN }}", 'token: "{{ vault_token }}"', "id-token: write", "password: null",
             "token: true", "secret: ${APP_SECRET}", 'password: "<your password>"', "token: [REDACTED]",
             "secret: /run/secrets/app", "# token: sha256 of the request body", "token: whatever the server returns", "a token: the string a client sends"),
    ENV: ("APP_TOKEN=", "APP_TOKEN=$OTHER_TOKEN", "APP_TOKEN=${OTHER_TOKEN}", 'APP_TOKEN="$(read_it app)"'),
    DOC: ("A token: the string a client sends back.", "Set the password: it must not be empty.",
          "- `token` = whatever the server returned",
          "The token: see `app_context.py:640-642` for it.", "Don't share the token: it's private.", "token: [REDACTED]."),
}


@pytest.mark.parametrize("path", sorted(ORDINARY))
def test_ordinary_code_and_prose_neither_refuse_nor_warn(stops, warns, path):
    for row in ORDINARY[path]:
        assert stops(path, row) == [], row
        assert warns(path, row)[1] == "", row


def test_a_template_with_a_literal_glued_on_is_still_judged(stops):
    for form in ("{prefix}-", "${prefix}", "%s-", "{{ x }}", "$(cmd)", "[REDACTED]", "<name>", "%(x)s", "$NAME-"):
        for path, value in ((TEST, form + _secret()), (CODE, form + _word(8))):
            assert stops(path, f'token = "{value}"') == [1], (path, form)


def test_every_template_form_alone_passes(stops):
    for body in ("${prefix_name}", "$(some_command)", "{{ some_name }}", "{some_name}", "$SOME_NAME",
                 "%(some_name)s", "<your value here>", "[REDACTED:aws-key]", "[REDACTED]", "%s%s%s%s%s"):
        assert stops(CODE, f'password = "{body}"') == [], body


# --- 4. the value runs on: later elements and later rows -------------------------------------------

def test_a_comma_or_a_closer_ends_the_value(stops):
    v = _secret()
    assert stops(CODE, f'data = {{"token": name, "digest": "{v}"}}') == []
    assert stops(CODE, f'f(token=name)("{v}")') == []
    assert stops(CODE, f'token = pick(name, "{v}")') == [1]


CONTINUED = (("token = os.getenv(", '    "NAME", "%s")'), ("token = os.getenv(  # prod", '    "%s")'),
             ("token = cfg.x \\", '    or "%s"'), ("token = cfg.x or", '    "%s"'),
             ("const token = process.env.X ??", '  "%s";'), ("const token = a ? b :", '  "%s";'),
             ("  #token = process.env.X ||", '    "%s";'), ("const token = env.X /* note */ ??", '  "%s";'),
             ("# token = os.getenv(", '#     "%s")'), ("token: Optional[str] = (", '    "%s"'),
             ('token = """', "%s"), ("token = [", '  "%s"]'), ("token = cfg.x +", '  "%s"'),
             ("token = \\", '  "%s"'))


@pytest.mark.parametrize("ending", ("", "\r"))
def test_a_random_literal_on_the_next_row_is_refused_where_it_stands(stops, ending):
    for first, second in CONTINUED:
        assert stops(CODE, first + ending, second % _secret() + ending) == [2], first
        assert stops(CODE, first + ending, "    name)" + ending) == [], first


def test_a_weak_literal_directly_assigned_on_the_next_row_refuses(stops):
    for first in ("token = (", "token: Optional[str] = (", "token = \\", 'token = """'):
        body = _word() if first.endswith('"""') else f'  "{_word()}"'
        assert stops(CODE, first, body) == [2], first


def test_only_an_adjacent_row_of_an_unfinished_value_continues_it(monkeypatch, tmp_path, stops):
    literal = f'    "{_secret()}",'
    assert stops(CODE, "token = name", literal) == []
    assert stops(CODE, "token = f(name)", literal) == []
    assert stops(CODE, "token = f(name, key=other)", literal) == []
    assert stops(CODE, "if not token:", literal) == []
    assert stops(CODE, "token = f(", *["    name,"] * 18, literal) == [20]
    assert stops(CODE, "token = f(", *["    name,"] * 21, literal) == []
    monkeypatch.setattr(tw.work, "_staged_added_rows",
                        tw._fake_rows({CODE: [(1, "token = f("), (3, literal)]}))
    assert tw.work._added_secret_hits(tmp_path) == {}


def test_a_value_left_open_in_one_file_does_not_run_into_the_next(tmp_path):
    """A real diff: `b.py`'s first added row has the number after `a.py`'s last one."""
    repo, _d, _committed = tw._real_repo(tmp_path)
    git = ["git", "-C", str(repo)]
    (repo / "b.py").write_text("x = 1\n")
    subprocess.run([*git, "add", "b.py"], check=True)
    subprocess.run([*git, "commit", "-qm", "base"], check=True)
    literal = f'    "{_secret()}",'
    (repo / "a.py").write_text("token = f(\n")
    (repo / "b.py").write_text(f"x = 1\n{literal}\n")
    subprocess.run([*git, "add", "a.py", "b.py"], check=True)
    assert tw.work._added_secret_hits(repo) == {}
    (repo / "a.py").write_text(f"token = f(\n{literal}\n")
    subprocess.run([*git, "add", "a.py"], check=True)
    assert tw.work._added_secret_hits(repo) == {"a.py": [(RULE, 2, 5)]}


def test_an_open_value_in_a_comment_does_not_run_into_the_code_below(stops):
    code = 'password = "correct horse battery"'
    for comment in ("# password: see the docs (internal", "# token: only read if"):
        assert stops(CODE, comment, code) == [2], comment
        assert stops(CODE, comment, f'digest = "{_secret()}"') == [], comment
    assert stops(CODE, "token = f(", "    # the first one", f'    "{_secret()}")') == [3]


def test_a_shell_default_is_a_literal_and_a_variable_default_is_not(stops):
    for path in ("docker-compose.yml", "run.sh"):
        for row in ('password: "${X:-%s}"', "password=${X:-%s}", 'password="${X-%s}"', "password=${X:=%s}"):
            assert stops(path, row % _word()) == [1], row
            assert stops(path, row % _secret()) == [1], row
        for default in ("", "$OTHER_NAME", "${OTHER_NAME}"):
            assert stops(path, 'password: "${%s:-%s}"' % ("APP_LONG_NAME", default)) == [], default
    assert stops("a.ts", "const token = `${total-discount}`;") == []


def test_a_nested_key_has_its_own_twenty_rows(stops):
    rows = ["token = f(", *["    name,"] * 19, "    password=g(", f'        "{_secret()}"),']
    assert stops(CODE, *rows) == [22]


def test_symbols_and_wrappers_do_not_hide_a_value(stops):
    half = _secret(10)
    for value in ("~" + _secret(20), f"{half}&{_word(5)}", f"{_word(5)}<{half}", f"{half}>{half}", f"{_word(5)}&{_word(5)}"):
        assert stops(ENV, f"PASSWORD={value}") == [1]
    assert stops("a.tsx", f"<Login password={{`{_secret()}`}} />") == [1]
    assert stops("a.ts", f'const password: Record<string, string> = "{_secret()}";') == [1]
    assert stops("a.pl", f'if ($token =~ "{_secret()}")') == []


def test_a_commit_hash_in_prose_is_no_secret_but_a_longer_word_is(stops):
    for path in (CONFIG, "tests/app.yml"):                         # in config it is a value
        assert stops(path, "Authorization: Token a1b2c3d4e5f6") == [1], path
    for length in (7, 12):
        assert stops("README.md", "token: see commit a1b2c3d4e5f6"[:18 + length]) == [], length
    assert stops("README.md", f"token: see {_secret(13, '0123456789abcdef')}") == [1]


def test_a_value_before_an_ampersand_is_judged_on_its_own(stops):
    for path in (CODE, TEST):
        assert stops(path, f'u = "https://h.example/?token={_dated()}&a=1"') == [1], path
    assert stops("tests/run.sh", f"token={_dated()}&& run") == [1]
    assert stops("run.sh", "tool --token=$TOKEN>/tmp/out1") == []
    assert stops(CODE, 'x = "token:<b1>value2</b1>"') == []


def test_values_that_never_close_do_not_pile_up():
    for row in ("token = (", "token = x or"):
        took = []
        for count in (1000, 8000):
            rows, started = S.CommitRows(), time.perf_counter()
            for n in range(1, count + 1):
                rows.findings(n, row)
            took.append(time.perf_counter() - started)
            assert len(rows._stack) <= S.CARRY_ROWS + 1, row        # and its own row
        assert took[1] < 24 * took[0], (row, took)


def test_a_string_longer_than_the_carry_limit_does_not_break_the_scan(stops):
    for path, quote in ((CODE, '"""'), ("a.ts", "`")):
        rows = [f"token = {quote}", *["text"] * 25, quote, "token = other_name"]
        assert stops(path, *rows) == [], quote
        assert stops(path, *rows[:26], "token = other_name", f'token = "{_secret()}"') == [28], quote


def test_no_sequence_of_rows_raises():
    """An exception refuses the whole commit without naming a line, so no input may raise one."""
    pieces = ["token", "password", " = ", ": ", "=", "(", ")", "[", "]", "{", "}", '"', "'", "`", '"""', "'''", "\\",
              '\\"', ",", ";", "#", "//", "/*", "*/", "${", "}", ":-", "$X", "%s", "<a>", "&", "?", " or", " ", "\t", "\r",
              "word", "a1b2c3", "f", "=>", ":=", "x['token'] = "]
    rng = random.Random(2495)
    for _ in range(400):
        rows = S.CommitRows()
        for n in range(1, 60):
            for _rule, column, kind in rows.findings(n, "".join(rng.choices(pieces, k=rng.randint(0, 9)))):
                assert column >= 1 and kind in S._KINDS


# --- 5. which files only warn -----------------------------------------------------------------------

def test_tests_scripts_and_docs_are_told_from_product_files_by_path():
    for path in ("tests/a.py", "test/a.py", "src/x/tests/a.py", "web/__tests__/a.ts", "spec/a.rb", "specs/a.rb",
                 "e2e/a.ts", "pkg/testdata/a.json", "src/test_a.py", "src/conftest.py", "pkg/a_test.go",
                 "web/a.test.ts", "web/a.spec.ts", "scripts/a.sh", "docs/a.html", "doc/a.txt", "src/a.md",
                 "a.mdx", "a.markdown", "a.rst", "a.adoc"):
        assert S.commit_relaxed_path(path) is True, path
    for path in ("src/a.py", "skills/x/scripts/a.py", "pkg/docs/a.yml", "src/latest/a.py", "src/contest.py",
                 "attest.py", "src/testing.py", "api/openapi.spec.yaml", "spec/openapi.yaml", "test_data.yml", "config.yml", ".env", "a.txt", "", None):
        assert S.commit_relaxed_path(path) is False, path


# --- 5b. the operator's `work.weak_secret_paths` ----------------------------------------------------

def _weak_cfg(entries):
    return {"work": {"enabled": True, "weak_secret_paths": entries}}


def test_a_listed_directory_warns_on_a_weak_value_and_only_there(warns):
    row = f'token = "{_word()}"'
    for entry in ("pkg/scripts", "pkg/scripts/"):
        for path in ("pkg/scripts/a.py", "pkg/scripts/deep/a.yml"):
            assert warns(path, row)[0].startswith("REFUSED"), path         # the default is unchanged
            out, err = warns(path, row, cfg=_weak_cfg([entry]))
            assert out == COMMITTED and f"{RULE} at {path}:1:1" in err, (entry, path)
        for path in ("pkg/scripts2/a.py", "pkg/scripts.py", "other/pkg/scripts/a.py", "pkg/a.py", "Pkg/scripts/a.py"):
            assert warns(path, row, cfg=_weak_cfg([entry]))[0].startswith("REFUSED"), (entry, path)
    out, err = warns("pkg/scripts/a.yml", f"password: {_word()}", cfg=_weak_cfg(["pkg/scripts"]))
    assert out == COMMITTED and "pkg/scripts/a.yml:1:1" in err


def test_a_value_that_looks_real_and_every_other_rule_still_refuse_in_a_listed_directory(warns):
    cfg = _weak_cfg(["pkg/scripts"])
    for path, row in (("pkg/scripts/a.py", f'token = "{_secret()}"'), ("pkg/scripts/a.py", f'token = "{_dated()}"'),
                      ("pkg/scripts/a.env", f"EXAMPLE_TOKEN={_secret()}"), ("pkg/scripts/a.yml", "password: abc12"),
                      ("pkg/scripts/a.yml", "Authorization: Token a1b2c3d4e5f6"), ("pkg/scripts/a.py", "x = " + tw._key())):
        assert warns(path, row, cfg=cfg)[0].startswith("REFUSED"), (path, row[:9])


def test_a_malformed_weak_path_is_ignored_and_counted_and_opens_nothing(warns):
    row, path = f'token = "{_word()}"', "pkg/scripts/a.py"
    bad = ["", ".", "/", "/pkg/scripts", "..", "pkg/../pkg/scripts", "./pkg/scripts", "pkg//scripts", "pkg/scripts//", "*",
           "pkg/*", "pkg/script?", "pkg/[s]cripts", "pkg\\scripts", " pkg/scripts", "pkg/scripts ", "~/pkg", None, 7, True,
           ["pkg/scripts"], {"path": "pkg/scripts"}]
    for entry in bad:
        assert tw.work._weak_secret_paths(_weak_cfg([entry])) == ((), 1), entry
        out, _err = warns(path, row, cfg=_weak_cfg([entry]))
        assert out.startswith("REFUSED") and "1 `work.weak_secret_paths` entry was ignored" in out, entry
    for value in ("pkg/scripts", {"pkg/scripts": True}, 7, True):
        assert tw.work._weak_secret_paths(_weak_cfg(value)) == ((), 1), value
        assert warns(path, row, cfg=_weak_cfg(value))[0].startswith("REFUSED"), value
    for config in ({}, {"work": True}, None, _weak_cfg([]), _weak_cfg(None)):
        assert tw.work._weak_secret_paths(config) == ((), 0), config
    assert tw.work._weak_secret_paths(_weak_cfg(["", "pkg/scripts/", 7])) == (("pkg/scripts",), 2)


def test_the_checkpoint_scan_reads_the_same_setting(tmp_path):
    repo, _d, _committed = tw._real_repo(tmp_path)
    git = ["git", "-C", str(repo)]
    (repo / "pkg" / "scripts").mkdir(parents=True)
    (repo / "pkg" / "scripts" / "a.py").write_text(f'token = "{_word()}"\n')
    subprocess.run([*git, "add", "-A"], check=True)
    assert list(tw.work._added_secret_hits(repo)) == ["pkg/scripts/a.py"]
    assert tw.work._added_secret_hits(repo, weak=("pkg/scripts",)) == {}
    source = (ROOT / "skills/sigma-loop/scripts/work.py").read_text()
    stop = source[source.index("def _checkpoint_push_stop("):source.index("def checkpoint(")]
    assert "_added_secret_hits(path, _allowed_secret_content(config), rev, _weak_secret_paths(config)[0])" in stop


def test_the_weak_path_setting_is_an_operators_everywhere_it_is_named(warns):
    out, _err = warns(CODE, f'token = "{_word()}"')
    hint = out[out.index("work.weak_secret_paths"):]
    assert out.index("OPERATOR ruling") < out.index("work.weak_secret_paths") and "random" in hint
    template = json.loads((ROOT / "skills/sigma-init/templates/config.json.tmpl").read_text())["work"]
    assert template["weak_secret_paths"] == [] and "OPERATOR" in template["_weak_secret_paths"]
    row = next(r for r in tw.work.ENFORCEMENT_GATES if r["function"] == "_secret_refusal")
    assert "work.weak_secret_paths" in row["settings"]
    for page in ("docs/threat-model.md", "site/settings.html", "skills/sigma-loop/references/landing.md", "docs/enforcement.md"):
        assert "work.weak_secret_paths" in (ROOT / page).read_text(), page


def test_the_doctor_shows_the_weak_path_setting_only_when_it_is_written(tmp_path):
    doctor = _mod("../../sigma-doctor/scripts/doctor")
    assert doctor.weak_secret_path_rows({}) == [] and doctor.weak_secret_path_rows(_weak_cfg([])) == []
    good, = doctor.weak_secret_path_rows(_weak_cfg(["pkg/scripts"]))
    assert good["ok"] and "pkg/scripts" in good["name"] and "operator's list" in good["name"]
    bad, = doctor.weak_secret_path_rows(_weak_cfg(["pkg/scripts", "*"]))
    assert not bad["ok"] and "1" in bad["name"] and "weak_secret_paths" in bad["fix"]
    (tmp_path / "pkg" / "scripts").mkdir(parents=True)
    (tmp_path / "pkg" / "a.py").write_text("")
    good, = doctor.weak_secret_path_rows(_weak_cfg(["pkg/scripts"]), tmp_path)
    assert good["ok"]
    for entry in ("pkg/a.py", "pkg/script", "x" * 5000):           # a file, a mistyped name, a name no disk holds
        row, = doctor.weak_secret_path_rows(_weak_cfg(["pkg/scripts", entry]), tmp_path)
        assert not row["ok"] and entry in row["fix"] and "pkg/scripts," not in row["fix"], entry


# --- 6. the gesture: work.py commit in a real repository -------------------------------------------

def test_the_documented_commit_warns_on_stderr_and_refuses_the_random_value(tmp_path, capsys):
    repo, d, committed = tw._real_repo(tmp_path)
    weak, strong = _word(), _secret()
    (repo / "tests").mkdir()
    (repo / "tests" / "test_a.py").write_text(f'x = 1\npassword = "{weak}"\n')
    (repo / "app.py").write_text("\n".join(r for r in ORDINARY[CODE] if r[-1] != "(") + "\n")
    assert tw.work.commit(d, tw.ON, "0001-x.md", message="test: warn") == COMMITTED
    err = capsys.readouterr().err
    assert "WARNING" in err and RULE in err and "tests/test_a.py:2:1" in err and "app.py" not in err
    assert weak not in err
    (repo / "deploy.env").write_text(f"EXAMPLE_SERVICE_TOKEN={strong}\n")
    out = tw.work.commit(d, tw.ON, "0001-x.md", message="test: refuse")
    assert out.startswith("REFUSED") and f"{RULE} at deploy.env:1:1" in out
    assert strong not in out + capsys.readouterr().err


def test_existing_allowlist_entries_still_clear_and_never_hurt(warns):
    ordinary, random_row, weak = "token = my_token", f'token = "{_secret()}"', f'token = "{_word()}"'
    for row in (ordinary, random_row, weak):
        for entry in ({"line_sha256": _sha(row)}, {"path": TEST}):
            out, err = warns(TEST, row, cfg=_cfg([{"rule": RULE, "reason": "made up", **entry}]))
            assert (out, err) == (COMMITTED, ""), (row[:8], entry)
    assert warns(TEST, random_row)[0].startswith("REFUSED")
    # an entry on one argument clears that row only
    first, second = (f'    "{_secret()}",' for _ in "12")
    entry = {"rule": RULE, "reason": "made up", "line_sha256": _sha(first)}
    out, _err = warns(CODE, "password = f(", first, second, cfg=_cfg([entry]))
    assert out.startswith("REFUSED") and f"{CODE}:3:" in out and f"{CODE}:2:" not in out
    # an entry on a key row whose value goes on clears the rows it goes on to, as it did before
    wrapped = ("token = f(", f'    "NAME", "{_secret()}")')
    assert warns(CODE, *wrapped)[0].startswith("REFUSED")
    entry = {"rule": RULE, "reason": "made up", "line_sha256": _sha(wrapped[0])}
    assert warns(CODE, *wrapped, cfg=_cfg([entry])) == (COMMITTED, "")


def test_a_comparison_is_not_an_assignment(stops):
    """Not caught before #2495 either; docs/threat-model.md names it."""
    assert stops(CODE, f'if token == "{_secret()}":') == []


def test_every_word_of_an_unquoted_value_is_judged(stops):
    for path in EVERYWHERE:
        assert stops(path, f"Authorization: Scheme {_secret()}") == [1], path
        assert stops(path, f"password=ab,{_secret()}") == [1], path


def test_a_name_inside_a_value_is_not_a_template_and_a_random_template_is_judged(stops):
    glued = _word(2) + "$" + _dated()
    assert stops(TEST, f'password = "{glued}"') == [1]
    for form in ('token = "{%s}"', 'token = "<%s>"', 'token = "$%s"'):
        assert stops(TEST, form % _secret()) == [1], form


def test_a_stand_in_is_not_a_weak_value_but_a_default_password_is(stops):
    for value in ("your-token-here", "placeholder", "xxxxxxxxxx"):
        assert stops(ENV, f"EXAMPLE_TOKEN={value}") == [], value
    assert stops(ENV, "DB_PASSWORD=changeme") == [1]


def test_a_comment_ends_the_value_and_a_mapping_has_names_of_its_own(stops):
    literal = f'    "{_secret()}",'
    assert stops(CODE, "token = name  # don't (", literal) == []
    assert stops(CODE, "token = f(  # don't", literal) == [2]
    assert stops("a.ts", "secret: {", f'  id: "{_secret()}",') == []
    assert stops("a.ts", "token = name or /* pick one", literal) == [2]
    assert stops("a.ts", f"token = name /* or '{_word()}'", literal) == []


# --- 7. what must not move -------------------------------------------------------------------------

def test_the_shared_table_and_every_other_rule_is_unchanged(stops):
    table = json.dumps([[name, rx.pattern, rx.flags, repl if isinstance(repl, str) else None]
                        for name, rx, repl in S._SECRET_PATTERN_SPECS])
    assert hashlib.sha256(table.encode()).hexdigest() == (
        "9463920c6ccf0f154bcb70b5213c1b379b10282ba4f37d97223bec44822c0006")
    assert sum(name == RULE for name, _rx in S.COMMIT_SHAPE_RULES) == 2
    for name, rx in S.COMMIT_SHAPE_RULES:
        if name == "aws-key":
            assert (name, 5) in S.commit_secret_hits("x = " + tw._key(), path=TEST)


def test_the_leak_scan_uses_the_gates_own_looks_real_test(tmp_path):
    source = (ROOT / "tools" / "leak_scan.py").read_text()
    assert "def _is_real_value" not in source and "looks_real" in source
    assert S.looks_real(_secret()) and not S.looks_real(_word()) and not S.looks_real("${A1B2}")
    # a scrub.py without the function is a refusal (exit 2), never a scan with no value test
    for rel in ("tools/leak_scan.py", "skills/sigma-loop/scripts/scrub.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text((ROOT / rel).read_text())
    with open(tmp_path / "skills/sigma-loop/scripts/scrub.py", "a") as f:
        f.write("\ndel looks_real\n")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    proc = subprocess.run([sys.executable, str(tmp_path / "tools/leak_scan.py")], cwd=tmp_path,
                          capture_output=True, text=True)
    assert proc.returncode == 2 and "REFUSED" in proc.stderr and "looks_real" in proc.stderr


def test_a_long_row_is_judged_in_linear_time():
    """Doubling the row must not quadruple the time: a quadratic scan does, whatever the machine."""
    shapes = ("token = a(" + "%s", "token=ab,%s", "token = %s", "%s token: x")
    bodies = ("[", ")", "'", '"', '\\"', "token=", "token = f(", "${", "{{", "a.", " or ", "<a ", "`x` ", "= ", "/* ", "%(a", "((  ")
    for shape in shapes:
        for body in bodies:
            best = []
            for size in (8000, 64000):
                line = shape % (body * (size // len(body)))
                took = []
                for _ in range(3):
                    started = time.perf_counter()
                    S.commit_secret_hits(line, path=CONFIG)
                    took.append(time.perf_counter() - started)
                best.append(min(took))
            assert best[1] < 0.02 or best[1] < 24 * best[0], (shape, body, best)
