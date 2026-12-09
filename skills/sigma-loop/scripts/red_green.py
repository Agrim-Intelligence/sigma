"""Planned pytest red-before-green proof (#267), separate from legacy advisory witnesses.

One explicit collection and test run per verify. No pytest plugin dependency. Only assertion
failures attributed by pytest's per-node summary qualify. Whole test-file bytes bind red to green;
external fixtures/helpers are not part of that identity. Local evidence is not tamper-proof.

#2084: a bullet `runner: path > suite > test` names a runner configured at `tests.runners.<runner>`. Green is exit 0;
red is a nonzero exit (and, when the runner sets `red_pattern`, a match in the output tail). Not measured against a
real vitest: the tests use a shell stub.
"""
import collections
import hashlib
import importlib.util
import json
import math
import os
import pathlib
import re
import shlex
import subprocess
import sys
import time


def _witness():
    spec = importlib.util.spec_from_file_location('witness', pathlib.Path(__file__).with_name('witness.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PROVENANCE = 'planned-pytest-v1'
RUNNER_PROVENANCE = 'planned-runner-v1'            # #2084: red confirmed by the runner's `red_pattern`
RUNNER_EXIT_PROVENANCE = 'planned-runner-exit-v1'  # #2084: red from a nonzero exit alone (weaker, kind 'other')
#: Every (provenance, kind) pair that is a red; the kind rides with the provenance so a weak row cannot pass as a strong one.
RED_PAIRS = frozenset(((PROVENANCE, 'assertion'), (RUNNER_PROVENANCE, 'assertion'), (RUNNER_EXIT_PROVENANCE, 'other')))
RUNNER_OUTPUT_CHARS = 200000                       # the red pattern sees only this much of the output's tail
DEFAULT_RUNNER_TIMEOUT = 3600                      # a chosen bound, not a measured one; loop passes the config's
MAX_SELECTORS = 25  # protocol scope ceiling, matching flake_check.MAX_SCOPED_FILES
WIDE_COLUMNS = '4000'


_BOUNDED = _RUNNER_ID = None


def _bounded():
    global _BOUNDED
    if _BOUNDED is None:
        spec = importlib.util.spec_from_file_location('bounded_run', pathlib.Path(__file__).with_name('bounded_run.py'))
        _BOUNDED = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_BOUNDED)
    return _BOUNDED


Runner = collections.namedtuple('Runner', 'runner file name')


def _rejected(message, kind=None):
    """#2116: a plain ValueError (callers and tests print its type) carrying `kind` for the two cases `--land` can take an
    exception for: 'no-selectors' (nothing planned) and 'unconfigured-runner' (a runner bullet whose runner has no
    config). Any other rejection has no kind: a malformed section is a plan defect, not a missing runner."""
    error = ValueError(message)
    error.kind = kind
    return error


def parse_runner(node):
    """#2084: Runner(runner, file, name) for a runner node id `runner: file > suite > test`, else None. `file` is the
    text before the FIRST ` > `; `name` is everything after it (suite titles may hold `>`), empty for the whole file.
    The pattern lives in witness.RUNNER_ID, defined once so the witness and this module cannot disagree."""
    global _RUNNER_ID
    if _RUNNER_ID is None:
        _RUNNER_ID = _witness().RUNNER_ID
    match = _RUNNER_ID.match(node) if isinstance(node, str) else None
    if not match:
        return None
    file, _, name = match[2].partition(' > ')
    return Runner(match[1], file, name)


def digest(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


_NONE = re.compile(r'none: (\S.*)')
#: #2349: a `## Tests` bullet, optionally ending ` pin: <reason>` (a regression pin that is green on the base).
_BULLET = re.compile(r'\s*- `([^`]+)`(?: pin: (\S.*?))?\s*')
#: #1970: `.sdlc/features/` is the unit registry, which #1941 puts in every unit goal's own commit; it is Sigma's
#: membership record, not code, so a docs-only goal inside a unit is still docs-only.
_DOC_DIRS = ('docs/', '.sdlc/plans/', '.sdlc/research/', '.sdlc/acceptance/', '.sdlc/features/')
_DOC_SUFFIXES = ('.md', '.txt', '.png', '.svg')


def none_reason(plan):
    """#1942: the reason of a `## Tests` section that is exactly one `none: <reason>` line, else None."""
    if plan is None:
        return None
    body, active = [], False
    for line in pathlib.Path(plan).read_text().splitlines():
        if line.strip() == '## Tests':
            if active or body:
                return None
            active = True
            continue
        if line.startswith('## '):
            active = False
        if active and line.strip():
            body.append(line.strip())
    match = _NONE.fullmatch(body[0]) if len(body) == 1 else None
    return match[1].strip() if match else None


def docs_only(paths):
    """#1942: True when every changed path is documentation (never an empty list, never a `..` path)."""
    paths = [p.strip() for p in paths if p.strip()]
    return bool(paths) and all(
        '..' not in pathlib.PurePosixPath(p).parts
        and (p.startswith(_DOC_DIRS) or p.endswith(_DOC_SUFFIXES)) for p in paths)


_PLACEHOLDER = re.compile(r'\{\{|\}\}|\{(\w+)\}')
_SENTINEL = {'file': '\ue000', 'name': '\ue001'}
_FLAG_EQUALS = re.compile('--[A-Za-z0-9][\\w-]*=[\ue000\ue001]')
_REDIRECT = re.compile(r'[0-9&]*[<>]+&?')
#: Words after which the next word is itself run as a command or script text.
_WRAPPERS = frozenset(('eval', 'exec', 'command', 'builtin', 'env', 'nohup', 'time', 'xargs', 'sudo', 'nice', 'source', '.'))
_SHELLS = frozenset(('sh', 'bash', 'zsh', 'dash', 'ksh'))
#: A shell shipped with `-c <script>`: `-c` or any short-option cluster holding `c` (`-lc`, `-ec`).
_SHELL_C = re.compile(r'-[A-Za-z]*c[A-Za-z]*')
#: An interpreter's eval flag: its next word is program text. Only the common interpreters; a template author who
#: reaches another one with a placeholder owns that (documented in docs/configuration.md).
_INTERPRETERS = re.compile(r'(python[0-9.]*|node|nodejs|perl|ruby|php|bun|deno)')
_EVAL_FLAG = re.compile(r'-[A-Za-z]*[cepE][A-Za-z]*|--eval|--print|--command')
_CONTROL = frozenset((';', '&&', '||', '|', '&', '(', ')', '!'))


def _unsafe_runner_file(file):
    return (not file or file.startswith(('/', '-')) or any(p in ('', '.', '..') for p in file.split('/'))
            or '\\' in file or '\x00' in file or any(c.isspace() for c in file) or any(c in file for c in ';|&'))


def render_command(template, file, name, runner='<name>'):
    """#2084: the shell command a runner bullet runs. PURE: it spawns nothing and raises ValueError naming
    `tests.runners.<runner>`. An ALLOWLIST on the template, checked before any value is substituted (a quote-state
    machine is unsound against `$( "..." )`, `$'..'`, a backslash before a placeholder and heredocs):
    a template that uses {file}/{name} may hold none of ' " ` $ \\ or <<; every token holding a placeholder must BE
    the placeholder or a `--flag=` plus it; a placeholder may not be a command word, follow a wrapper (`eval`, `env`,
    ...), `sh -c` or a redirection. `{{`/`}}` are literal braces, undone on the TEMPLATE only. Then each value is
    `shlex.quote`d; one beginning with `-`, or holding a newline or NUL, is refused."""
    key = 'tests.runners.' + runner
    pieces, pos = [], 0                                     # ('lit', text) | ('ph', 'file'|'name')
    for found in _PLACEHOLDER.finditer(template):
        pieces.append(('lit', template[pos:found.start()]))
        if found[1] is None:
            pieces.append(('lit', found[0][0]))
        elif found[1] in _SENTINEL:
            pieces.append(('ph', found[1]))
        else:
            raise ValueError('%s: unknown placeholder {%s}; only {file} and {name} (write {{ and }} for literal braces)'
                             % (key, found[1]))
        pos = found.end()
    pieces.append(('lit', template[pos:]))
    if any(c in template for c in _SENTINEL.values()):
        raise ValueError('%s: the template holds a reserved character' % key)
    values = {'file': file, 'name': name}
    for label, value in values.items():
        if not isinstance(value, str) or '\n' in value or '\r' in value or '\x00' in value:
            raise ValueError('%s: {%s} may not contain a newline or NUL' % (key, label))
        if value.startswith('-'):
            raise ValueError("%s: {%s} may not start with '-' (it would read as an option)" % (key, label))
    if not file:
        raise ValueError('%s: {file} may not be empty' % key)
    if any(kind == 'ph' for kind, _ in pieces):
        literal = ''.join(text for kind, text in pieces if kind == 'lit')
        if any(c in literal for c in ('\'', '"', '`', '$', '\\', '\n', '\r')) or '<<' in literal:
            raise ValueError('%s: a template that uses {file}/{name} may not contain \' " ` $ \\ a newline or <<; write the '
                             'placeholder bare, Sigma quotes it (put quotes, $VAR and heredocs in a script the '
                             'template calls)' % key)
        skeleton = ''.join(text if kind == 'lit' else _SENTINEL[text] for kind, text in pieces)
        try:
            tokens = shlex.split(skeleton)
        except ValueError as exc:
            raise ValueError('%s: the template does not parse: %s' % (key, exc)) from None
        previous, command_word, at_command, plain_args = None, None, True, 0
        for token in tokens:
            if any(c in token for c in _SENTINEL.values()):
                if token not in _SENTINEL.values() and not _FLAG_EQUALS.fullmatch(token):
                    raise ValueError('%s: a placeholder must be a whole word or follow `--flag=`: %s'
                                     % (key, token.replace(_SENTINEL['file'], '{file}').replace(_SENTINEL['name'], '{name}')))
                shell = command_word in _SHELLS
                if (at_command or previous in _WRAPPERS
                        or (shell and (plain_args == 0 or (previous is not None and _SHELL_C.fullmatch(previous))))
                        or (_INTERPRETERS.fullmatch(command_word or '') and previous is not None
                            and _EVAL_FLAG.fullmatch(previous))
                        or (previous is not None and _REDIRECT.fullmatch(previous))):
                    raise ValueError('%s: a placeholder may not be a command word, follow a wrapper such as eval or '
                                     'an eval flag (sh -lc, python -c, node -e), be the first argument of a bare '
                                     'shell (sh {name}), or be a redirection target' % key)
            if token in _CONTROL:
                at_command, command_word, plain_args = True, None, 0
            elif at_command:
                command_word, at_command, plain_args = os.path.basename(token), False, 0
            elif not token.startswith('-'):
                plain_args += 1
            previous = token
    return ''.join(text if kind == 'lit' else shlex.quote(values[text]) for kind, text in pieces)


def has_runner_bullets(plan):
    """True when ``plan``'s `## Tests` holds a runner-named bullet. Total: an unreadable plan has none."""
    try:
        active = False
        for line in pathlib.Path(plan).read_text().splitlines():
            if line.strip() == '## Tests':
                active = True
            elif line.startswith('## '):
                active = False
            found = _BULLET.fullmatch(line) if active else None
            if found and parse_runner(found[1]):
                return True
    except (OSError, ValueError, TypeError):
        pass
    return False


def selectors(plan, runners=None):
    """Canonical ## Tests entries are backticked pytest file/node selectors, one per bullet, or (#2084) a runner
    bullet `runner: path > suite > test` whose runner is configured in `runners` ({name: {command, red_pattern}})."""
    if plan is None:
        raise ValueError('plan has no ## Tests section')
    active, found, result, pinned = False, False, [], []
    plain = []
    for line in pathlib.Path(plan).read_text().splitlines():
        if line.strip() == '## Tests':
            if found:
                raise ValueError('duplicate ## Tests section')
            active = found = True
            continue
        if line.startswith('## '):
            active = False
        if not active or not line.strip():
            continue
        match = _BULLET.fullmatch(line)
        if not match:
            raise ValueError('## Tests requires one backticked pytest selector per bullet')
        selector = match[1]
        if match[2]:
            pinned.append(selector)
        else:
            plain.append(selector)
        runner = parse_runner(selector)
        if runner:
            spec = (runners or {}).get(runner.runner)
            if spec is None:
                raise _rejected("unknown test runner '%s': configure tests.runners.%s in .sdlc/config.json"
                                % (runner.runner, runner.runner), 'unconfigured-runner')
            if _unsafe_runner_file(runner.file):
                raise ValueError('unsafe runner file: ' + runner.file)
            if '\x00' in runner.name or '`' in runner.name:
                raise ValueError('unsafe runner test name: ' + runner.name)
            render_command(spec['command'], runner.file, runner.name, runner.runner)     # a bad template fails at red
            if selector not in result:
                result.append(selector)
            continue
        file = selector.split('::')[0]
        parts = pathlib.PurePosixPath(file).parts
        if (not file.endswith('.py') or not parts or file.startswith(('/', '-'))
                or any(p in ('.', '..') for p in parts) or '\\' in selector
                or any(c.isspace() for c in selector) or any(c in selector for c in ';|&')):
            raise ValueError('unsafe pytest selector: ' + selector)
        if selector not in result:
            result.append(selector)
    if not result or len(result) > MAX_SELECTORS:
        message = '## Tests requires 1–25 pytest selectors; use --no-tests, or the line `none: <reason>` for a docs-only change'
        raise _rejected(message, 'no-selectors' if not result else None)
    for twice in pinned:                                 # #2376: the pin used to win silently
        if twice in plain:
            raise _rejected('`%s` is listed plain and as a pin: keep one (a pin owes no red, a plain bullet does)' % twice, 'plain-and-pin')
    for pin in pinned:                                   # a pin must not exempt a bullet that is not itself a pin
        if any(s != pin and s not in pinned and _selected(s, [pin]) for s in result):
            raise _rejected('a pin covers another ## Tests bullet that is not a pin (`%s`): pin the exact test, so '
                            'no unpinned bullet loses its red' % pin, 'pin-overlap')
    if all(s in pinned for s in result):
        raise _rejected('## Tests holds only pins: a goal needs at least one test that goes red first (a pin owes none); '
                        'if the whole change is a regression pin use `work.py pr --no-tests <reason>`', 'only-pins')
    return result


def pins(plan):
    """#2349: {selector: reason} for the `## Tests` bullets marked ``pin: <reason>``. Total: an unreadable plan has none.
    A pin is a test that is already green on the base, so it owes no assertion red; it is still run and held to green."""
    result, active = {}, False
    try:
        for line in pathlib.Path(plan).read_text().splitlines():
            if line.strip() == '## Tests':
                active = True
            elif line.startswith('## '):
                active = False
            found = _BULLET.fullmatch(line) if active else None
            if found and found[2]:
                result[found[1]] = found[2]
    except (OSError, ValueError, TypeError):
        pass
    return result


def tests_section_error(plan, runners=None):
    """#2116: '' when `plan`'s `## Tests` is one `work.py pr` can use (selectors, runner bullets, or the docs-only
    `none: <reason>` line), else the parser's own message. This is the parser `pr()` and `loop.py red` run, not a
    copy of it, so Plan and Plan-Review can never accept what the PR step rejects."""
    try:
        if none_reason(plan):
            return ''
        selectors(plan, runners)
        return ''
    except (OSError, ValueError) as exc:
        return str(exc)


def unrecordable_case(plan, runners, runner_trusted):
    """#2116: `(case, detail)` when no runner in this container can record red for `plan`, else None. Cases:
    'no-selectors' (nothing is planned), 'unconfigured-runner' (a runner bullet with no `tests.runners` entry) and
    'runner-untrusted' (runner bullets, but only the git-local grant runs a runner command and `runner_trusted` is
    False). A malformed section (a `none:` line is one: it is not a bullet) and a plain pytest plan are never a case:
    their red is recordable or their defect is the plan's."""
    try:
        if plan is None:
            return None
        selectors(plan, runners)
    except ValueError as exc:
        kind = getattr(exc, 'kind', None)
        return (kind, str(exc)) if kind else None
    except OSError:
        return None
    if has_runner_bullets(plan) and not runner_trusted:
        return ('runner-untrusted', 'the plan names a test runner and the active trust (the environment approval) does '
                'not cover runner commands; only the git-local grant does')
    return None


def node_file(node):
    """#2313: the test file a node id or selector names (a runner id's file; a pytest id's text before `::`/`[`)."""
    runner = parse_runner(node)
    return runner.file if runner else str(node).split('::')[0].split('[')[0]


OLD, NEW, UNKNOWN = 'old', 'new', 'unknown'


def _bindings(tree):
    """{name: [node]} for every top-level binding of a module, plus `Class.method` for each class body."""
    import ast
    out = {}

    def add(key, node):
        out.setdefault(key, []).append(node)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            add(node.name, node)
            if isinstance(node, ast.ClassDef):
                for sub in node.body:
                    if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        add(node.name + '.' + sub.name, sub)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                add((alias.asname or alias.name).split('.')[0], node)
        elif not isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Expr, ast.Pass)):
            for sub in ast.walk(node):        # a def under try/if/with/for: bound, and never judged plain by position
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    add(sub.name, sub)
                    add(sub.name, sub)        # twice on purpose: a conditional binding is never `old`
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            for target in ast.walk(node):
                if isinstance(target, ast.Name) and isinstance(target.ctx, ast.Store):
                    add(target.id, node)
    return out


