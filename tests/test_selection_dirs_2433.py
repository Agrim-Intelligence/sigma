"""#2433 rule (a2): directory edges for tests that read a whole directory or the whole tree.

Controls (each seen red): the 90% share clause (>= to >); the 20-file floor; outermost-only; dropping a reader's file
edges inside D; the root `./` reading as "under everything"; selecting only paths some file edge records (not an added one); a path in `docs2/` selecting a `docs/` reader; a `/` or `..` directory edge;
treating a directory edge as excusing an unmapped production file; accepting a version 3 map; a malformed `dirs`;
`describe()` dropping the directory count; and each of KM1 to KM4 in the replay.
"""
import datetime
import importlib.util
import json
import os
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import test_deps as td  # noqa: E402

spec = importlib.util.spec_from_file_location("affected_tests_t2433", ROOT / "skills/sigma-loop/scripts/affected_tests.py")
at = importlib.util.module_from_spec(spec)
spec.loader.exec_module(at)

CONFIG = {"verify": {"command": "pytest", "affected": {"enabled": True, "command": "pytest {files}"}}}
PLAN = "## Test map\n- AC-1: `tests/test_a.py::test_x`\n"


def tracked_dir(name, n):
    return [f"{name}/f{i}.md" for i in range(n)]


# ---- detection -------------------------------------------------------------------------------------------------

def test_share_is_at_least_ninety_percent():
    tracked = tracked_dir("docs", 20) + tracked_dir("other", 20)     # the root holds 40, so it does not qualify
    kept, dirs = td.split_universe({"t1": tracked[:18], "t2": tracked[:17]}, tracked)
    assert dirs == {"t1": ["docs/"]} and kept["t1"] == set() and kept["t2"] == set(tracked[:17])


def test_a_directory_under_twenty_tracked_files_has_no_universe_reader():
    tracked = tracked_dir("small", 19)
    kept, dirs = td.split_universe({"t": tracked}, tracked)
    assert dirs == {} and kept["t"] == set(tracked)


def test_only_the_outermost_directory_is_recorded_and_edges_outside_it_stay():
    tracked = tracked_dir("skills/a", 25) + tracked_dir("other", 3) + ["README.md"]
    kept, dirs = td.split_universe({"t": tracked[:25] + ["README.md"]}, tracked)
    # skills/a/ qualifies, skills/ has the same 25 files so is the outermost directory that qualifies
    assert dirs == {"t": ["skills/"]} and kept["t"] == {"README.md"}


def test_a_reader_of_the_whole_tree_gets_the_root_and_keeps_no_edges():
    tracked = tracked_dir("a", 30) + tracked_dir("b", 30)
    kept, dirs = td.split_universe({"t": tracked, "u": tracked[:30]}, tracked)
    assert dirs == {"t": ["./"], "u": ["a/"]} and kept["t"] == set() and kept["u"] == set()


def test_untracked_paths_do_not_count_toward_the_share():
    tracked = tracked_dir("docs", 20)
    reads = tracked[:10] + [f"docs/ghost{i}.md" for i in range(10)]
    _, dirs = td.split_universe({"t": reads}, tracked)
    assert dirs == {}


def test_two_sibling_directories_are_both_recorded():
    tracked = tracked_dir("a", 20) + tracked_dir("b", 20) + tracked_dir("c", 20)
    kept, dirs = td.split_universe({"t": tracked[:40] + ["c/f0.md"]}, tracked)
    assert dirs == {"t": ["a/", "b/"]} and kept["t"] == {"c/f0.md"}


# ---- map format ------------------------------------------------------------------------------------------------

def git(cwd, *argv):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *argv], cwd=cwd, check=True,
                   capture_output=True)


@pytest.fixture
def repo(tmp_path):
    git(tmp_path, "init", "-q")
    for name in tracked_dir("docs", 20) + ["README.md"]:
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text("x")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "c")
    return tmp_path


def test_merge_writes_version_two_with_dirs(repo, tmp_path_factory):
    out = tmp_path_factory.mktemp("o") / "deps.json"
    part = {"version": 1, "files": {"tests/a.py": tracked_dir("docs", 20) + ["README.md"], "tests/b.py": ["README.md"]}}
    pathlib.Path(str(out) + ".part.gw0").write_text(json.dumps(part))
    td.merge(str(out), root=str(repo))
    d = json.loads(out.read_text())
    assert d["version"] == 2 and d["dirs"] == {"tests/a.py": ["./"]}
    assert d["files"] == {"tests/a.py": [], "tests/b.py": ["README.md"]}


def test_convert_a_version_one_map_at_its_commit(repo, tmp_path_factory):
    src = tmp_path_factory.mktemp("o") / "in.json"
    dst = src.with_name("out.json")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()
    src.write_text(json.dumps({"version": 1, "commit": head, "generated": "2026-12-09T00:00:00Z",
                               "files": {"tests/a.py": tracked_dir("docs", 18), "tests/b.py": ["README.md"]}}))
    r = td.convert(str(src), str(dst), root=str(repo))
    assert r["version"] == 2 and r["dirs"] == {"tests/a.py": ["docs/"]} and r["generated"] == "2026-12-09T00:00:00Z"
    with pytest.raises(SystemExit):                       # a converted map is not converted twice
        td.convert(str(dst), str(dst.with_name("again.json")), root=str(repo))


