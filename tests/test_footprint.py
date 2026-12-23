"""#544: the pure rules of `footprint.py` -- settings, the dossier parser, literal matching, order."""
import json
import pathlib
import subprocess
import sys

import pytest

S = pathlib.Path(__file__).resolve().parent.parent / "skills" / "sigma-loop" / "scripts"


def _mod(name="footprint"):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, S / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


fp = _mod()


def _doc(paths=(), contracts=(), tail=""):
    return ("# d\n\n## Footprint\nblast_radius:\n%scontracts:\n%s%s"
            % ("".join("- %s\n" % p for p in paths), "".join("- %s\n" % c for c in contracts), tail))


def test_settings_are_strict():
    assert fp.settings({}) == {"mode": "shadow", "share": "none", "shared": ["CHANGELOG.md"]}
    assert fp.settings({"contention": {"mode": "on", "share": "comment"}})["share"] == "comment"
    assert fp.settings({"contention": {"mode": "off"}})["mode"] == "off"
    assert fp.settings({"contention": "on"})["mode"] == "shadow"
    assert fp.settings({"contention": {"shared_files": []}})["shared"] == []


@pytest.mark.parametrize("value", ["On", "ON", " on", "true", True, 1, "Off "])
def test_typo_is_shadow(value):
    assert fp.settings({"contention": {"mode": value}})["mode"] == "shadow"


@pytest.mark.parametrize("value", ["Comment", "yes", True])
def test_share_typo_is_none(value):
    assert fp.settings({"contention": {"share": value}})["share"] == "none"


def test_parser_reads_the_last_section():
    text = _doc(["old.py"]) + "\n## Other\n- x\n" + _doc(["a/b.py", "docs/", "x[1].py"], ["cli:loop.py-next"],
                                                            "\n## Reuse\n- nope\n")
    found, why = fp.parse_footprint(text)
    assert why == "" and found == {"paths": ["a/b.py", "docs/", "x[1].py"], "contracts": ["cli:loop.py-next"]}


def test_no_section_or_no_entries_is_no_list():
    assert fp.parse_footprint("# d\n") == (None, "")
    assert fp.parse_footprint(_doc()) == (None, "")


@pytest.mark.parametrize("paths,contracts", [
    (["a/../b"], []), (["/etc/passwd"], []), (["a b.py"], []), (["src/*.py"], []), (["a?.py"], []),
    (["."], []), (["./"], []), ([], ["has space"]), ([], ["x" * 201]),
    (["f%d" % i for i in range(201)], []),
])
def test_parser_rejects(paths, contracts):
    found, why = fp.parse_footprint(_doc(paths, contracts))
    assert found is None and why


def test_two_hundred_entries_are_accepted():
    found, why = fp.parse_footprint(_doc(["f%d" % i for i in range(200)]))
    assert why == "" and len(found["paths"]) == 200


def test_oversize_dossier_is_no_list(tmp_path, capsys):
    d = tmp_path / ".sdlc"
    (d / "research").mkdir(parents=True)
    (d / "research" / "5.md").write_text(_doc(["a.py"]) + "#" * (1024 * 1024 + 1))
    assert fp.declared(str(d), "5") is None
    assert "over 1 MiB" in capsys.readouterr().err


def test_slugged_dossier_is_read(tmp_path):
    import os
    d = tmp_path / ".sdlc"
    (d / "research").mkdir(parents=True)
    old = d / "research" / "5-first.md"
    old.write_text(_doc(["a.py"]))
    newest = d / "research" / "5-second-notes.md"
    newest.write_text("# no section here\n")
    os.utime(old, (1000, 1000))
    assert fp.declared(str(d), "5")["paths"] == ["a.py"]


def _f(paths=(), contracts=()):
    return {"paths": list(paths), "contracts": list(contracts)}


def test_match_is_literal():
    assert fp.overlap(_f(["app/[id]/page.tsx"]), _f(["app/[id]/page.tsx"]), []) == "app/[id]/page.tsx"
    assert fp.overlap(_f(["app/[id]/page.tsx"]), _f(["app/i/page.tsx"]), []) is None
    assert fp.overlap(_f(["a dir/x y.py"]), _f(["a dir/"]), []) == "a dir/x y.py"
    assert fp.overlap(_f(["./src/"]), _f(["src/a.py"]), []) == "src/a.py"
    assert fp.overlap(_f(["src/a.py"]), _f(["src/ab.py"]), []) is None


def test_same_contract_holds():
    assert fp.overlap(_f(["a"], ["cli:x"]), _f(["b"], ["cli:x"]), []) == "cli:x"
    assert fp.overlap(_f(["a"], ["cli:x"]), _f(["b"], ["cli:y"]), []) is None


def test_only_shared_files_no_hold():
    both = _f(["CHANGELOG.md", "a.py"])
    assert fp.overlap(both, _f(["CHANGELOG.md"]), ["CHANGELOG.md"]) is None
    assert fp.overlap(both, _f(["CHANGELOG.md", "a.py"]), ["CHANGELOG.md"]) == "a.py"