def _mark_only(node):
    """True when every decorator of `node` is a `pytest.mark.<name>`, which marks that one function and no other."""
    import ast
    return all(ast.unparse(d.func if isinstance(d, ast.Call) else d).startswith('pytest.mark.')
               for d in node.decorator_list)


def _skeleton(tree, ignore=()):
    """The module's test-defining structure as text: its whole AST with the BODIES of `test*` functions (module level
    or anywhere inside a class or compound statement) removed. Decorators, signatures, bases, class bodies, compound
    statements, assignments, calls and every other function (which may generate tests) are all kept. `ignore` drops
    those top-level statements."""
    import ast
    import copy
    module = copy.deepcopy(ast.Module(body=[n for n in tree.body if n not in ignore], type_ignores=[]))
    for node in ast.walk(module):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith('test'):
            node.body = []
    return ast.dump(module)


def _harmless_additions(base, cur):
    """Top-level statements of `cur` that, newly added, do not change how an EXISTING test is collected or
    parametrised: a plain `import x`, and a function that is no `pytest_*` hook and carries at most `pytest.mark.*`
    decorators. Each name must be unbound on the base."""
    import ast
    before, out = _bindings(base), []
    for node in cur.body:
        if isinstance(node, ast.Import):
            names = [(a.asname or a.name).split('.')[0] for a in node.names]
        elif (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
              and not node.name.startswith('pytest_') and _mark_only(node)):
            names = [node.name]
        else:
            continue
        if all(n not in before for n in names):
            out.append(node)
    return out


