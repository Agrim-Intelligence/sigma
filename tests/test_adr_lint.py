"""#665: `architecture_doc.py lint <dir>` checks the decision records under `<dir>/decisions/`, and the standard page and
the scaffold describe them. Every lint test runs the DOCUMENTED gesture as a subprocess; only the unreadable-folder case,
which a root user cannot produce with file modes, calls `main` in process with `os.listdir` made to fail."""
import importlib.util
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "sigma-init" / "scripts" / "architecture_doc.py"
CLEAN = ROOT / "tests" / "fixtures" / "architecture_doc" / "clean" / "architecture.md"
DOC = ROOT / "docs" / "architecture-doc.md"
TEMPLATE = ROOT / "skills" / "sigma-init" / "architecture-templates" / "architecture.md.tmpl"

GOOD = "2026-01-02-use-kafka.md"
FRONT = {"status": "accepted", "statement": "We use Kafka.", "applies_to": "kafka"}


def _record(drop=(), **fields):
    values = dict(FRONT, **fields)
    lines = ["%s: %s" % (k, v) for k, v in values.items() if k not in drop]
    return "---\n" + "\n".join(lines) + "\n---\n\n# A decision\n"


def _system(tmp_path, records=(), name="sys"):
    folder = tmp_path / name
    (folder / "decisions").mkdir(parents=True)
    shutil.copy(CLEAN, folder / "architecture.md")
    for record_name, text in dict(records).items():
        (folder / "decisions" / record_name).write_text(text)
    return folder


def _lint(tmp_path, folder):
    cwd = tmp_path / "cwd"
    cwd.mkdir(exist_ok=True)
    proc = subprocess.run([sys.executable, str(SCRIPT), "lint", str(folder)], cwd=str(cwd), capture_output=True,
                          text=True, timeout=30, stdin=subprocess.DEVNULL)
    return proc.returncode, proc.stdout, proc.stderr


@pytest.mark.parametrize("bad", [
    "use-kafka.md", "2026-13-01-kafka.md", "2026-02-30-kafka.md", "2026-01-02-Kafka.md", "2026-01-02-use_kafka.md",
    "2026-01-02-use-kafka.txt", "2026-01-02-.md", "notes.md"])
def test_a_badly_named_entry_is_named_and_readme_and_dot_files_are_not(tmp_path, bad):
    folder = _system(tmp_path, {GOOD: _record(), "README.md": "# index\n", ".keep": ""})
    assert _lint(tmp_path, folder)[:2] == (0, "")
    (folder / "decisions" / bad).write_text(_record())
    rc, out, err = _lint(tmp_path, folder)
    assert rc == 1, (out, err)
    assert out.splitlines() == [out.strip()] and out.startswith("%s:0: [adr-name] " % (folder / "decisions" / bad)), out


@pytest.mark.parametrize("kind", ["directory", "symlink"])
def test_a_well_named_entry_that_is_not_a_regular_file_is_a_finding(tmp_path, kind):
    folder = _system(tmp_path, {GOOD: _record()})
    assert _lint(tmp_path, folder)[0] == 0
    entry = folder / "decisions" / "2026-01-03-other.md"
    if kind == "directory":
        entry.mkdir()
    else:
        entry.symlink_to(GOOD)
    rc, out, err = _lint(tmp_path, folder)
    assert rc == 1 and out.startswith("%s:0: [adr-name] " % entry), (rc, out, err)


@pytest.mark.parametrize("case", ["a-file", "leaves-the-directory", "dangling", "oversize-record"])
def test_a_decisions_folder_or_record_that_cannot_be_read_safely_exits_2(tmp_path, case):
    folder = _system(tmp_path, {GOOD: _record()})
    assert _lint(tmp_path, folder)[0] == 0
    records = folder / "decisions"
    if case == "oversize-record":
        (records / GOOD).write_text(_record() + "x" * (1024 * 1024))
    else:
        shutil.rmtree(records)
        if case == "a-file":
            records.write_text("no\n")
        elif case == "leaves-the-directory":
            (tmp_path / "outside").mkdir()
            records.symlink_to(tmp_path / "outside")
        else:
            records.symlink_to("nowhere")
    rc, out, err = _lint(tmp_path, folder)
    assert rc == 2 and str(records) in err, (rc, out, err)


