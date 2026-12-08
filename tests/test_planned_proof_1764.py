"""#1764: the planned-test proof names its interpreter, and a platform skip is neutral (a skip the goal added is not).

Each test has a control (see the plan); skips are driven through a REAL pytest in a tmp repo, not a fake summary.
"""
import importlib.util
import pathlib
import subprocess
import sys

S = pathlib.Path(__file__).resolve().parents[1] / 'skills/sigma-loop/scripts'
ROOT = pathlib.Path(__file__).resolve().parents[1]
FILE = 'tests/test_x.py'


def mod(name):
    spec = importlib.util.spec_from_file_location(name, S / f'{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make(tmp_path, source):
    root = tmp_path / 'repo'
    (root / 'tests').mkdir(parents=True)
    (root / FILE).write_text(source)
    plan = root / '.sdlc/plans/17.md'
    plan.parent.mkdir(parents=True)
    plan.write_text('# Plan\n\n## Tests\n- `%s`\n' % FILE)
    return root, root / '.sdlc', plan


PLATFORM = ('import pytest\n\ndef test_a():\n    assert True\n\n'
            'def test_b():\n    pytest.skip("not supported on this platform")\n')


def observe(tmp_path, source, **kw):
    root, sdlc, plan = make(tmp_path, source)
    return mod('red_green').observe(sdlc, '17', root, plan, python=sys.executable, **kw)


def test_the_record_names_the_interpreter_that_ran_the_tests(tmp_path):
    got = observe(tmp_path, 'def test_a():\n    assert True\n')
    assert got.get('interpreter') == sys.executable, got


def test_the_given_interpreter_is_argv0_of_collect_and_run(tmp_path):
    root, sdlc, plan = make(tmp_path, 'def test_a():\n    assert True\n')
    seen = []

    def run(cwd, argv):
        seen.append(argv[0])
        return subprocess.run(argv, cwd=cwd, capture_output=True, text=True)
    mod('red_green').observe(sdlc, '17', root, plan, run=run, python='/opt/venv/bin/python')
    assert seen and set(seen) == {'/opt/venv/bin/python'}, seen


def test_a_platform_skip_is_neutral_when_the_goal_did_not_add_it(tmp_path):
    got = observe(tmp_path, PLATFORM, skip_added=lambda node: False)
    assert got['passed'] is True and got['error'] == '', got
    assert got['passed_nodes'] == [FILE + '::test_a']
    assert got['neutral_nodes'] == [FILE + '::test_b']


def test_a_skip_the_goal_added_is_not_neutral(tmp_path):
    got = observe(tmp_path, PLATFORM, skip_added=lambda node: True)
    assert got['passed'] is False and 'test_b' in got['error'], got


def test_without_a_judge_a_skip_still_fails_closed(tmp_path):
    got = observe(tmp_path, PLATFORM)
    assert got['passed'] is False and 'did not all pass' in got['error'], got


def test_a_skip_with_a_non_platform_reason_is_not_neutral(tmp_path):
    src = PLATFORM.replace('not supported on this platform', 'flaky, fix later')
    got = observe(tmp_path, src, skip_added=lambda node: False)
    assert got['passed'] is False, got


def test_skipif_on_platform_is_neutral(tmp_path):
    src = ('import sys\nimport pytest\n\ndef test_a():\n    assert True\n\n'
           '@pytest.mark.skipif(sys.platform != "win32", reason="windows only")\n'
           'def test_b():\n    assert False\n')
    got = observe(tmp_path, src, skip_added=lambda node: False)
    assert got['passed'] is True and got['neutral_nodes'] == [FILE + '::test_b'], got


def test_when_every_planned_test_is_skipped_nothing_ran_so_no_proof(tmp_path):
    src = 'import pytest\n\ndef test_b():\n    pytest.skip("not supported on this platform")\n'
    got = observe(tmp_path, src, skip_added=lambda node: False)
    assert got['passed'] is False, got


def test_skip_added_judge_compares_base_and_current_text():
    rg = mod('red_green')
    base = 'def test_a():\n    pass\n'
    cur = 'import pytest\n\n@pytest.mark.skipif(True, reason="platform")\ndef test_a():\n    pass\n'
    assert rg.skip_added_judge(lambda f: base, lambda f: cur)(FILE + '::test_a') is True
    assert rg.skip_added_judge(lambda f: cur, lambda f: cur + '# edit\n')(FILE + '::test_a') is False
    assert rg.skip_added_judge(lambda f: None, lambda f: cur)(FILE + '::test_a') is True     # unreadable base: closed
    assert rg.skip_added_judge(lambda f: base, lambda f: cur)('runner: x > y') is True       # not a pytest node: closed
    same = rg.skip_added_judge(lambda f: base, lambda f: base)
    assert same('vitest: ui/a.test.tsx > s > t') is True and same('docs/a.txt::t') is True   # only `.py` ids are judged
    assert same(FILE + '::test_a') is False


def test_goal_skip_added_with_no_record_judges_every_skip_added():
    assert mod('work').goal_skip_added(None)(FILE + '::test_a') is True


def test_the_plan_skill_says_tests_lists_only_new_tests():
    text = (ROOT / 'skills/sigma-plan/SKILL.md').read_text()
    assert 'only the new tests this goal adds' in text