def _parametrize_values(dec):
    """The `argvalues` expressions of a `pytest.mark.parametrize(...)` call: the second positional argument and the
    `argvalues=` keyword. None when a starred argument or a `**` mapping hides them (#2346)."""
    import ast
    if any(isinstance(a, ast.Starred) for a in dec.args) or any(k.arg is None for k in dec.keywords):
        return None
    return dec.args[1:2] + [k.value for k in dec.keywords if k.arg == 'argvalues']


def _unchanged_old(tree, rest):
    """For a file whose text did not change: True when `rest` (`test`, `test[id]`, `Class`, `Class::method`) is
    defined in it and nothing cheap to see lets another file decide what it collects: no base class, no decorator but
    `pytest.mark.*` whose `parametrize` values are literals (or a once-assigned literal module name), no
    `pytestmark` and no `pytest_generate_tests`."""
    import ast
    names = _bindings(tree)
    if 'pytestmark' in names or 'pytest_generate_tests' in names:
        return False

    def literal(value):
        if isinstance(value, ast.Name):
            bound = names.get(value.id, [])
            if len(bound) != 1 or not isinstance(bound[0], ast.Assign):
                return False
            value = bound[0].value
        try:
            ast.literal_eval(value)
            return True
        except ValueError:
            return False

    parts = rest.split('[')[0].split('::')
    chain = [names.get('.'.join(parts[:i + 1]), []) for i in range(len(parts))]
    if any(len(bound) != 1 for bound in chain):
        return False
    for node in (bound[0] for bound in chain):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) or not _mark_only(node):
            return False
        if isinstance(node, ast.ClassDef) and (node.bases or node.keywords):
            return False
        for dec in node.decorator_list:
            if isinstance(dec, ast.Call) and ast.unparse(dec.func) == 'pytest.mark.parametrize':
                values = _parametrize_values(dec)
                if values is None or not all(literal(v) for v in values):
                    return False
    return True