def test_shared_entry_spellings(capsys):
    assert fp.overlap(_f(["CHANGELOG.md"]), _f(["CHANGELOG.md"]), ["./CHANGELOG.md"]) is None
    assert fp.overlap(_f(["docs/a.md", "docs"]), _f(["docs/a.md"]), ["docs/"]) is None
    assert fp.overlap(_f(["docs"]), _f(["docs/a.md"]), ["docs/a.md"]) is None      # a broader parent stays
    assert fp.overlap(_f(["docs/"]), _f(["docs/b.md"]), ["docs/a.md"]) == "docs/b.md"
    assert fp.overlap(_f(["x.py"]), _f(["x.py"]), ["*.py"]) == "x.py"
    assert "ignored" in capsys.readouterr().err


def test_shared_entry_never_hides_contract():
    assert fp.overlap(_f([], ["CHANGELOG.md"]), _f([], ["CHANGELOG.md"]), ["CHANGELOG.md"]) == "CHANGELOG.md"


def _first(rule, cleared, rival, mine):
    return fp.rival_goes_first(rule, cleared, fp.order_key(*rival), fp.order_key(*mine))


def test_order_table():
    assert _first("pick", False, (None, "9"), (1, "1"))
    assert _first("plan", True, (5, "9"), (1, "1"))                 # cleared wins although later
    assert _first("plan", False, (1, "9"), (5, "1"))                # earlier uncleared wins
    assert not _first("plan", False, (5, "1"), (1, "9"))
    assert _first("merge", True, (1, "9"), (5, "1"))
    assert not _first("merge", False, (1, "9"), (5, "1"))           # merge ignores a waiting rival
    assert not _first("merge", True, (9, "9"), (5, "1"))            # an earlier goal merges
    assert _first("resume", False, (1, "9"), (5, "1"))
    assert not _first("resume", True, (9, "9"), (5, "1"))


def test_accepted_beats_number():
    assert _first("merge", True, (1, "900"), (5, "3"))
    assert not _first("merge", True, (5, "3"), (1, "900"))


def test_recordless_rival_is_last():
    assert not _first("plan", False, (None, "1"), (5, "900"))
    assert not _first("merge", False, (None, "1"), (5, "900"))
    assert fp.order_key(None, "1") > fp.order_key(10 ** 12, "900")


def test_write_never_takes_cleared_back(tmp_path):
    d = str(tmp_path / ".sdlc")
    rec = {}
    mine = _f(["a.py"])
    fp._write_mine(d, "3", rec, mine, [], True)
    fp._write_mine(d, "3", rec, mine, [], False)
    assert fp.load_record(d, "3")["cleared"] is True and json.dumps(rec)


def test_a_huge_diff_is_published_as_parent_directories():
    block = {"blast_radius": ["a"], "contracts": [], "cleared": False,
             "diff": ["pkg/sub%d/file%05d.py" % (i % 7, i) for i in range(4000)] + ["top.py"]}
    body = fp._render(block)
    assert len(body) <= fp.MAX_COMMENT_CHARS
    assert "pkg/sub1/" in block["diff"] and "top.py" in block["diff"]


# ------------------------------------------------------------------ #708: `phase_report.py start plan` has no entry guard

def _linked(tmp_path, rel, target):
    d = tmp_path / ".sdlc"
    link = d / rel
    link.parent.mkdir(parents=True)
    link.symlink_to(target)
    return str(d)


@pytest.mark.parametrize("name", [fp.LOG, fp.META])
def test_shadow_log_never_writes_through_a_link(tmp_path, capsys, name):
    outside = tmp_path / "outside"
    d = _linked(tmp_path, "state/" + name, outside)
    fp._log(d, "1", "plan", [], "shadow")
    assert not outside.exists() and "symlink" in capsys.readouterr().err


@pytest.mark.parametrize("rel", ["state/footprints", "state/footprints/1.json"])
def test_record_never_writes_through_a_link(tmp_path, rel):
    outside = tmp_path / "outside"
    if rel.endswith("footprints"):
        outside.mkdir()
    d = _linked(tmp_path, rel, outside)
    with pytest.raises(OSError, match="symlink"):
        fp.save_record(d, "1", {})
    assert not outside.is_file() and not list(outside.glob("*"))


def test_prune_never_deletes_through_a_link(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "old.json").write_text("{}")
    d = _linked(tmp_path, "state/footprints", outside)
    with pytest.raises(OSError, match="symlink"):
        fp._prune(d, set(), 10 ** 12)
    assert (outside / "old.json").exists()


def test_comment_cache_never_writes_through_a_link(tmp_path):
    outside = tmp_path / "outside"
    d = _linked(tmp_path, "state/footprints/_comments.cache", outside)

    class Source:
        def fetch_comments_strict(self, goal):
            return {"comments": []}

    with pytest.raises(OSError, match="symlink"):
        fp._comment_for_pick(d, Source(), "1", 1.0, {})
    assert not outside.exists()


def test_allow_cli_refuses_a_linked_state_tree(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    d = _linked(tmp_path, "state/footprints", outside)
    done = subprocess.run([sys.executable, str(S / "footprint.py"), "allow", d, "1", "--with", "2", "--reason", "r"],
                          capture_output=True, text=True)
    assert done.returncode == 2 and "symlink" in done.stderr and not list(outside.glob("*"))
