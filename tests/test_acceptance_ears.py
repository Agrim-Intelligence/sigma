"""#535: every recorded criterion carries an `AC-n:` id; bug/feature criteria must be EARS or tagged."""
import importlib.util
import json
import os
import pathlib
import re
import shlex
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'skills/sigma-loop/scripts'
VAGUE = 'Improve the doctor output'
EARS_A = 'WHEN a user runs doctor, THE doctor SHALL exit 0'
EARS_B = 'THE doctor SHALL print the report'


def load(name, directory=SCRIPTS):
    spec = importlib.util.spec_from_file_location(name, directory / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def body_of(*items):
    return '## Done when\n' + ''.join('- [ ] %s\n' % item for item in items)


class Source:
    def __init__(self, body, title='Goal', labels=None):
        self.body, self.title, self.labels = body, title, labels or []
        self.comments, self.posts = [], 0

    def fetch_title_body(self, goal):
        out = {'title': self.title, 'body': self.body}
        if self.labels:
            out['labels'] = list(self.labels)
        return out

    def fetch_comments_strict(self, goal):
        return {'comments': self.comments}

    def note(self, goal, text):
        self.posts += 1
        self.comments.append({'body': text})


def attempt(tmp_path, source=None, goal='42', module=None, **kwargs):
    """(0, record file) or (2, refusal text): the CLI's exit codes, so a missing refusal fails an assert."""
    a = module or load('acceptance')
    try:
        return 0, a.record(tmp_path / '.sdlc', goal, config={}, source=source, **kwargs)
    except ValueError as exc:
        return 2, str(exc)


def stored(tmp_path, goal='42'):
    return load('acceptance').read(tmp_path / '.sdlc', goal)['criteria']


def no_record(tmp_path, stem='42'):
    return not (tmp_path / '.sdlc/acceptance' / (stem + '.md')).exists()


def local_goal(tmp_path, items, front=(), title='Goal', trailer=''):
    path = tmp_path / '.sdlc/goals/0001-goal.md'
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ['---', 'id: 0001', 'title: "%s"' % title, 'status: pending', *front, '---', '', body_of(*items)]
    path.write_text('\n'.join(lines) + trailer, encoding='utf-8')
    return str(path)


def run_cli(tmp_path, goal, env=None):
    cmd = [sys.executable, str(SCRIPTS / 'acceptance.py'), 'record', '.sdlc', goal]
    return subprocess.run(cmd, cwd=tmp_path, capture_output=True, text=True, env=env)


# ---- the documented gesture -----------------------------------------------------------------------------

@pytest.mark.parametrize('mode', ['local', 'github'])
def test_documented_record_gesture_refuses_vague_feature_criterion(tmp_path, mode):
    sdlc = tmp_path / '.sdlc'
    sdlc.mkdir()
    env = dict(os.environ)
    if mode == 'local':
        (sdlc / 'config.json').write_text('{}')
        goal = local_goal(tmp_path, [VAGUE, EARS_A, EARS_B], front=['type: feature'])
        goal, stem = os.path.relpath(goal, tmp_path), '0001-goal'
    else:
        (sdlc / 'config.json').write_text(json.dumps({'discovery': {'source': 'github'}}))
        payload = {'title': 'Goal', 'body': body_of(VAGUE, EARS_A, EARS_B), 'labels': [{'name': 'enhancement'}]}
        (tmp_path / 'payload.json').write_text(json.dumps(payload))
        fake = tmp_path / 'bin/gh'
        fake.parent.mkdir()
        fake.write_text('#!/bin/sh\ncat %s\n' % shlex.quote(str(tmp_path / 'payload.json')))
        fake.chmod(0o755)
        env['PATH'] = str(fake.parent) + os.pathsep + env['PATH']
        goal, stem = '42', '42'
    proc = run_cli(tmp_path, goal, env=env)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert 'AC-1: ' + VAGUE in proc.stderr
    assert 'rewrite: AC-1: ' in proc.stderr
    assert no_record(tmp_path, stem)


def test_refusal_names_every_failing_criterion(tmp_path):
    source = Source(body_of(VAGUE, EARS_A, 'Handle errors'), labels=['bug'])
    code, text = attempt(tmp_path, source)
    assert code == 2, text
    assert 'AC-1: ' + VAGUE in text and 'AC-3: Handle errors' in text
    assert '2 criteria' in text and 'AC-2' not in text


# ---- goal type ------------------------------------------------------------------------------------------

ENFORCING = {
    'label-bug': {'labels': ['bug']},
    'label-Bug': {'labels': ['Bug']},
    'label-enhancement': {'labels': ['enhancement']},
    'label-feature': {'labels': ['feature']},
    'title-feat': {'title': 'feat: a thing'},
    'title-feat-bang': {'title': 'feat!: a thing'},
    'title-fix-scope': {'title': 'fix(x): a thing'},
    'local-type-bug': {'local': {'front': ['type: bug']}},
    'local-front-labels-bracket': {'local': {'front': ['labels: [bug, x]']}},
    'local-front-labels-plain': {'local': {'front': ['labels: bug, x']}},
    'local-body-labels-bracket': {'local': {'trailer': '\nLabels: [bug, x]\n'}},
    'local-body-labels-plain': {'local': {'trailer': '\nLabels: bug, x\n'}},
}


def typed(tmp_path, items, case):
    if 'local' in case:
        return attempt(tmp_path, goal=local_goal(tmp_path, items, **case['local']))
    return attempt(tmp_path, Source(body_of(*items), title=case.get('title', 'Goal'), labels=case.get('labels')))


@pytest.mark.parametrize('name', sorted(ENFORCING))
def test_enforcing_signal_refuses(tmp_path, name):
    code, out = typed(tmp_path, [VAGUE, EARS_A, EARS_B], ENFORCING[name])
    assert code == 2, out
    assert 'AC-1: ' + VAGUE in out and 'enforced' in out


NON_ENFORCING = {
    'label-documentation': ({'labels': ['documentation']}, 'label documentation'),
    'label-chore': ({'labels': ['chore']}, 'label chore'),
    'label-docs': ({'labels': ['docs']}, 'label docs'),
    'title-docs': ({'title': 'docs: a thing'}, 'title prefix docs'),
    'title-chore': ({'title': 'chore: a thing'}, 'title prefix chore'),
    'untyped': ({}, 'add label `bug` or `enhancement`'),
    'untyped-local': ({'local': {}}, 'add `type: bug` or `type: feature`'),
    'label-feature-unit': ({'labels': ['feature:x']}, 'add label `bug` or `enhancement`'),
    'github_body_labels': ({'trailer': '\nLabels: bug\n'}, 'add label `bug` or `enhancement`'),
}


@pytest.mark.parametrize('name', sorted(NON_ENFORCING))
def test_non_enforcing_goal_warns_and_records(tmp_path, capsys, name):
    case, reason = NON_ENFORCING[name]
    items = [VAGUE, EARS_A, EARS_B]
    if 'trailer' in case:
        code, out = attempt(tmp_path, Source(body_of(*items) + case['trailer']))
    else:
        code, out = typed(tmp_path, items, case)
    assert code == 0, out
    assert out.exists()
    err = capsys.readouterr().err
    assert 'WARNING' in err and reason in err and 'AC-1: ' + VAGUE in err


PRECEDENCE = {
    'enforce-beats-warn': ({'labels': ['bug', 'documentation']}, 2, 'label bug'),
    'label-beats-title-warn': ({'labels': ['documentation'], 'title': 'feat: a thing'}, 0, 'label documentation'),
    'type-beats-labels': ({'local': {'front': ['type: docs'], 'trailer': '\nLabels: bug\n'}}, 0, 'type docs'),
    'label-beats-title-enforce': ({'labels': ['bug'], 'title': 'docs: a thing'}, 2, 'label bug'),
}


@pytest.mark.parametrize('name', sorted(PRECEDENCE))
def test_type_precedence(tmp_path, capsys, name):
    case, expected, winner = PRECEDENCE[name]
    code, out = typed(tmp_path, [VAGUE, EARS_A, EARS_B], case)
    assert code == expected, out
    # the signal that won is named: in the refusal, or in the warning when the goal is recorded
    assert winner in (str(out) if expected else capsys.readouterr().err)


# ---- what passes the lint -------------------------------------------------------------------------------

def test_ears_or_tagged_is_recorded(tmp_path):
    items = [EARS_A, 'MEASURED: p95 is under 1s', 'DOC: the page names the flag', 'PROCESS: seen red',
             'IF the disk is full, THEN THE writer SHALL refuse']
    code, out = attempt(tmp_path, Source(body_of(*items), labels=['bug']))
    assert code == 0, out
    assert stored(tmp_path) == ['AC-%d: %s' % (i, s) for i, s in enumerate(items, 1)]


@pytest.mark.parametrize('bad', ['Then PROCESS: update the page', 'the doctor shall exit 2',
                                 '**THE doctor SHALL exit 2**', '`PROCESS: update the page`', 'process: x'])
def test_form_not_at_start_is_refused(tmp_path, bad):
    code, out = attempt(tmp_path, Source(body_of(bad, EARS_A, EARS_B), labels=['bug']))
    assert code == 2, out
    assert 'AC-1: ' + bad in out


def test_refusal_posts_nothing_and_writes_nothing(tmp_path):
    source = Source('No criteria', labels=['bug'])
    draft = tmp_path / 'draft.md'
    draft.write_text(body_of(VAGUE, EARS_A, EARS_B))
    code, out = attempt(tmp_path, source, draft=draft)
    assert code == 2, out
    assert source.posts == 0
    assert no_record(tmp_path)


# ---- ids ------------------------------------------------------------------------------------------------

def test_legacy_bullets_get_ids_in_order(tmp_path):
    items = [EARS_A, EARS_B, 'DOC: named']
    code, out = attempt(tmp_path, Source(body_of(*items), labels=['bug']))
    assert code == 0, out
    assert stored(tmp_path) == ['AC-1: ' + EARS_A, 'AC-2: ' + EARS_B, 'AC-3: DOC: named']


def test_author_ids_are_kept(tmp_path):
    items = ['AC-2: ' + EARS_A, 'AC-5: ' + EARS_B, 'AC-9: DOC: named']
    code, out = attempt(tmp_path, Source(body_of(*items), labels=['bug']))
    assert code == 0, out
    assert stored(tmp_path) == items


# The neighbours are chosen so only the malformed check can refuse: a bullet the id pattern cannot read sits beside
# bullets with NO id (else `mixed` would mask it); one it can read sits beside bullets WITH ids, for the same reason.
_BARE = [EARS_B, 'DOC: named']
_NUMBERED = ['AC-2: ' + EARS_B, 'AC-3: DOC: named']
BAD_IDS = {
    'duplicate': (['AC-1: ' + EARS_A, 'AC-2: ' + EARS_B, 'AC-1: DOC: named'], 'duplicate'),
    'mixed': (['AC-1: ' + EARS_A, *_BARE], 'mixed'),
    'no-dash': (['AC1: ' + EARS_A, *_BARE], 'malformed'),
    'lower': (['ac-1: ' + EARS_A, *_BARE], 'malformed'),
    'zero-padded': (['AC-01: ' + EARS_A, *_NUMBERED], 'malformed'),
    'no-space': (['AC-1:x', *_NUMBERED], 'malformed'),
    'empty': (['AC-1:', *_NUMBERED], 'malformed'),
}


@pytest.mark.parametrize('name', sorted(BAD_IDS))
def test_bad_ids_refused(tmp_path, name):
    items, reason = BAD_IDS[name]
    code, out = attempt(tmp_path, Source(body_of(*items), labels=['chore']))
    assert code == 2, out
    assert reason in out
    assert no_record(tmp_path)


def test_overlong_with_prefix_is_refused_before_writing(tmp_path):
    source = Source('No criteria', labels=['chore'])
    draft = tmp_path / 'draft.md'
    draft.write_text(body_of('PROCESS: a', 'PROCESS: b', 'PROCESS: ' + 'x' * 1011))
    code, out = attempt(tmp_path, source, draft=draft)
    assert code == 2, out
    assert '`AC-n: ` prefix' in out
    assert no_record(tmp_path)
    assert source.posts == 0


def test_existing_record_is_returned_unchanged(tmp_path):
    a = load('acceptance')
    items = ['First works.', 'Second refuses.', 'Third recovers.']
    file = tmp_path / '.sdlc/acceptance/42.md'
    file.parent.mkdir(parents=True)
    text = ('---\nkind: "acceptance"\ngoal: "42"\nverify_command: null\ndrafted: false\n'
            'criteria_sha256: "%s"\n---\n%s' % (a.criteria_hash(items), body_of(*items)))
    file.write_text(text)
    code, out = attempt(tmp_path, Source(body_of(*items), labels=['bug']))
    assert code == 0, out
    assert file.read_text() == text


def test_issue_divergence_ignores_ids():
    a = load('acceptance')
    items = ['First works.', 'Second refuses.', 'Third recovers.']
    record = ('---\nkind: "acceptance"\ngoal: "42"\nverify_command: null\ndrafted: false\n---\n'
              + body_of(*['AC-%d: %s' % (i, s) for i, s in enumerate(items, 1)]))
    assert a.issue_divergence(record, '42', body_of(*items))[0] == 'ok'
    assert a.issue_divergence(record, '42', body_of(items[0], 'Second accepts.', items[2]))[0] == 'diverge'


# ---- the breaker reads statements, not ids --------------------------------------------------------------

def test_breaker_actionable_ignores_id_digits():
    assert load('breaker').actionable(['AC-1: The form validates the age field'])[0] is False


def test_breaker_actionable_vague_opening_after_id():
    assert load('breaker').actionable(['AC-1: Add a negative check'])[0] is False


def test_breaker_verdicts_ignore_ids():
    verdicts = load('breaker').criterion_verdicts(['AC-1: The form validates the age field',
                                                   'AC-2: Add a negative check'])
    assert verdicts[0]['actionable'] is False
    assert verdicts[1]['actionable'] is False
    assert verdicts[0]['criterion'] == 'AC-1: The form validates the age field'


# ---- one pattern module ---------------------------------------------------------------------------------

def test_lint_uses_the_shared_pattern_module(tmp_path):
    a = load('acceptance')
    real, patterns = a._load, load('ears_patterns')
    patterns.EARS = re.compile(r'^never matches$')
    patterns.TAGGED = re.compile(r'^ZZ: ')
    a._load = lambda name: patterns if name == 'ears_patterns' else real(name)
    code, out = attempt(tmp_path, Source(body_of('ZZ: a', 'ZZ: b', 'ZZ: c'), labels=['bug']), module=a)
    assert code == 0, out
    code, out = attempt(tmp_path, Source(body_of('PROCESS: a', 'PROCESS: b', 'PROCESS: c'), labels=['bug']),
                        goal='43', module=a)
    assert code == 2, out


# ---- what the refusal tells the reader to do ------------------------------------------------------------

def test_refusal_remedy_names_the_source_of_the_lines(tmp_path):
    code, out = attempt(tmp_path, Source(body_of(VAGUE, EARS_A, EARS_B), labels=['bug']))
    assert code == 2, out
    assert '--qkind needs_decision' in out and '--draft' not in out
    draft = tmp_path / 'draft.md'
    draft.write_text(body_of(VAGUE, EARS_A, EARS_B))
    code, out = attempt(tmp_path, Source('No criteria', labels=['bug']), goal='43', draft=draft)
    assert code == 2, out
    assert '--draft' in out and '--qkind' not in out


def test_printed_park_command_is_safe_to_run(tmp_path):
    (tmp_path / '.sdlc').mkdir()
    (tmp_path / '.sdlc/config.json').write_text('{}')
    hostile = 'Improve "a" and \'b\' with `touch marker-tick` and $(touch marker-dollar)'
    goal = os.path.relpath(local_goal(tmp_path, [hostile, EARS_A, EARS_B], front=['type: feature']), tmp_path)
    proc = run_cli(tmp_path, goal)
    assert proc.returncode == 2, proc.stdout + proc.stderr
    lines = [x for x in proc.stderr.splitlines() if x.startswith('Unattended: ')]
    assert len(lines) == 1, proc.stderr
    command = lines[0][len('Unattended: '):]
    assert shlex.split(command) == [
        'python3', str((SCRIPTS / 'loop.py').resolve()), 'record', '.sdlc', goal, 'parked',
        'acceptance refused: AC-1 are neither EARS nor tagged', '--qkind', 'needs_decision']
    ran = subprocess.run(command, shell=True, cwd=tmp_path, capture_output=True, text=True)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert 'status: parked' in (tmp_path / goal).read_text()
    assert not list(tmp_path.glob('marker-*'))


# ---- Sigma's own writers --------------------------------------------------------------------------------

def writer_body(name):
    handoff = load('handoff')
    if name == 'handoff':
        return handoff.issue_body('7', 'area', 'a need')
    if name.startswith('tracked'):
        return handoff._tracked_issue_body('7', 'area', 'a need', name == 'tracked-blocking')
    design = load('goal_design', ROOT / 'skills/sigma-goal-design/scripts')
    result = {'slices': {'A': [1]}, 'frs': [{'id': 1, 'sentence': EARS_B}]}
    return design.done_when_block(result, 'A')


@pytest.mark.parametrize('name', ['handoff', 'tracked-blocking', 'tracked-plain', 'goal-design'])
def test_sigma_writer_criteria_are_recorded(tmp_path, name):
    code, out = attempt(tmp_path, Source(writer_body(name), labels=['bug']))
    assert code == 0, out
    assert [x.split(':')[0] for x in stored(tmp_path)] == ['AC-1', 'AC-2', 'AC-3']


def test_backlog_strips_old_and_new_writer_text():
    sentences = ['The need described above is delivered.',
                 "The delivery is verified against the owning area's own checks.",
                 'The blocked goal can proceed.', 'The work described above is done.',
                 "It is verified against the owning area's own checks.",
                 "No regression is introduced in the area's tests."]
    backlog = load('backlog_check')
    for tag in ('', 'PROCESS: '):
        left = backlog._strip_known_templates(body_of(*[tag + s for s in sentences]))
        assert not [s for s in sentences if s in left], (tag, left)