def node_judge(read_base, read_cur):
    """#2333: a judge `node -> 'old' | 'new' | 'unknown'` of whether a planned pytest node EXISTED on the base.

    `read_base(file)` is the file's text on the base, `read_cur(file)` its text now. FAIL CLOSED: `old` only when the
    test-defining structure (`_skeleton`) is provably unchanged. A bare file selector needs it identical (only test
    bodies edited); it is `new` when the file gained a name. A `file::test_name` is `old` when the base had exactly one
    undecorated top-level function of that name and, apart from newly added plain imports and functions
    (`_harmless_additions`), the structure is identical; a name the base never bound is `new`, a rename included. A
    rewritten body of an existing test is still `old`. In a file whose text is unchanged, class, decorated and
    parametrised nodes are `old` too where `_unchanged_old` can tell. Everything else -- an imported, inherited or
    twice-defined name, a runner node, an unreadable or unparsable file -- is `unknown`, and `unknown` owes a red. The
    judge never raises."""
    import ast
    cache, texts = {}, {}

    def parsed(reader, file):
        key = (reader is read_base, file)
        if key not in cache:
            try:
                text = reader(file)
                texts[key] = text
                cache[key] = ast.parse(text) if isinstance(text, str) else None
            except Exception:                                  # noqa: BLE001 - unreadable -> unknown
                cache[key] = None
        return cache[key]

    def judge(node):
        try:
            node = str(node)
            if parse_runner(node):
                return UNKNOWN
            file, sep, rest = node.partition('::')
            if not file.endswith('.py') or '[' in file:
                return UNKNOWN
            base, cur = parsed(read_base, file), parsed(read_cur, file)
            if base is None or cur is None:
                return UNKNOWN
            names = _bindings(base)
            # `git show` output arrives without its final newline
            same_text = texts[(True, file)].rstrip('\n') == texts[(False, file)].rstrip('\n')
            if sep and same_text and _unchanged_old(cur, rest):
                return OLD
            if not sep:
                if set(_bindings(cur)) - set(names):
                    return NEW
                return OLD if _skeleton(base) == _skeleton(cur) else UNKNOWN
            if '::' in rest or '[' in rest or not rest:
                return UNKNOWN
            if rest not in names:
                return NEW                                     # the base never bound this name
            bound = names[rest]
            plain = (len(bound) == 1 and isinstance(bound[0], (ast.FunctionDef, ast.AsyncFunctionDef))
                     and not bound[0].decorator_list)
            same = _skeleton(base) == _skeleton(cur, _harmless_additions(base, cur))
            return OLD if plain and same else UNKNOWN
        except Exception:                                      # noqa: BLE001 - never a pass by accident
            return UNKNOWN
    return judge


def required_red(items, new_files, judge=None, pins=()):
    """#2313/#2333: (required, existing) split of node ids or selectors by whether THIS GOAL added them.

    A node owes a red unless it existed on the base: a node in a file the goal added is required, and so is every
    node `judge` does not call `old` (no judge, or one that cannot tell, means required). Only a test that was already
    there can never go assertion-red first, so only those are held to green. FAIL CLOSED: `new_files` of None (the
    diff could not be read), or no item known to be new, makes EVERY item required, exactly as before -- the
    relaxation applies only when there is at least one new test to hold the gate on.

    #2349: an item a plan `pins` entry selects owes no red and is in neither list; it is removed BEFORE the split, so a
    pin can never be the new test that anchors the relaxation for the others."""
    pins = list(pins)
    items = [i for i in items if not _selected(i, pins)]
    if new_files is None:
        return items, []
    verdicts = [OLD if node_file(i) not in new_files and judge is not None and judge(i) == OLD
                else NEW if node_file(i) in new_files or (judge is not None and judge(i) == NEW) else UNKNOWN
                for i in items]
    if NEW not in verdicts:                                     # nothing anchors the relaxation: all owe a red
        return items, []
    return ([i for i, v in zip(items, verdicts) if v != OLD], [i for i, v in zip(items, verdicts) if v == OLD])


def shorten(nodes, scope):
    """#2349: collapse the parametrize cases of ONE test for a message: `tests/t.py::test_x (3 cases)` instead of three
    collected ids carrying their full text. Only the `[...]` suffix is dropped, never a distinct test: a plan selector
    that names a whole file or class still has each of its tests named, so a refusal says WHICH node is unrecorded.
    A node no plan selector covers keeps its own id."""
    out, seen = [], {}
    for node in nodes:
        if not any(_selected(node, [s]) for s in scope) or '[' not in node:
            out.append(node)
            continue
        base = node.split('[', 1)[0]
        if base not in seen:
            seen[base] = 0
            out.append(base)
        seen[base] += 1
    return [o if o not in seen else '%s (%d case%s)' % (o, seen[o], '' if seen[o] == 1 else 's') for o in out]


def classification_line(items, new_files, judge=None, pins=None, scope=None):
    """The one line that says which planned nodes are held to red and which only to green (#2313, #2333).
    #2349: `pins` ({selector: reason}) are named with their reason; `scope` shortens ids to plan selectors."""
    pins = pins or {}
    required, existing = required_red(items, new_files, judge, pins)
    show = (lambda xs: shorten(xs, scope)) if scope else list
    line = 'red required (added by this goal, or not judged): %s; green only (already existed): %s' % (
        ', '.join(show(required)) or 'none', ', '.join(show(existing)) or 'none')
    if pins:
        line += '; pinned, owe no red (reason recorded in the plan): ' + '; '.join(
            '%s -- %s' % (s, r) for s, r in pins.items())
    return line


def planned_without_red(sdlc_dir, goal, plan, new_files=None, judge=None):
    """#2116: the planned pytest selectors that have no red row in the goal's witness journal -- the gap Review may
    not start with. [] when every one has a row, and when nothing applies: no plan, or a section `selectors(plan)` (no
    runners granted) rejects -- `none:`, a runner bullet (its red depends on the trust, which `unrecordable_case`
    judges) or a malformed one (Plan-Review's). A selector is satisfied by any red row for a node it selects, so a file selector needs one node."""
    try:
        if plan is None:
            return []
        scope = selectors(plan)
    except (OSError, ValueError):
        return []
    reds = [row.get('test') for row in _witness().witnesses(sdlc_dir, goal)
            if (row.get('provenance'), row.get('kind')) in RED_PAIRS]
    required = required_red(scope, new_files, judge, pins(plan))[0]    # #2313/#2333/#2349: only tests that can go red first owe one
    return [s for s in required if not any(isinstance(t, str) and _selected(t, [s]) for t in reds)]