def test_convert_is_atomic_and_cleans_its_temp_file(repo, tmp_path_factory, monkeypatch):
    src = tmp_path_factory.mktemp("a") / "in.json"
    dst = src.with_name("out.json")
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()
    src.write_text(json.dumps({"version": 1, "commit": head, "files": {"tests/b.py": ["README.md"]}}))
    dst.write_text("OLD")
    def boom(*a, **k):
        raise OSError("replace failed")
    monkeypatch.setattr(td.os, "replace", boom)
    with pytest.raises(OSError):
        td.convert(str(src), str(dst), root=str(repo))
    assert dst.read_text() == "OLD"                       # the existing output is never half-written
    assert not os.path.exists(str(dst) + ".tmp")          # and no temp sibling is left


# ---- selection -------------------------------------------------------------------------------------------------

@pytest.fixture
def tree(tmp_path):
    for name in ["tests/test_a.py", "tests/test_docs.py", "tests/test_all.py", "tests/test_other.py",
                 "docs/x.md", "skills/s/known.py"]:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("def test_x():\n    pass\n")
    (tmp_path / "tools").mkdir(exist_ok=True)
    return tmp_path


def write_map(tree, version=2, dirs=None, days=0, files=None, **extra):
    when = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
    body = {"version": version, "commit": "x", "generated": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "files": files if files is not None else {"tests/test_other.py": ["skills/s/known.py"]}, **extra}
    if dirs is not None:
        body["dirs"] = dirs
    (tree / "tools/test_deps.json").write_text(json.dumps(body))


DIRS = {"tests/test_docs.py": ["docs/"], "tests/test_all.py": ["./"]}


def pick(tree, changed):
    return at.select(CONFIG, PLAN, str(tree), ".sdlc", "feature/auth", changed, "git-local")


def test_a_changed_path_under_a_directory_edge_selects_its_readers(tree):
    write_map(tree, dirs=DIRS)
    got = pick(tree, ["docs/x.md"])
    assert got["full"] is False and "tests/test_docs.py" in got["files"] and "tests/test_all.py" in got["files"]
    assert "tests/test_other.py" not in got["files"]


def test_an_added_path_with_no_file_edges_selects_its_readers(tree):
    write_map(tree, dirs=DIRS)
    (tree / "docs/brand_new.md").write_text("n")
    got = pick(tree, ["docs/brand_new.md"])
    assert got["full"] is False and "tests/test_docs.py" in got["files"]


def test_a_sibling_prefix_does_not_select(tree):
    write_map(tree, dirs={"tests/test_docs.py": ["docs/"]})
    assert "tests/test_docs.py" not in pick(tree, ["docs2/x.md"])["files"]


def test_a_path_outside_the_directory_selects_only_the_root_reader(tree):
    write_map(tree, dirs=DIRS)
    got = pick(tree, ["README.md"])
    assert got["files"] == ["tests/test_a.py", "tests/test_all.py"]


def test_the_root_edge_is_selected_by_every_change(tree):
    write_map(tree, dirs={"tests/test_all.py": ["./"]})
    for path in ["README.md", "a/b/c.txt", "docs/x.md"]:
        assert "tests/test_all.py" in pick(tree, [path])["files"], path


def test_a_directory_edge_does_not_excuse_an_unmapped_production_file(tree):
    write_map(tree, dirs={"tests/test_all.py": ["./"]})
    got = pick(tree, ["skills/s/brand_new.py"])
    assert got["full"] is True and "no recorded dependents" in got["reason"]


def test_a_version_one_map_without_dirs_still_reads(tree):
    write_map(tree, version=1)
    got = pick(tree, ["skills/s/known.py"])
    # test_docs and test_all have no key in a map without dirs, so they fail closed (#2454)
    assert got["full"] is False and got["from_dirs"] == 0 and got["unmapped"] == 2
    assert got["files"] == ["tests/test_a.py", "tests/test_all.py", "tests/test_docs.py", "tests/test_other.py"]


def test_a_version_two_map_with_no_dirs_key_reads(tree):
    write_map(tree)
    assert pick(tree, ["skills/s/known.py"])["full"] is False


@pytest.mark.parametrize("version,dirs", [(3, {}), (2, []), (2, {"tests/test_all.py": "docs/"}),
                                           (2, {"tests/test_all.py": ["docs"]}), (2, {"tests/test_all.py": [3]}),
                                           (2, {"tests/test_all.py": ["/"]}), (2, {"tests/test_all.py": ["../x/"]})])
def test_an_unusable_map_is_a_full_run(tree, version, dirs):
    write_map(tree, version=version, dirs=dirs)
    got = pick(tree, ["docs/x.md"])
    assert got["full"] is True and "unreadable" in got["reason"]