def test_a_decisions_symlink_inside_the_directory_is_followed(tmp_path):
    folder = _system(tmp_path)
    (folder / "decisions").rmdir()
    (folder / "adr").mkdir()
    (folder / "decisions").symlink_to("adr")
    (folder / "adr" / GOOD).write_text(_record())
    assert _lint(tmp_path, folder)[0] == 0
    (folder / "adr" / "bad.md").write_text(_record())
    rc, out, _ = _lint(tmp_path, folder)
    assert rc == 1 and "[adr-name]" in out, out


def test_an_unlistable_decisions_folder_exits_2(tmp_path, monkeypatch, capsys):
    folder = _system(tmp_path, {GOOD: _record()})
    spec = importlib.util.spec_from_file_location("architecture_doc_665", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    argv = ["architecture_doc.py", "lint", str(folder), "--repo-root", str(tmp_path)]
    assert mod.main(argv) == 0

    def refuse(path):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(os, "listdir", refuse)
    assert mod.main(argv) == 2
    assert "unreadable" in capsys.readouterr().err


def test_records_are_checked_even_when_the_document_is_missing(tmp_path):
    folder = _system(tmp_path, {"bad.md": _record()})
    (folder / "architecture.md").unlink()
    rc, out, err = _lint(tmp_path, folder)
    assert rc == 1 and "[missing-file]" in out and "[adr-name]" in out, (rc, out, err)


@pytest.mark.parametrize("text, message", [
    ("# no fence\n", "no frontmatter"),
    ("\ufeff" + _record(), "no frontmatter"),
    (_record(status="final"), "status"),
    (_record(drop=("status",)), "status"),
    (_record(drop=("statement",)), "statement"),
    (_record(statement='""'), "statement"),
    (_record(statement="|"), "statement"),
    (_record(drop=("applies_to",)), "applies_to"),
    (_record(applies_to="[]"), "applies_to"),
    (_record(applies_to=""), "applies_to"),
    (_record(must_not=""), "must_not"),
    (_record(must_not="''"), "must_not"),
    (_record(must_not="|"), "must_not"),
    (_record(revisit_when=""), "revisit_when"),
    (_record(revisit_when=">-"), "revisit_when"),
])
def test_a_record_with_bad_frontmatter_is_a_finding(tmp_path, text, message):
    folder = _system(tmp_path, {GOOD: _record(must_not="No RabbitMQ.", revisit_when="At 10x load.")})
    assert _lint(tmp_path, folder)[:2] == (0, "")
    (folder / "decisions" / GOOD).write_text(text, encoding="utf-8")
    rc, out, err = _lint(tmp_path, folder)
    assert rc == 1, (out, err)
    assert out.startswith("%s:1: [adr-frontmatter] " % (folder / "decisions" / GOOD)) and message in out, out


@pytest.mark.parametrize("applies_to", [
    "everything", "kafka, redis", "[kafka, redis]", pytest.param("\n  - kafka\n  - redis", id="indented-block-list"),
    "\n- kafka"])
def test_every_applies_to_form_passes_and_the_optional_fields_may_be_absent(tmp_path, applies_to):
    folder = _system(tmp_path, {GOOD: _record(applies_to=applies_to)})
    assert _lint(tmp_path, folder)[:2] == (0, "")
    (folder / "decisions" / GOOD).write_text(_record(applies_to="\nstatus_note: x"))
    assert _lint(tmp_path, folder)[0] == 1


def test_the_standard_states_the_record_format_and_the_limits():
    text = DOC.read_text(encoding="utf-8")
    flat = " ".join(text.split())
    for needle in ("## Decision records", "YYYY-MM-DD-<slug>.md", "MADR", "`statement`", "`must_not`", "`applies_to`",
                   "`revisit_when`", "`proposed`", "`accepted`", "`superseded`", "`deprecated`",
                   "Only the default branch binds", "outside `work.py pr`", "service repository",
                   "`adopt`, `trial`, `assess` and `hold`", "new dependency", "synchronous or asynchronous",
                   "`adr-name`", "`adr-frontmatter`"):
        assert needle in flat, needle
    rules = text.split("## Enforcing the rules", 1)[1]
    entry = [line for line in rules.splitlines() if line.startswith("4. ")]
    assert entry and entry[0].endswith("Enforced by: review"), entry


def test_the_scaffold_has_the_ring_column_and_the_decisions_pointer():
    text = TEMPLATE.read_text(encoding="utf-8")
    assert "| Container | Technology | Ring |" in text
    assert "`decisions/`" in text.split("## Decisions", 1)[1].split("##", 1)[0]