def _run(root, argv):
    # Piped pytest sizes its -rA summary from COLUMNS (80 if unset) and drops the ' - reason' of a
    # longer line (#414); an inherited narrow value is overridden on purpose.
    return subprocess.run(argv, cwd=root, capture_output=True, text=True,
                          env={**os.environ, 'COLUMNS': WIDE_COLUMNS})


def _selected(node, scope):
    return any(node == s or node.startswith(s + '::') or node.startswith(s + '[') for s in scope)


def collect(root, scope, run=None, python='python3'):
    run = run or _run
    runner_nodes = [s for s in scope if parse_runner(s)]            # #2084: a runner node is its own id
    scope = [s for s in scope if not parse_runner(s)]
    if not scope:
        return sorted(set(runner_nodes))
    proc = run(root, [python, '-m', 'pytest', '--collect-only', '-q', '--color=no',
                      '--rootdir=' + str(root), *scope])
    nodes = [line.strip() for line in proc.stdout.splitlines() if '::' in line]
    if proc.returncode or not nodes or any(not _selected(n, scope) for n in nodes):
        raise ValueError('planned pytest collection failed or returned unexpected node ids')
    if any(not any(_selected(n, [s]) for n in nodes) for s in scope):
        raise ValueError('a planned selector collected no tests')
    return sorted(set(nodes) | set(runner_nodes))


def _hashes(root, nodes):
    root = pathlib.Path(root).resolve()
    result, cache = {}, {}
    for node in nodes:
        runner = parse_runner(node)
        file = (root / (runner.file if runner else node.split('::')[0])).resolve()
        if not file.is_relative_to(root):
            raise ValueError('planned test escapes the repository')
        if file not in cache:
            cache[file] = digest(file)
        result[node] = cache[file]
    return result


def _split_traceback_assertions(output, failed):
    """Return uniquely attributable assertion failures from pytest's report blocks.

    Pytest 7--9 prints bare ``FAILED <node>`` lines in its short summary, while
    the assertion type lives in the preceding traceback.  The summary still
    supplies the authoritative failing node; this only joins it to a report
    block when its file and unparameterized function name select exactly one
    such node.  Ambiguous parameterized reports fail closed.
    """
    reports = re.split(r"^=+ short test summary info =+\s*$", output, flags=re.M)[0]
    # Captured test stdout/stderr shares pytest's report stream.  It is
    # untrusted test-controlled text, so do not parse any split traceback
    # attribution from a run that contains it. Refusing a noisy real assertion
    # is safer than crediting a forged one.
    if re.search(r"^-+ Captured (?:stdout|stderr|log) .*-+$", reports, re.M):
        return set()
    assertions = set()
    for block in re.split(r"(?m)^_{3,}.*_{3,}\s*$", reports):
        if not re.search(r"^E\s+(?:AssertionError\b|assert\b)", block, re.M):
            continue
        locations = re.findall(r"^(?P<file>[^:\n]+\.py):\d+: in (?P<name>[^\s]+)",
                               block, re.M)
        for report_file, report_name in locations:
            report_file = report_file.lstrip("./")
            candidates = {
                node for node in failed
                if (node.split("::", 1)[0] == report_file
                    or report_file.endswith("/" + node.split("::", 1)[0]))
                and node.rsplit("::", 1)[-1].split("[", 1)[0] == report_name
            }
            if len(candidates) == 1:
                assertions.update(candidates)
    return assertions


def _exec_runner(command, cwd, seconds):
    """Default seam for a runner command: -> (status, exit, output). bounded_run's ring-buffered, process-group
    TERM-then-KILL run; where process groups do not exist it REFUSES (status 'refused'), never runs unbounded."""
    bounded = _bounded()
    done = bounded.run_group(command, cwd, min(seconds, bounded.MAX_SECONDS), shell=True,
                             env=bounded.unattended_env({**os.environ, 'COLUMNS': WIDE_COLUMNS}), merge=True,
                             tail_bytes=RUNNER_OUTPUT_CHARS)
    return done.outcome, done.code, (done.out or '') + (('\n' + done.detail) if done.detail else '')


def _sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def runner_command(node, runners):
    """-> (command, red_pattern or None) for runner node `node`, rendered from the CURRENT config."""
    found = parse_runner(node)
    spec = (runners or {}).get(found.runner)
    if spec is None:
        raise ValueError("unknown test runner '%s': configure tests.runners.%s in .sdlc/config.json"
                         % (found.runner, found.runner))
    return render_command(spec['command'], found.file, found.name, found.runner), spec.get('red_pattern')


def _run_runners(root, nodes, runners, timeout, exec_runner):
    """Run each runner node under ONE shared deadline. -> {node: {...}} plus the `reds` to record. Nothing here
    writes. A nonzero exit is a candidate red unless it is 126/127 (not executable / not found), negative (a
    signal), or the run ended in a timeout/stop/refusal/error: a harness failure is not a red."""
    exec_runner = exec_runner or _exec_runner
    deadline = time.monotonic() + (timeout if timeout else DEFAULT_RUNNER_TIMEOUT)
    patterns = {}
    for node in nodes:
        pattern = runner_command(node, runners)[1]
        try:
            patterns[node] = re.compile(pattern) if pattern else None
        except re.error as exc:
            raise ValueError('tests.runners.%s.red_pattern is not a valid regular expression: %s'
                             % (parse_runner(node).runner, exc)) from None
    results = {}
    for node in nodes:
        command, pattern = runner_command(node, runners)
        entry = {'exit': None, 'red': None, 'status': 'not-run', 'command_sha256': _sha(command),
                 'pattern_sha256': _sha(pattern or '')}
        results[node] = entry
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            continue                                        # the shared deadline is spent: later runners do not start
        status, code, output = exec_runner(command, root, remaining)
        entry.update(status=status, exit=code if isinstance(code, int) and not isinstance(code, bool) else None)
        if status not in ('ok', 'failed') or entry['exit'] is None or entry['exit'] < 0 or entry['exit'] in (126, 127):
            continue
        if entry['exit'] > 0:
            tail = (output or '')[-RUNNER_OUTPUT_CHARS:]
            if patterns[node] is None:
                entry['red'] = 'exit'
            elif patterns[node].search(tail):
                entry['red'] = 'pattern'
    return results