def test_a_stale_version_two_map_is_a_full_run(tree):
    write_map(tree, dirs=DIRS, days=9)
    assert pick(tree, ["docs/x.md"])["full"] is True


def test_describe_reports_the_directory_count(tree):
    write_map(tree, dirs=DIRS)
    got = pick(tree, ["docs/x.md"])
    assert got["from_dirs"] == 2
    assert "(2 of them by a directory edge)" in at.describe(got, 0.1)
    write_map(tree, version=1)
    assert "(0 of them by a directory edge)" in at.describe(pick(tree, ["skills/s/known.py"]), 0.1)


def test_a_file_also_picked_by_a_file_edge_is_not_counted_as_a_directory_pick(tree):
    write_map(tree, dirs={"tests/test_other.py": ["skills/"]})
    got = pick(tree, ["skills/s/known.py"])
    assert got["from_map"] == 1 and got["from_dirs"] == 0


# ---- replay of the four known misses (small fixtures, shaped like #2433's KM1 to KM4) ----------------------------

KM_TESTS = ["tests/test_skill_structure.py", "tests/test_doc_links.py", "tests/test_readiness_exposure_scan.py",
            "tests/test_no_private_names.py", "tests/test_feature_landed.py", "tests/test_unattended_isolation.py",
            "tests/test_test_first_gate.py", "tests/test_planned_proof_1764.py", "tests/test_unrelated.py"]
UNIVERSE = [f"skills/sigma-loop/scripts/m{i}.py" for i in range(30)] + [f"skills/sigma-loop/scripts/x{i}.py" for i in range(10)] + [f"docs/d{i}.md" for i in range(30)] + \
    [f".sdlc/goals/g{i}.md" for i in range(30)] + ["CHANGELOG.md", "tests/test_planned_proof_1764.py"]


@pytest.fixture
def km_root(tmp_path):
    for name in KM_TESTS + ["tests/test_scripts.py"]:
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text("def test_x():\n    pass\n")
    return str(tmp_path)


def km_map(tmp_path):
    """Build a recorded map from what each test reads, through the real merge logic, over a fake tracked tree."""
    reads = {
        "tests/test_skill_structure.py": [p for p in UNIVERSE if p.startswith(("skills/", "docs/", "CHANGELOG"))],
        "tests/test_doc_links.py": [p for p in UNIVERSE if p.startswith(("docs/", ".sdlc/"))],
        "tests/test_readiness_exposure_scan.py": list(UNIVERSE),
        "tests/test_no_private_names.py": list(UNIVERSE),
        # reads 39 of the 40 scripts and misses m5.py's edge, as KM3's test did: a directory reader nonetheless
        "tests/test_feature_landed.py": [p for p in UNIVERSE if p.startswith("skills/sigma-loop/scripts/") and not p.endswith("/m5.py")],
        "tests/test_unattended_isolation.py": [p for p in UNIVERSE if p.startswith("skills/sigma-loop/scripts/")],
        "tests/test_scripts.py": [f"skills/sigma-loop/scripts/m{i}.py" for i in range(30)],   # 30 of 40: a plain file reader
        "tests/test_test_first_gate.py": ["skills/sigma-loop/scripts/m2.py"],
        "tests/test_unrelated.py": ["docs/d1.md"],
    }
    files, dirs = td.split_universe(reads, UNIVERSE)
    return files, dirs


@pytest.mark.parametrize("case,changed,expected", [
    ("KM1", ["CHANGELOG.md", "skills/sigma-loop/scripts/m2.py"], {"tests/test_skill_structure.py", "tests/test_test_first_gate.py"}),
    ("KM2", [".sdlc/goals/new1.md", ".sdlc/goals/new2.md"],
     {"tests/test_doc_links.py", "tests/test_readiness_exposure_scan.py", "tests/test_no_private_names.py"}),
    ("KM3", ["skills/sigma-loop/scripts/m5.py"], {"tests/test_feature_landed.py", "tests/test_unattended_isolation.py"}),
    ("KM4", ["tests/test_planned_proof_1764.py", "skills/sigma-loop/scripts/m6.py"],
     {"tests/test_readiness_exposure_scan.py", "tests/test_unattended_isolation.py"}),
])
def test_known_misses_are_caught(km_root, case, changed, expected):
    files, dirs = km_map(None)
    picked, why, _ = at._from_map(files, changed, "tools/test_deps.json", km_root, dirs)
    if picked is None:
        pytest.fail("%s refused: %s" % (case, why))
    assert expected <= picked, (case, expected - picked)
    assert "tests/test_unrelated.py" not in picked


def test_without_directory_edges_the_old_rule_misses_km2():
    files, dirs = km_map(None)
    flat = {t: set(files[t]) | set() for t in files}
    picked, _, _ = at._from_map(flat, [".sdlc/goals/new1.md"], "tools/test_deps.json", "/nonexistent", None)
    assert "tests/test_doc_links.py" not in picked      # the miss rule (a2) exists to close
