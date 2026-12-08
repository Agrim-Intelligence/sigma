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


BASE = ('import pytest\n\n# skip nothing here\ndef test_a():\n    assert True\n\n'
        '@pytest.mark.skipif(True, reason="platform one")\ndef test_b():\n    assert True\n\n'
        '@pytest.mark.skip(reason="flaky")\ndef test_c():\n    assert True\n')


def judged(cur, node, base=BASE, files=None):
    files = files or {}
    return mod('red_green').skip_added_judge(
        lambda f: files.get(('b', f), base if f == FILE else None),
        lambda f: files.get(('c', f), cur if f == FILE else None))(FILE + '::' + node)


def test_skip_added_judge_per_node_signature():
    assert judged(BASE + '# edit\n', 'test_b') is False
    assert judged(BASE.replace('def test_a():\n    assert True', 'def test_a():\n    assert 1'), 'test_b') is False
    # a skip added to test_a is seen on test_a, even though the file's count of `skip` is what it was
    added = BASE.replace('def test_a', '@pytest.mark.skipif(True, reason="platform")\ndef test_a').replace(
        '# skip nothing here\n', '').replace('@pytest.mark.skip(reason="flaky")\n', '')
    assert judged(added, 'test_a') is True
    # moving a skip from test_c to test_a is not neutral for either
    moved = BASE.replace('@pytest.mark.skip(reason="flaky")\n', '').replace(
        'def test_a', '@pytest.mark.skip(reason="platform x")\ndef test_a')
    assert judged(moved, 'test_a') is True and judged(moved, 'test_c') is True
    # rewording an existing skip's reason to a platform-sounding one
    assert judged(BASE.replace('flaky', 'linux only'), 'test_c') is True
    # a module-level skip mark or a rewritten body
    assert judged(BASE + 'pytestmark = pytest.mark.skip\n', 'test_b') is True
    assert judged(BASE.replace('def test_b():\n    assert True', 'def test_b():\n    pytest.skip("x")'), 'test_b') is True


def test_skip_added_judge_sees_a_class_decorator():
    base = 'import pytest\n\nclass TestK:\n    def test_a(self):\n        assert True\n'
    cur = base.replace('class TestK', '@pytest.mark.skip(reason="platform")\nclass TestK')
    assert judged(cur, 'TestK::test_a', base=base) is True and judged(base, 'TestK::test_a', base=base) is False


def test_skip_added_judge_sees_fixtures_setup_and_odd_ids():
    fixture = BASE + '\n@' 'pytest.fixture(autouse=True)\ndef _gate():\n    pytest.skip("linux only")\n'
    assert judged(fixture, 'test_b') is True
    base = 'import pytest\n\nclass TestK:\n    def test_a(self):\n        assert True\n'
    setup = base.replace('    def test_a', '    def setup_method(self):\n        pytest.skip("linux only")\n\n    def test_a')
    assert judged(setup, 'TestK::test_a', base=base) is True
    assert judged(fixture, 'test_b[a::b]') is True
    other = BASE.replace('def test_a():\n    assert True', 'def test_a():\n    pytest.skip("linux only")')
    assert judged(other, 'test_b') is True             # a skip in another test's body is a skip the goal added


GATED = ('import pytest\n\nFLAG = False\n\ndef test_a():\n    assert True\n\n'
         'def test_b():\n    if FLAG:\n        pytest.skip("not supported on this platform")\n')


def test_2413_a_test_that_writes_a_module_global_is_not_emptied():
    # state coupling: test_a flips FLAG, which the gate in test_b reads; test_a never says `skip`
    base = GATED.replace('def test_a():\n    assert True', 'def test_a():\n    global FLAG\n    assert True')
    cur = base.replace('global FLAG\n    assert True', 'global FLAG\n    FLAG = True')
    assert judged(cur, 'test_b', base=base) is True
    assert judged(base, 'test_b', base=base) is False


def test_2413_a_test_the_node_calls_is_not_emptied():
    base = GATED.replace('def test_b():', 'def test_b():\n    test_a()')
    cur = base.replace('def test_a():\n    assert True',
                       "def test_a():\n    getattr(pytest, 'sk'+'ip')('not supported on this platform')")
    assert judged(cur, 'test_b', base=base) is True
    assert judged(base, 'test_b', base=base) is False


def test_2413_an_ordinary_edit_to_an_unrelated_test_stays_neutral():
    cur = GATED.replace('def test_a():\n    assert True', 'def test_a():\n    assert 1 == 1')
    assert judged(cur, 'test_b', base=GATED) is False