#: #1764: a skip reason that names the machine, not the test: a platform, or a tool/module the host lacks.
PLATFORM_SKIP = re.compile(
    r'(platform|linux|darwin|macos|mac os|windows|win32|posix|\bwsl\b|not supported on|only (?:on|runs on|for)|'
    r'not installed|not found|no module named|could not import|importorskip|missing (?:cli|binary|tool|command|executable)|'
    r'requires? (?:the )?[\w.+-]+ (?:cli|binary|tool|command|executable)|\bcli\b.*(?:unavailable|missing))', re.I)


def _skip_signature(text, node):
    """What could make `node` skip, as comparable text: the whole module's AST (comments and layout drop out) with
    only the bodies of OTHER `test*` functions that never mention `skip` emptied -- except (#2413) one the node calls by
    name and one that declares `global`, whose bodies stay. So the node's own source, every
    fixture, `setup_*`/`teardown_*`, decorator, class, import and module-level statement stays in the comparison, and
    so does the body of any test that mentions `skip`. Raises on text that does not parse."""
    import ast
    tree = ast.parse(text)
    lines = text.splitlines()
    name = node.partition('::')[2].partition('[')[0].rpartition('::')[2]
    funcs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    called = set()                                              # names the judged node calls (#2413): kept, not emptied
    for f in funcs:
        if f.name == name:
            for c in ast.walk(f):
                if isinstance(c, ast.Call):
                    called.add(c.func.id if isinstance(c.func, ast.Name) else getattr(c.func, 'attr', None))
    for n in funcs:
        if (n.name.startswith('test') and n.name != name and n.name not in called
                and not any(isinstance(g, ast.Global) for g in ast.walk(n))      # #2413: it writes a module global
                and 'skip' not in '\n'.join(lines[n.lineno - 1:n.end_lineno]).lower()):
            n.body = []
    return ast.dump(tree)


def skip_added_judge(read_base, read_cur):
    """#1764: a judge `node -> bool`: True when the goal may have ADDED or changed a skip for the node. FAIL CLOSED:
    False only when the node's skip signature (`_skip_signature`: the whole module but for the bodies of other tests
    that never mention `skip`) is identical on the base and now, and so is every `conftest.py` on the way up
    from the file (both absent counts as identical). A moved, reworded or newly applied skip, a rewritten test body,
    a runner node or other non-`.py` id, an unreadable or unparsable file, or any error is True. Never raises.

    NOT SEEN (documented, #2413; same family as an imported helper, a base class in another file and `pytest.ini`):
    a `test*` function that never mentions `skip`, is not called by the node by name, and declares no `global` but
    still changes state a skip gate reads (e.g. `sys.modules[__name__].FLAG = ...`, or a call made through an alias,
    a callback or a fixture), and an obfuscated skip (`getattr(pytest, 'sk'+'ip')`) in such a function."""
    def text(reader, path):
        try:
            got = reader(path)
        except Exception:                                      # noqa: BLE001 - a missing file reads as absent
            return None
        return got if isinstance(got, str) else None

    def judge(node):
        try:
            node = str(node)
            file = node.partition('::')[0]
            if not file.endswith('.py'):                        # a runner node or any non-pytest id
                return True
            base, cur = text(read_base, file), text(read_cur, file)
            if base is None or cur is None:
                return True
            if _skip_signature(base, node) != _skip_signature(cur, node):
                return True
            here = pathlib.PurePosixPath(file).parent
            for folder in [here, *here.parents]:
                conftest = str(folder / 'conftest.py')
                if text(read_base, conftest) != text(read_cur, conftest):
                    return True
            return False
        except Exception:                                      # noqa: BLE001 - never a pass by accident
            return True
    return judge


def _platform_skips(stdout, hashes):
    """{node: reason} for the planned nodes pytest's `-v` result lines report SKIPPED with a platform/tool reason."""
    out = {}
    for line in stdout.splitlines():
        if re.match(r'^=+ (?!test session starts).* =+$', line):       # captured test output only appears in sections after the progress lines
            break
        node, sep, rest = line.partition(' SKIPPED')
        node = node.strip()
        if sep and node in hashes:
            reason = rest.strip()
            if reason.startswith('(') and ')' in reason:
                out[node] = reason[1:reason.rindex(')')]
    return {n: r for n, r in out.items() if PLATFORM_SKIP.search(r)}


def observe(sdlc_dir, goal, root, plan, run=None, runners=None, timeout=None, exec_runner=None, python='python3',
            skip_added=None):
    """Return green proof or an explicit absence; write only attributed, stable assertion reds.

    #2084: `runners` ({name: {command, red_pattern}}) lets the plan name runner bullets. Pytest nodes run exactly as
    before through `run`; runner commands go through the separate `exec_runner(command, cwd, seconds) -> (status,
    exit, output)` seam under ONE deadline (`timeout` seconds in all), inside the SAME started/completed pair and
    file-hash snapshot bracket. Callers grant `runners` only under the git-local trust.

    #1764: the result names the `interpreter` that ran the tests. A pytest node SKIPPED for a platform or missing-tool
    reason is NEUTRAL (listed in `neutral_nodes`, neither pass nor fail) when `skip_added(node)` is False -- the goal
    did not add the skip. No judge, or a True one, keeps the old rule: a skip is not passing. If no planned test
    passed, nothing ran, so nothing is neutral."""
    run = run or _run
    try:
        plan_hash = digest(plan) if plan else None
        scope = selectors(plan, runners)
        # Snapshot before collection too: imports may edit tests or the plan.
        before_files = _hashes(root, scope)
        nodes = collect(root, scope, run, python)
        hashes = _hashes(root, nodes)
        if before_files != _hashes(root, scope) or plan_hash != digest(plan):
            raise ValueError('test or plan changed during collection')
        runner_nodes = [n for n in nodes if parse_runner(n)]
        pytest_nodes = [n for n in nodes if n not in runner_nodes]
        started = time.time()
        proc = run(root, [python, '-m', 'pytest', '-v', '-rA', '--tb=short', '--color=no',
                          '--rootdir=' + str(root), *pytest_nodes]) if pytest_nodes else None
        ran = _run_runners(root, runner_nodes, runners, timeout, exec_runner) if runner_nodes else {}
        completed = time.time()
        if hashes != _hashes(root, nodes) or plan_hash != digest(plan):
            raise ValueError('test or plan changed during observation')
        passed, assertion = set(), set()
        missing, neutral = [], {}
        if proc is not None:
            # Captured test output can itself contain FAILED/PASSED diagnostics. Only pytest's
            # final summary is authoritative; absent summaries earn no proof.
            summaries = re.split(r"^=+ short test summary info =+\s*$", proc.stdout, flags=re.M)
            summary = summaries[-1] if len(summaries) > 1 else ""
            failed = set()
            # An expected failure (XFAIL/XPASS) ran and behaved as declared, so it is accounted for; a
            # whole-file selector over a file with one used to fail every verify. SKIPPED proves nothing.
            accounted = set()
            for line in summary.splitlines():
                if line.startswith(('PASSED ', 'XFAIL ', 'XPASS ')):
                    kind, _, rest = line.partition(' ')
                    node = rest.partition(' - ')[0].strip() if kind != 'PASSED' else rest.strip()
                    if node in hashes:
                        (passed if kind == 'PASSED' else accounted).add(node)
                elif line.startswith('FAILED '):
                    node, sep, reason = line[len('FAILED '):].partition(' - ')
                    if node in hashes:
                        failed.add(node)
                        if sep and re.match(r'(AssertionError\b|assert\b)', reason):
                            assertion.add(node)
            assertion.update(_split_traceback_assertions(proc.stdout, failed))
            # Collection/interruption/internal/usage failures cannot create trustworthy red.
            if proc.returncode == 1:
                w = _witness()
                for node in sorted(assertion):
                    w.record(sdlc_dir, goal, node, 'assertion',
                             w.source_hash(w.test_source(node, root=root)),
                             detail='planned pytest assertion', provenance=PROVENANCE,
                             file_hash=hashes[node], observed_at=completed)
            if skip_added is not None and (passed or accounted):
                neutral = {n: r for n, r in _platform_skips(proc.stdout, hashes).items()
                           if n in pytest_nodes and not skip_added(n)}
            missing = sorted(set(pytest_nodes) - passed - accounted - set(neutral))
        exits = [proc.returncode] if proc is not None and proc.returncode else []
        errors = []
        if missing:
            errors.append('planned tests did not all pass: %d not PASSED/XFAIL (first: %s)' % (
                len(missing), ', '.join(missing[:3])))
        bad = []
        for node in runner_nodes:                           # in bullet order: the first nonzero is the aggregate exit
            entry = ran[node]
            if entry['exit'] == 0 and entry['status'] == 'ok':
                continue
            bad.append(node)
            exits.append(entry['exit'] if isinstance(entry['exit'], int) and entry['exit'] > 0 else 1)
            errors.append('runner test did not pass: %s (status %s, exit %s%s)' % (
                node, entry['status'], entry['exit'], '' if entry['red'] else '; earned no red'))
        w = _witness() if runner_nodes else None
        for node in runner_nodes:
            entry = ran[node]
            if entry['red']:
                strong = entry['red'] == 'pattern'
                w.record(sdlc_dir, goal, node, 'assertion' if strong else 'other',
                         w.source_hash(w.test_source(node, root=root)),
                         detail='bound:%s:%s' % (entry['command_sha256'], entry['pattern_sha256']),
                         provenance=RUNNER_PROVENANCE if strong else RUNNER_EXIT_PROVENANCE,
                         file_hash=hashes[node], observed_at=completed)
        result = {'provenance': PROVENANCE, 'plan_sha256': plan_hash, 'selectors': scope,
                  'nodes': hashes, 'passed_nodes': sorted((passed | accounted if proc is not None else set())
                                       | {n for n in runner_nodes if n not in bad}),
                  'started_at': started, 'completed_at': completed,
                  'passed': (proc is None or (proc.returncode == 0 and not missing)) and not bad,
                  'exit': exits[0] if exits else 0,
                  'error': '; '.join(errors)}
        result['interpreter'] = python
        if neutral:
            result['neutral_nodes'] = sorted(neutral)
            result['neutral_reasons'] = {n: neutral[n] for n in sorted(neutral)}
        if runner_nodes:
            result['runners'] = ran
        return result
    except (OSError, ValueError, TypeError) as exc:
        return {'passed': False, 'error': str(exc)}