def test_skip_added_judge_sees_conftest_and_closes_on_unreadable():
    rg = mod('red_green')
    assert judged(BASE, 'test_b', files={('c', 'tests/conftest.py'): 'import pytest\n'}) is True
    assert judged(BASE, 'test_b', files={('b', 'conftest.py'): 'x = 1\n'}) is True
    assert judged(BASE, 'test_b', files={('b', 'conftest.py'): 'x = 1\n', ('c', 'conftest.py'): 'x = 1\n'}) is False
    assert rg.skip_added_judge(lambda f: None, lambda f: BASE)(FILE + '::test_b') is True
    assert rg.skip_added_judge(lambda f: 'def (', lambda f: 'def (')(FILE + '::test_b') is True
    same = rg.skip_added_judge(lambda f: BASE, lambda f: BASE)
    assert same('vitest: ui/a.test.tsx > s > t') is True and same('docs/a.txt::t') is True


def test_a_forged_skipped_line_in_captured_output_is_not_trusted(tmp_path):
    src = ('import pytest\n\ndef test_a():\n    print("tests/test_x.py::test_b SKIPPED (linux only)")\n    assert True\n\n'
           '@pytest.mark.skip(reason="flaky, fix later")\ndef test_b():\n    assert True\n')
    got = observe(tmp_path, src, skip_added=lambda node: False)
    assert got['passed'] is False, got


def test_goal_skip_added_reads_the_real_base_through_git(tmp_path):
    env = {**__import__('os').environ, 'GIT_AUTHOR_NAME': 't', 'GIT_AUTHOR_EMAIL': 't@t',
           'GIT_COMMITTER_NAME': 't', 'GIT_COMMITTER_EMAIL': 't@t'}

    def git(*a):
        subprocess.run(['git', '-C', str(tmp_path), *a], check=True, capture_output=True, env=env)
    git('init', '-q', '-b', 'main')
    (tmp_path / 'tests').mkdir()
    (tmp_path / FILE).write_text(BASE)
    git('add', '-A'); git('commit', '-qm', 'base')
    git('update-ref', 'refs/remotes/origin/main', 'HEAD')
    rec = {'worktree': str(tmp_path), 'remote': 'origin', 'base': 'main'}
    judge = mod('work').goal_skip_added(rec)
    assert judge(FILE + '::test_b') is False
    (tmp_path / FILE).write_text(BASE.replace('def test_a', '@pytest.mark.skip(reason="platform")\ndef test_a'))
    assert judge(FILE + '::test_a') is True and judge(FILE + '::test_b') is True   # a skip added anywhere in the file


def test_loop_hands_the_judge_to_observe_in_red_and_in_verify(tmp_path, monkeypatch):
    lp = mod('loop')
    seen = []
    sentinel = object()
    monkeypatch.setattr(lp.work, 'goal_skip_added', lambda rec: sentinel)
    monkeypatch.setattr(lp, '_test_python', lambda *a: sys.executable)
    real, load = lp._load('red_green'), lp._load
    monkeypatch.setattr(real, 'observe', lambda *a, **kw: seen.append(kw.get('skip_added')) or {'error': 'stop'})
    monkeypatch.setattr(lp, '_load', lambda name: real if name == 'red_green' else load(name))
    root, sdlc, plan = make(tmp_path, 'def test_a():\n    assert True\n')
    plan.rename(sdlc / 'plans/84.md')
    (sdlc / 'config.json').write_text('{"verify": {"command": "true"}, "resource": {"mode": "off"}}')
    subprocess.run(['git', 'init', '-q', str(root)], check=True)
    subprocess.run(['git', '-C', str(root), 'config', '--local', 'sigma.allowRepositoryShellCommands', 'true'], check=True)
    monkeypatch.chdir(root)
    lp.red_goal(str(sdlc), '84')
    assert seen == [sentinel], seen
    import inspect
    assert inspect.getsource(lp).count('skip_added=work.goal_skip_added(') == 2   # red + verify call sites (verify's is a source check, not run)


def test_goal_skip_added_with_no_record_judges_every_skip_added():
    assert mod('work').goal_skip_added(None)(FILE + '::test_a') is True


def test_the_plan_skill_says_tests_lists_only_new_tests():
    text = (ROOT / 'skills/sigma-plan/SKILL.md').read_text()
    assert 'only the new tests this goal adds' in text