def _timestamp(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def _red_pairs(node):
    """The (provenance, kind) pairs that count as a red for `node`, checked as a PAIR so an exit-only row cannot pass
    as a pattern-confirmed one (#2084)."""
    if parse_runner(node):
        return {(RUNNER_PROVENANCE, 'assertion'), (RUNNER_EXIT_PROVENANCE, 'other')}
    return {(PROVENANCE, 'assertion')}


#: #2444: said where a refusal meets a red recorded on other bytes of the same file.
STALE_RED_HINT = (". A red binds to the test file's bytes (the whole file, not the test node), and the red on record "
                  "is for different bytes of the file than the one that now passes. This happens when the fix lives "
                  "in the same file as the new test: the file passes by construction once the fix is in. Put the "
                  "new test in its own file, record its red there, then make it pass")


def refusal(sdlc_dir, goal, root, plan, proof, runners=None, new_files=None, judge=None):
    """Fail closed; stream one goal's journal, retaining at most one eligible red per node.

    #2084: `runners` must be the CURRENT config's map. Each runner command is re-rendered from the current plan and
    config; the proof's `runners` hashes and the red row's `bound:` detail must both equal them, so editing a template
    or pattern after a red voids both."""
    restore_reason = ''
    try:
        restore_reason = _sibling('evidence_store').restore_noted(sdlc_dir, goal)[1]   # #2294: journal from the goal branch
    except Exception as exc:                                   # noqa: BLE001 - nothing restored -> judged as before
        restore_reason = str(exc)
    try:
        scope = selectors(plan, runners)
        if not isinstance(proof, dict) or proof.get('provenance') != PROVENANCE or proof.get('passed') is not True:
            return 'no observed green for planned tests'
        if proof.get('plan_sha256') != digest(plan) or proof.get('selectors') != scope:
            return 'plan changed since observed green'
        nodes = proof.get('nodes')
        if not isinstance(nodes, dict) or not nodes or any(not _selected(n, scope) for n in nodes):
            return 'invalid planned test identities'
        if any(not any(_selected(n, [s]) for n in nodes) for s in scope) or nodes != _hashes(root, nodes):
            return 'planned test files changed since observed green'
        bound = {}
        for node in nodes:
            if parse_runner(node):
                command, pattern = runner_command(node, runners)
                bound[node] = (_sha(command), _sha(pattern or ''))
                seen = (proof.get('runners') or {}).get(node)
                if not isinstance(seen, dict) or (seen.get('command_sha256'), seen.get('pattern_sha256')) != bound[node]:
                    return 'runner command changed since observed: ' + node
        started, completed = proof.get('started_at'), proof.get('completed_at')
        if not _timestamp(started) or not _timestamp(completed) or completed < started:
            return 'invalid observed green ordering'
        missing, rebound = set(required_red(nodes, new_files, judge, pins(plan))[0]), set()    # #2313/#2333: only added tests owe a red
        stale = set()                                  # #2444: a red row exists for the node, but on other file bytes
        try:
            with _witness().path(sdlc_dir, goal).open() as journal:
                for line in journal:
                    try:
                        row = json.loads(line)
                    except (ValueError, TypeError):
                        continue
                    if not isinstance(row, dict):
                        continue
                    node, at = row.get('test'), row.get('observed_at')
                    if (isinstance(node, str) and node in missing
                            and (row.get('provenance'), row.get('kind')) in _red_pairs(node)
                            and row.get('file_hash') != nodes[node] and _timestamp(at) and at < started):
                        stale.add(node)
                    if (isinstance(node, str) and node in missing
                            and (row.get('provenance'), row.get('kind')) in _red_pairs(node)
                            and row.get('file_hash') == nodes[node] and _timestamp(at) and at < started):
                        if node in bound and row.get('detail') != 'bound:%s:%s' % bound[node]:
                            rebound.add(node)           # a red for an older command or pattern
                        else:
                            missing.remove(node)
        except FileNotFoundError:
            # #2313: no journal AT ALL is a lost record (a relaunch), not a partly red plan. Typed, so the operator is
            # not pushed toward recreating reds by mutating finished production code.
            return ('red_record_lost: this goal has no red journal on this machine and none was restored from the '
                    'goal branch (%s). Do not recreate reds by editing production code: re-run `loop.py red` on '
                    'the final tests only if they still fail against base content, else ask for `--no-tests <reason>`'
                    % (restore_reason or 'restore found nothing to do'))
        if missing & rebound:
            return 'runner command changed since observed: ' + ', '.join(sorted(missing & rebound))
        if missing:
            return ('no matching assertion red before green: ' + ', '.join(shorten(sorted(missing), scope)) + ' ('
                    + classification_line(nodes, new_files, judge, pins(plan), scope) + ')'
                    + (STALE_RED_HINT if missing & stale else ''))
        return ''
    except (OSError, ValueError, TypeError, AttributeError) as exc:
        return 'cannot validate planned test proof: ' + str(exc)


SEALED_PROVENANCE = 'sealed-pytest-v1'  # #847: red = ANY test-body failure on base content (see classify_sealed)


def classify_sealed(collect_rc, collect_out, run_rc, run_out, nodes):
    """Pure classifier for the sealed-pytest-v1 proof. -> {collection_errors, red, passed, other, error}.

    Unlike `observe`, ANY `FAILED` node counts as red once collection was clean and the run exited 1,
    including an ImportError raised inside the test body (D-1; that proves "symbol missing", not
    "assertion meaningful", and the exception class is returned per red so a reader can see it). Never
    red: a collection error (exit 2 or `ERROR <file>`), fixture `ERROR <node>`, skip, xfail, xpass,
    exit 3/4/5, a missing summary. Nodes are matched by collected id (never by splitting on ' - ').
    `red` maps node -> ('assertion'|'other', ExceptionClass-or-''). `run_rc=None` classifies the
    collect-only step alone. `witness.classify` is deliberately not used: it labels an in-body
    ImportError a collection error."""
    out = {'collection_errors': [], 'red': {}, 'passed': [], 'other': [], 'error': ''}
    files = []
    for line in (collect_out or '').splitlines():
        line = line.strip()
        if line.startswith('ERROR '):
            files.append(line[len('ERROR '):].partition(' - ')[0].replace('collecting ', '', 1).strip())
    if files or collect_rc == 2:
        out['collection_errors'] = files or ['<file not named by pytest>']
        return out
    if collect_rc == 5 or (collect_rc == 0 and not nodes):
        out['error'] = 'pytest collected no tests (exit %s)' % collect_rc
        return out
    if collect_rc != 0:
        out['error'] = 'pytest --collect-only exited %s' % collect_rc
        return out
    if run_rc is None:
        return out
    if run_rc not in (0, 1):
        out['error'] = 'pytest run exited %s (not 0 or 1)' % run_rc
        return out
    parts = re.split(r'^=+ short test summary info =+\s*$', run_out or '', flags=re.M)
    if len(parts) < 2:
        out['error'] = 'pytest run printed no short test summary'
        return out
    lines = parts[-1].splitlines()
    for node in nodes:
        failed = [ln for ln in lines if ln == 'FAILED ' + node or ln.startswith('FAILED ' + node + ' - ')]
        if failed:
            rest = failed[0][len('FAILED ' + node):]
            reason = rest[3:] if rest.startswith(' - ') else ''
            if re.match(r'(AssertionError\b|assert\b)', reason):
                out['red'][node] = ('assertion', 'AssertionError')
            else:
                match = re.match(r'[A-Za-z_][\w.]*', reason)
                out['red'][node] = ('other', match[0].rstrip('.') if match else '')
        elif 'PASSED ' + node in lines:
            out['passed'].append(node)
        else:
            out['other'].append(node)
    if run_rc == 0 and out['red']:
        out.update(red={}, error='pytest exited 0 but the summary lists FAILED nodes')
    return out


def _sibling(name):
    spec = importlib.util.spec_from_file_location(name, pathlib.Path(__file__).with_name(name + '.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv):
    """`red_green.py check-tests <sdlc_dir> <goal>` (#2116): the end-of-Plan check. Exit 0 and one line when the
    goal's plan `## Tests` parses and (#2286) `reuse.check_plan` finds its `## Reuse` and `## Test map` complete;
    exit 2 and the message on stderr when either does not, when the check cannot run, or there is no plan. The
    plan input check runs whatever `verify.enforce` is (like the `## Tests` check); only `work.py
    record-plan-review` refuses on it solely with `verify.enforce` on. A legacy goal's warning goes to stderr."""
    if argv in (['-h'], ['--help']):
        print('usage: red_green.py check-tests <sdlc_dir> <goal>')
        return 0
    if len(argv) != 3 or argv[0] != 'check-tests':
        print('usage: red_green.py check-tests <sdlc_dir> <goal>', file=sys.stderr)
        return 2
    sdlc_dir, goal = argv[1], argv[2]
    plan = _sibling('review_context').phase_doc_file(sdlc_dir, goal, 'plans')
    if plan is None:
        print('red_green.py: no plan for goal %s under %s/plans' % (goal, sdlc_dir), file=sys.stderr)
        return 2
    try:
        state = _sibling('state')
        runners = state.test_runners(state.load_config(sdlc_dir))
    except Exception as exc:                        # noqa: BLE001 - an unreadable config is stated, never a pass
        print('red_green.py: cannot read tests.runners (%s: %s)' % (type(exc).__name__, exc), file=sys.stderr)
        return 2
    message = tests_section_error(plan, runners)
    if message:
        print('red_green.py: ' + message, file=sys.stderr)
        return 2
    try:
        errors, warnings = _sibling('reuse').check_plan(sdlc_dir, goal, plan)
    except Exception as exc:                        # noqa: BLE001 - a crashed check is stated, never a pass
        print('red_green.py: cannot check the plan inputs (%s: %s)' % (type(exc).__name__, exc), file=sys.stderr)
        return 2
    for line in warnings + errors:
        print('red_green.py: ' + line, file=sys.stderr)
    if errors:
        return 2
    print('red_green.py: ## Tests and plan inputs in %s are usable by `work.py pr`' % plan)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
