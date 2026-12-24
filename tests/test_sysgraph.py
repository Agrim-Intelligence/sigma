"""#663: the system graph fragment schema and `sysgraph.py validate`.

`SYSGRAPH_TREE` (env) points the whole suite at another tree holding
`skills/sigma-kg/scripts/sysgraph.py`, `skills/sigma-kg/schema/`, `docs/system-graph.md` and
`tests/fixtures/sysgraph/`. Unset, it is the real repo. The controls (a deliberately broken
copy of the script, in a scratch tree) use it; the mutants themselves are never committed.
Negative fixtures are derived in-test from `valid.json`, `valid-1.1.json` or `valid-1.2.json` so each fails
exactly one clause.
"""
import ast
import copy
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
TREE = Path(os.environ.get("SYSGRAPH_TREE") or REPO)
SCRIPT = TREE / "skills" / "sigma-kg" / "scripts" / "sysgraph.py"
SCHEMA = TREE / "skills" / "sigma-kg" / "schema" / "sysgraph.v1.json"
DOC = TREE / "docs" / "system-graph.md"
FIX = TREE / "tests" / "fixtures" / "sysgraph"
ENV = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")


def run(*args, cwd=None, script=None):
    return subprocess.run([sys.executable, str(script or SCRIPT)] + [str(a) for a in args],
                          capture_output=True, text=True, cwd=str(cwd or TREE), env=ENV, timeout=120)


def load_module():
    spec = importlib.util.spec_from_file_location("sysgraph_under_test", str(SCRIPT))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def valid():
    return json.loads((FIX / "valid.json").read_text())


def put(tmp_path, obj, name="f.json"):
    p = tmp_path / name
    p.write_text(obj if isinstance(obj, str) else json.dumps(obj))
    return p


def check(tmp_path, d):
    return run("validate", put(tmp_path, d))


def one_finding(r, *needles):
    assert r.returncode == 1, r.stdout + r.stderr
    assert "findings: 1" in r.stdout, r.stdout
    for n in needles:
        assert n in r.stdout, (n, r.stdout)


# ---------------------------------------------------------------- valid / AC-1
def test_valid_fragment_exit_0():
    r = run("validate", FIX / "valid.json")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "valid: 5 nodes, 5 edges, 1 dangling endpoints" in r.stdout


def test_dangling_endpoints_valid_and_counted(tmp_path):
    d = valid()
    d["edges"][0]["to"] = "Service:elsewhere"
    r = run("validate", put(tmp_path, d))
    assert r.returncode == 0 and "2 dangling endpoints" in r.stdout


def test_no_evidence_edge_named_exit_1():
    r = run("validate", FIX / "no-evidence.json")
    assert r.returncode == 1
    assert "edges[1] (publishes Service:billing -> Topic:invoices): no evidence" in r.stdout


@pytest.mark.parametrize("value", [[], {}, None, "x", [{}] * 9])
def test_evidence_clauses(tmp_path, value):
    d = valid()
    d["edges"][1]["evidence"] = value
    r = check(tmp_path, d)
    assert r.returncode == 1
    assert "edges[1] (publishes Service:billing -> Topic:invoices)" in r.stdout
    if value != [{}] * 9:
        assert "no evidence" in r.stdout or "evidence" in r.stdout


def test_too_many_evidence_entries_is_one_finding(tmp_path):
    d = valid()
    d["edges"][1]["evidence"] = [d["edges"][0]["evidence"][0]] * 9
    one_finding(check(tmp_path, d), "edges[1]", "at most 8")


def _set(edge, ev, k, v):
    def f(d):
        d["edges"][edge]["evidence"][ev][k] = v
    return f


def _del(edge, ev, k):
    def f(d):
        del d["edges"][edge]["evidence"][ev][k]
    return f


EVIDENCE_CASES = [
    ("missing-source", _del(0, 0, "source"), "edges[0].evidence[0]", '"source"'),
    ("missing-extracted-at", _del(0, 0, "extracted_at"), "edges[0].evidence[0]", '"extracted_at"'),
    ("missing-confidence", _del(0, 0, "confidence"), "edges[0].evidence[0]", '"confidence"'),
    ("contract-missing-file", _del(0, 1, "file"), "edges[0].evidence[1]", '"file"'),
    ("contract-missing-line", _del(0, 1, "line"), "edges[0].evidence[1]", '"line"'),
    ("static-line-zero", _set(0, 0, "line", 0), "edges[0].evidence[0]", '"line"'),
    ("static-line-bool", _set(0, 0, "line", True), "edges[0].evidence[0]", '"line"'),
    ("url-only", _del(1, 0, "version"), "edges[1].evidence[0]", "anchor"),
    ("version-only", _del(1, 0, "url"), "edges[1].evidence[0]", "anchor"),
    ("bad-commit", _set(0, 0, "commit", "ABCDEF"), "edges[0].evidence[0]", '"commit"'),
    ("bad-enum-confidence", _set(0, 0, "confidence", "maybe"), "edges[0].evidence[0]", "maybe"),
    ("bad-enum-source", _set(0, 0, "source", "oracle"), "edges[0].evidence[0]", "oracle"),
    ("bad-timestamp", _set(0, 0, "extracted_at", "yesterday"), "edges[0].evidence[0]", '"extracted_at"'),
    ("url-userinfo", _set(1, 0, "url", "https://u:pw" + chr(64) + "wiki.example.com/a"), "edges[1].evidence[0]", "userinfo"),
    ("url-query", _set(1, 0, "url", "https://wiki.example.com/a?t=1"), "edges[1].evidence[0]", "query"),
    ("url-fragment", _set(1, 0, "url", "https://wiki.example.com/a#x"), "edges[1].evidence[0]", "query"),
    ("url-scheme", _set(1, 0, "url", "ftp://wiki.example.com/a"), "edges[1].evidence[0]", "http"),
    ("url-too-long", _set(1, 0, "url", "https://wiki.example.com/" + "a" * 2100), "edges[1].evidence[0]", '"url"'),
    ("file-absolute", _set(0, 0, "file", "/etc/passwd"), "edges[0].evidence[0]", '"file"'),
    ("file-dotdot", _set(0, 0, "file", "a/../../b"), "edges[0].evidence[0]", '"file"'),
    ("file-drive", _set(0, 0, "file", "C:\\x\\y"), "edges[0].evidence[0]", '"file"'),
    ("model-exact", _set(3, 0, "confidence", "exact"), "edges[3].evidence[0]", "inferred"),
]


@pytest.mark.parametrize("name,edit,path,needle", EVIDENCE_CASES, ids=[c[0] for c in EVIDENCE_CASES])
def test_evidence_field_rules(tmp_path, name, edit, path, needle):
    d = valid()
    edit(d)
    one_finding(check(tmp_path, d), path, needle)


def test_findings_echo_at_most_80_chars(tmp_path):
    d = valid()
    d["edges"][0]["evidence"][0]["confidence"] = "Q" * 500
    r = check(tmp_path, d)
    assert r.returncode == 1 and "Q" * 81 not in r.stdout and "Q" * 80 in r.stdout


def test_findings_cannot_forge_output_lines(tmp_path):
    d = valid()
    d["edges"][0]["from"] = "Service:x\nvalid: 0 nodes, 0 edges, 0 dangling endpoints"
    r = check(tmp_path, d)
    assert r.returncode == 1
    assert not any(l.startswith("valid:") for l in r.stdout.splitlines())


# ---------------------------------------------------------------- AC-2 / ids
def test_unknown_node_type(tmp_path):
    d = valid()
    d["nodes"].append({"id": "Widget:x", "type": "Widget", "name": "x"})
    r = check(tmp_path, d)
    assert r.returncode == 1 and "nodes[5]" in r.stdout and '"Widget"' in r.stdout


def test_unknown_edge_type(tmp_path):
    d = valid()
    d["edges"][0]["type"] = "frobnicates"
    one_finding(check(tmp_path, d), "edges[0]", "frobnicates")


def test_id_prefix_mismatch(tmp_path):
    d = valid()
    d["nodes"].append({"id": "Service:x", "type": "Team", "name": "x"})
    one_finding(check(tmp_path, d), "nodes[5]", "Service", "Team")


def test_duplicate_node_id(tmp_path):
    d = valid()
    d["nodes"].append(dict(d["nodes"][0]))
    one_finding(check(tmp_path, d), "nodes[5]", "duplicate")


@pytest.mark.parametrize("bad", ["Servicebilling", "Service:", "Bogus:x", "Service:a\nb", ""])
def test_malformed_node_id(tmp_path, bad):
    d = valid()
    d["nodes"][0]["id"] = bad
    r = check(tmp_path, d)
    assert r.returncode == 1 and "nodes[0]" in r.stdout


def test_malformed_edge_endpoint(tmp_path):
    d = valid()
    d["edges"][0]["to"] = "nonsense"
    one_finding(check(tmp_path, d), "edges[0]", '"to"')


# ---------------------------------------------------------------- AC-3 versions
def with_version(tmp_path, v):
    d = valid()
    if v is KeyError:
        del d["sysgraph_version"]
    else:
        d["sysgraph_version"] = v
    return check(tmp_path, d)


def test_unsupported_major_stops_validation(tmp_path):
    d = valid()
    d["sysgraph_version"] = "2.0"
    del d["edges"][0]["evidence"]
    r = check(tmp_path, d)
    assert r.returncode == 1
    assert 'sysgraph_version "2.0": unsupported major 2 (this reader supports: 1)' in r.stdout
    assert "edges[" not in r.stdout


def test_higher_minor_accepted_with_warning(tmp_path):
    r = with_version(tmp_path, "1.9")
    assert r.returncode == 0 and "1.9" in r.stderr and "warn" in r.stderr.lower()


@pytest.mark.parametrize("v", ["10.0", "01.0", "1", "", 1.0, None, "1.0.0", "1.x", " 1.0", "1" * 400 + ".0", KeyError])
def test_bad_versions_refused(tmp_path, v):
    r = with_version(tmp_path, v)
    assert r.returncode == 1
    assert "sysgraph_version" in r.stdout
    assert "edges[" not in r.stdout


def test_library_load_fragment_refuses_naming_version(tmp_path):
    m = load_module()
    d = valid()
    d["sysgraph_version"] = "3.1"
    with pytest.raises(m.VersionError) as e:
        m.load_fragment(put(tmp_path, d))
    assert '"3.1"' in str(e.value) and "3" in str(e.value)


def test_load_schema_never_builds_path_from_unvalidated_input(tmp_path):
    m = load_module()
    for bad in ("../../etc/passwd", "1/../1", 2, -1, True, None, "1"):
        with pytest.raises(ValueError):
            m.load_schema(bad)
    with pytest.raises(m.InputError):
        m.load_schema(1, schema_dir=tmp_path)


def test_missing_schema_file_exit_2(tmp_path):
    lone = tmp_path / "skills" / "sigma-kg" / "scripts"
    lone.mkdir(parents=True)
    (lone / "sysgraph.py").write_text(SCRIPT.read_text())
    r = run("validate", FIX / "valid.json", script=lone / "sysgraph.py")
    assert r.returncode == 2 and "sysgraph.v1.json" in r.stderr


def test_header_rules(tmp_path):
    d = valid()
    del d["repo"]
    one_finding(check(tmp_path, d), '"repo"')
    d = valid()
    d["nodes"] = {}
    one_finding(check(tmp_path, d), '"nodes"')
    d = valid()
    d["edges"] = "x"
    one_finding(check(tmp_path, d), '"edges"')
    r = check(tmp_path, [])
    assert r.returncode == 1 and "object" in r.stdout


# ---------------------------------------------------------------- input handling
def test_not_json_truncated_baduft8_directory_missing_exit_2(tmp_path):
    cases = {
        "not-json.txt": b"this is not json",
        "truncated.json": (FIX / "valid.json").read_bytes()[:200],
        "bad-utf8.bin": b'{"a": "\xff\xfe"}',
    }
    for name, data in cases.items():
        p = tmp_path / name
        p.write_bytes(data)
        r = run("validate", p)
        assert r.returncode == 2 and name in r.stderr, (name, r.stderr)
    r = run("validate", tmp_path)
    assert r.returncode == 2 and tmp_path.name in r.stderr
    r = run("validate", tmp_path / "nope.json")
    assert r.returncode == 2 and "nope.json" in r.stderr


def test_deeply_nested_json_exit_2(tmp_path):
    p = tmp_path / "deep.json"
    p.write_text("[" * 200000 + "]" * 200000)
    r = run("validate", p)
    assert r.returncode == 2 and "deep.json" in r.stderr


def test_max_bytes_refuses_with_size():
    size = (FIX / "valid.json").stat().st_size
    r = run("validate", FIX / "valid.json", "--max-bytes", "10")
    assert r.returncode == 2 and str(size) in r.stderr


def test_max_bytes_override_up_and_bad_value():
    assert run("validate", FIX / "valid.json", "--max-bytes", "1000000").returncode == 0
    for bad in ("x", "0", "-5"):
        assert run("validate", FIX / "valid.json", "--max-bytes", bad).returncode == 2


def test_usage_errors_exit_2():
    assert run().returncode == 2
    assert run("bogus").returncode == 2
    assert run("validate").returncode == 2


def test_output_bounded_to_100_lines(tmp_path):
    d = valid()
    bad = copy.deepcopy(d["edges"][1])
    del bad["evidence"]
    d["edges"] = [copy.deepcopy(bad) for _ in range(250)]
    r = check(tmp_path, d)
    assert r.returncode == 1
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith("edges[")]
    assert len(lines) == 100
    assert "… and 150 more" in r.stdout and "findings: 250" in r.stdout


def test_version_verb():
    r = run("version")
    assert r.returncode == 0 and "supported majors: 1" in r.stdout and "1.2" in r.stdout


@pytest.mark.parametrize("flag", ["-h", "--help"])
def test_help_exit_0_usage(flag):
    r = run(flag, cwd=REPO)
    assert r.returncode == 0 and "usage" in r.stdout.lower()


# ---------------------------------------------------------------- D-6 premise
def test_premise_eligible():
    m = load_module()
    d = valid()
    model_only = d["edges"][3]
    both = copy.deepcopy(model_only)
    both["evidence"].append(d["edges"][1]["evidence"][0])
    assert m.premise_eligible(model_only) is False
    assert m.premise_eligible(both) is True
    assert m.premise_eligible({"type": "calls"}) is False
    assert m.premise_eligible({"evidence": []}) is False
    assert m.premise_eligible({"evidence": "x"}) is False
    assert m.premise_eligible(d["edges"][0]) is True


def test_library_validate_returns_findings():
    m = load_module()
    schema = m.load_schema(1)
    assert m.validate(valid(), schema) == []
    d = valid()
    del d["edges"][0]["evidence"]
    assert len(m.validate(d, schema)) == 1


# ---------------------------------------------------------------- seams
def test_imports_only_stdlib_allowlist():
    tree = ast.parse(SCRIPT.read_text())
    seen = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            seen |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            seen.add((n.module or "").split(".")[0])
    # importlib: `query` loads its sibling graph_query.py when it is asked for, never for `validate` (#681).
    assert seen <= {"json", "os", "re", "sys", "pathlib", "importlib"}, seen


def test_no_network_attempted(monkeypatch, capsys):
    import socket

    def boom(*a, **k):
        raise AssertionError("network attempted")
    monkeypatch.setattr(socket, "socket", boom)
    m = load_module()
    assert m.main(["validate", str(FIX / "valid.json")]) == 0


def test_script_parses_as_py39():
    ast.parse(SCRIPT.read_text(), feature_version=(3, 9))


# ---------------------------------------------------------------- docs / AC-4, AC-5
def schema_doc():
    return json.loads(SCHEMA.read_text())


def test_schema_file_loads_and_matches_vocabulary_counts():
    s = schema_doc()
    assert s["sysgraph_version"] == "1.2"
    assert s["node_types"] == NODE_TYPES_1_0 + NEW_NODE_TYPES + NEW_NODE_TYPES_1_2
    assert s["edge_types"] == EDGE_TYPES_1_0 + list(NEW_EDGE_TYPES) + NEW_EDGE_TYPES_1_2


def test_docs_name_every_type_and_field():
    s = schema_doc()
    text = DOC.read_text()
    names = (s["node_types"] + s["edge_types"] + s["evidence"]["fields"]
             + s["evidence"]["confidence"] + list(s["evidence"]["sources"]) + s["header"])
    for rules in s.get("attributes", {}).values():
        for attribute, rule in rules.items():
            names += [attribute] + rule.get("values", [])
    missing = [n for n in names if "`%s`" % n not in text]
    assert not missing, missing
    assert "not JSON Schema" in text


def documented_gesture():
    found = re.findall(r"^python3 skills/sigma-kg/scripts/sysgraph\.py validate <file>$",
                       DOC.read_text(), re.M)
    assert len(found) == 1, found
    assert "--" not in found[0]
    return found[0]


def test_documented_gesture_red_on_stripped_fixture():
    g = documented_gesture()
    red = subprocess.run(shlex.split(g.replace("<file>", "tests/fixtures/sysgraph/no-evidence.json")),
                         capture_output=True, text=True, cwd=str(TREE), env=ENV, timeout=120)
    assert red.returncode == 1, red.stdout + red.stderr
    assert "edges[1] (publishes Service:billing -> Topic:invoices): no evidence" in red.stdout
    green = subprocess.run(shlex.split(g.replace("<file>", "tests/fixtures/sysgraph/valid.json")),
                           capture_output=True, text=True, cwd=str(TREE), env=ENV, timeout=120)
    assert green.returncode == 0, green.stdout + green.stderr


def one_finding_both_ways(tmp_path, d, *needles):
    """`one_finding` through `run`, then again through the gesture the docs give."""
    one_finding(check(tmp_path, d), *needles)
    gesture = documented_gesture().replace("<file>", shlex.quote(str(tmp_path / "f.json")))
    one_finding(subprocess.run(shlex.split(gesture), capture_output=True, text=True, cwd=str(TREE), env=ENV,
                               timeout=120), *needles)


# ---------------------------------------------------------------- 1.1 (#1981): decisions, goals, files
NODE_TYPES_1_0 = ["Service", "Repo", "Team", "Endpoint", "Topic", "Schema", "Datastore", "Function", "Feature",
                  "BusinessRule", "ADR"]
EDGE_TYPES_1_0 = ["exposes", "calls", "publishes", "consumes", "implemented_by", "reads", "writes", "realised_by",
                  "enforced_in", "governs", "owned_by"]
NEW_NODE_TYPES = ["PDR", "GoalDecision", "Goal", "File"]
NEW_EDGE_TYPES = ("supersedes", "decided_in", "planned", "changed", "reused", "part_of", "blocked_by", "imports",
                  "contains", "tested_by")
DECISIONS = ["ADR", "PDR", "GoalDecision"]
CODE = ["File", "Function"]
#: The expected endpoint sets, written out here so that a narrowed or widened schema set fails.
ENDPOINTS = {
    "supersedes": (DECISIONS, DECISIONS),
    "decided_in": (["GoalDecision"], ["Goal"]),
    "planned": (["Goal"], ["File"]),
    "changed": (["Goal"], ["File"]),
    "reused": (["Goal"], ["Function", "File"]),
    "part_of": (["Goal"], ["Goal", "Feature"]),
    "blocked_by": (["Goal"], ["Goal", "Feature"]),
    "imports": (CODE, CODE),
    "contains": (CODE, ["Function"]),
    "tested_by": (CODE, CODE),
}
INTENT_EDGES = ["governs", "supersedes", "decided_in", "planned", "addresses", "constrains", "refines"]


def _attr(kind, required=False, values=None):
    rule = {"kind": kind, "required": required}
    if values:
        rule["values"] = values
    return rule


STATUSES = ["proposed", "accepted", "superseded", "deprecated"]
#: The expected attribute table, written out here so that a dropped or changed schema row fails.
ATTRIBUTES = {
    "ADR": {"status": _attr("enum", values=STATUSES), "date": _attr("date"), "statement": _attr("text"),
            "must_not": _attr("text"), "revisit_when": _attr("text"), "rejected_options": _attr("texts")},
    "PDR": {"status": _attr("enum", True, STATUSES), "date": _attr("date"), "statement": _attr("text", True),
            "must_not": _attr("text", True), "revisit_when": _attr("text"), "rejected_options": _attr("texts")},
    "GoalDecision": {"how": _attr("enum", True, ["autonomous", "human", "imported"]),
                     "status": _attr("enum", values=STATUSES), "date": _attr("date"), "choice": _attr("text"),
                     "reason": _attr("text")},
    "Goal": {"state": _attr("enum", values=["open", "closed"])},
}

# 1.2 (#2508): requirement and quality nodes, kept beside the 1.1 tables so the 1.1 cases stay as they are.
NEW_NODE_TYPES_1_2 = ["Requirement", "QualityAttribute", "QualityScenario"]
NEW_EDGE_TYPES_1_2 = ["addresses", "constrains", "refines"]
ENDPOINTS_1_2 = {
    "addresses": (["ADR"], ["QualityScenario", "Requirement"]),
    "constrains": (["QualityScenario"], ["Service", "Endpoint", "Datastore", "Topic"]),
    "refines": (["QualityScenario"], ["QualityAttribute"]),
}
SCENARIO_OPTIONAL = ["source", "stimulus", "environment", "response"]
ATTRIBUTES_1_2 = {
    "Requirement": {"statement": _attr("text", True)},
    "QualityScenario": dict({name: _attr("text") for name in SCENARIO_OPTIONAL},
                            response_measure=_attr("measure", True)),
}
SLUGS = ["performance_efficiency", "compatibility", "interaction_capability", "reliability", "security",
         "maintainability", "flexibility", "safety", "observability", "data_retention_privacy", "cost"]
REQ = "Requirement:billing#12/FR-1"
SCENARIO_A = "QualityScenario:billing#12/retry-recovers"
SCENARIO_B = "QualityScenario:billing#12/send-latency"
ADR_12 = "ADR:billing/2026-12-24-retry-policy"

ADR_OLD, ADR_NEW = "ADR:billing/2026-10-01-queue", "ADR:billing/2026-11-01-stream"
PDR_OLD, PDR_NEW = "PDR:billing/2026-09-01-card-data", "PDR:billing/2026-12-01-no-card-data"
GD_OLD = "GoalDecision:billing/20261201T090000-0a1b2c3d"
GD_NEW = "GoalDecision:billing/20261202T090000-4e5f6a7b"
GOAL = "Goal:billing#12"
OF_TYPE = {"ADR": ADR_NEW, "PDR": PDR_NEW, "GoalDecision": GD_NEW, "Goal": GOAL,
           "File": "File:billing/src/billing/client.py", "Function": "Function:billing/client.send",
           "Feature": "Feature:invoicing"}
PAIRS = {"ADR": (ADR_OLD, ADR_NEW), "PDR": (PDR_OLD, PDR_NEW), "GoalDecision": (GD_OLD, GD_NEW)}


def valid11():
    return json.loads((FIX / "valid-1.1.json").read_text())


def node(d, nid):
    found = [(i, n) for i, n in enumerate(d["nodes"]) if n["id"] == nid]
    assert len(found) == 1, nid
    return found[0]


def edge(d, etype, src, dst):
    d["edges"].append({"type": etype, "from": src, "to": dst, "evidence": [dict(d["edges"][0]["evidence"][0])]})


def drop_supersedes(d, target):
    before = len(d["edges"])
    d["edges"] = [e for e in d["edges"] if not (e["type"] == "supersedes" and e["to"] == target)]
    assert len(d["edges"]) == before - 1


def test_v11_fixture_valid():
    r = run("validate", FIX / "valid-1.1.json")
    assert r.returncode == 0, r.stdout + r.stderr
    d = valid11()
    assert "valid: %d nodes, %d edges, 0 dangling endpoints" % (len(d["nodes"]), len(d["edges"])) in r.stdout
    assert set(NEW_NODE_TYPES) <= {n["type"] for n in d["nodes"]}
    assert set(NEW_EDGE_TYPES) | {"governs"} <= {e["type"] for e in d["edges"]}
    assert run("validate", FIX / "valid.json").returncode == 0
    assert run("validate", FIX / "no-evidence.json").returncode == 1


def test_every_allowed_endpoint_pair_accepted(tmp_path):
    declared = schema_doc().get("endpoints", {})
    got = {k: (sorted(v.get("from", v.get("members", []))), sorted(v.get("to", v.get("members", []))))
           for k, v in declared.items()}
    every = {**ENDPOINTS, **ENDPOINTS_1_2}
    assert got == {k: (sorted(a), sorted(b)) for k, (a, b) in every.items()}
    assert [k for k, v in declared.items() if v.get("same_type")] == ["supersedes"]
    d = valid11()
    for etype, (froms, tos) in every.items():
        for a in froms:
            for b in tos:
                if etype != "supersedes" or a == b:
                    dst = "QualityAttribute:security" if b == "QualityAttribute" else b + ":elsewhere-to"
                    edge(d, etype, a + ":elsewhere-from", dst)
    r = check(tmp_path, d)
    assert r.returncode == 0, r.stdout + r.stderr


#: (id, edge type, from, to): each joins exactly one wrong end (or, for supersedes, two types).
WRONG_FROM = {"supersedes": "Goal", "decided_in": "Goal", "planned": "File", "changed": "File", "reused": "File",
              "part_of": "Feature", "blocked_by": "Feature", "imports": "Goal", "contains": "Goal",
              "tested_by": "Goal"}
WRONG_TO = {"supersedes": "Goal", "decided_in": "File", "planned": "Function", "changed": "Function",
            "reused": "Goal", "part_of": "File", "blocked_by": "File", "imports": "Goal", "contains": "File",
            "tested_by": "Goal"}
ENDPOINT_CASES = (
    [(k + "-from", k, OF_TYPE[WRONG_FROM[k]], OF_TYPE[v[1][0]]) for k, v in ENDPOINTS.items()]
    + [(k + "-to", k, OF_TYPE[v[0][0]], OF_TYPE[WRONG_TO[k]]) for k, v in ENDPOINTS.items()]
    + [("supersedes-mixed", "supersedes", ADR_NEW, PDR_OLD),
       ("decided-in-swapped", "decided_in", GOAL, GD_NEW),
       ("dangling-from", "planned", "Feature:elsewhere", OF_TYPE["File"]),
       ("dangling-to", "planned", GOAL, "Team:elsewhere"),
       ("dangling-both", "imports", "Repo:elsewhere", "Repo:other")])


@pytest.mark.parametrize("name,etype,src,dst", ENDPOINT_CASES, ids=[c[0] for c in ENDPOINT_CASES])
def test_endpoint_sets_refuse(tmp_path, name, etype, src, dst):
    d = valid11()
    edge(d, etype, src, dst)
    one_finding(check(tmp_path, d), "edges[%d]" % (len(d["edges"]) - 1), "endpoints",
                "%s cannot join %s -> %s" % (etype, src.split(":")[0], dst.split(":")[0]))


#: (edge type, what to widen, from, to): 18 sides of the nine ordinary types, then supersedes' one set and
#: its same-type rule.
WIDENINGS = (
    [(k, "from", OF_TYPE[WRONG_FROM[k]], OF_TYPE[v[1][0]]) for k, v in ENDPOINTS.items() if k != "supersedes"]
    + [(k, "to", OF_TYPE[v[0][0]], OF_TYPE[WRONG_TO[k]]) for k, v in ENDPOINTS.items() if k != "supersedes"]
    + [("supersedes", "members", GOAL, "Goal:billing#13"),
       ("supersedes", "same_type", ADR_NEW, PDR_OLD)])


@pytest.mark.parametrize("etype,side,src,dst", WIDENINGS, ids=["%s-%s" % w[:2] for w in WIDENINGS])
def test_widening_an_endpoint_set_silences_its_fixture(tmp_path, etype, side, src, dst):
    d = valid11()
    edge(d, etype, src, dst)
    fragment = put(tmp_path, d)
    one_finding(run("validate", fragment), "endpoints")
    tree = tmp_path / "widened"
    for source in (SCRIPT, SCHEMA):
        target = tree / source.relative_to(TREE)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())
    s = schema_doc()
    rule = s["endpoints"][etype]
    if side == "same_type":
        assert rule.pop("same_type") is True
    else:
        assert rule[side] != s["node_types"]
        rule[side] = s["node_types"]
    (tree / SCHEMA.relative_to(TREE)).write_text(json.dumps(s))
    gesture = documented_gesture().replace("<file>", shlex.quote(str(fragment)))
    green = subprocess.run(shlex.split(gesture), capture_output=True, text=True, cwd=str(tree), env=ENV,
                           timeout=120)
    assert green.returncode == 0, green.stdout + green.stderr


def test_non_string_supersedes_target_is_a_finding_not_a_crash(tmp_path):
    for bad in (["ADR:billing/x"], {"a": 1}):
        d = valid11()
        edge(d, "supersedes", ADR_NEW, bad)
        one_finding_both_ways(tmp_path, d, "edges[%d]" % (len(d["edges"]) - 1), '"to": must be a string')
        assert "Traceback" not in check(tmp_path, d).stderr


def test_superseded_finding_names_the_first_supersedes_edge(tmp_path):
    d = valid11()
    i, n = node(d, ADR_OLD)
    n["status"] = "accepted"
    first = [j for j, e in enumerate(d["edges"]) if e["type"] == "supersedes" and e["to"] == ADR_OLD]
    assert len(first) == 1, first
    edge(d, "supersedes", ADR_NEW, ADR_OLD)
    assert first[0] != len(d["edges"]) - 1
    one_finding_both_ways(tmp_path, d, "nodes[%d]" % i, "because edges[%d] supersedes it" % first[0])


def test_non_string_edge_type_is_a_finding_not_a_crash(tmp_path):
    for bad in (["supersedes"], {"a": 1}, 5, None):
        d = valid11()
        edge(d, bad, ADR_NEW, GOAL)
        r = check(tmp_path, d)
        one_finding(r, "unknown edge type")
        assert "Traceback" not in r.stderr


@pytest.mark.parametrize("direction", ["no-edge", "no-status"])
@pytest.mark.parametrize("ntype", DECISIONS)
def test_superseded_disagreement_names_node(tmp_path, ntype, direction):
    old = PAIRS[ntype][0]
    d = valid11()
    i, n = node(d, old)
    if direction == "no-edge":
        drop_supersedes(d, old)
    else:
        n["status"] = "accepted"
    one_finding(check(tmp_path, d), "nodes[%d]" % i, old, "supersedes", '"status"')


def test_superseded_scope_and_single_finding(tmp_path):
    # an absent status on a targeted node fails
    d = valid11()
    del node(d, ADR_OLD)[1]["status"]
    one_finding(check(tmp_path, d), ADR_OLD, "supersedes")
    # a target outside the fragment is not checked
    d = valid11()
    edge(d, "supersedes", ADR_NEW, "ADR:other/2026-01-01-gone")
    r = check(tmp_path, d)
    assert r.returncode == 0, r.stdout
    # a status outside the enum is named once, by the attribute rule
    d = valid11()
    node(d, ADR_OLD)[1]["status"] = "replaced"
    one_finding(check(tmp_path, d), '"status"', "must be one of")
    # an edge with the wrong endpoints still counts as pointing at its target
    d = valid11()
    drop_supersedes(d, ADR_OLD)
    edge(d, "supersedes", GOAL, ADR_OLD)
    one_finding(check(tmp_path, d), "endpoints")
    # ... and so does one whose `from` is malformed
    d = valid11()
    drop_supersedes(d, ADR_OLD)
    edge(d, "supersedes", "nonsense", ADR_OLD)
    one_finding(check(tmp_path, d), '"from"')
    # a wrong-endpoint edge does not demand that an accepted node be superseded
    d = valid11()
    edge(d, "supersedes", GOAL, ADR_NEW)
    one_finding(check(tmp_path, d), "endpoints")


def test_only_a_supersedes_edge_supersedes(tmp_path):
    # another edge type into a superseded decision does not stand in for the supersedes edge
    d = valid11()
    i, _ = node(d, ADR_OLD)
    drop_supersedes(d, ADR_OLD)
    edge(d, "governs", PDR_NEW, ADR_OLD)
    one_finding_both_ways(tmp_path, d, "nodes[%d]" % i, ADR_OLD, "no supersedes edge")
    # ... and does not demand that an accepted decision be superseded
    d = valid11()
    edge(d, "governs", PDR_NEW, ADR_NEW)
    r = check(tmp_path, d)
    assert r.returncode == 0, r.stdout + r.stderr


def test_malformed_from_demands_no_superseded_status(tmp_path):
    d = valid11()
    edge(d, "supersedes", "nonsense", ADR_NEW)
    one_finding_both_ways(tmp_path, d, "edges[%d]" % (len(d["edges"]) - 1), '"from"')


def test_mismatched_id_prefix_is_not_judged_for_supersession(tmp_path):
    d = valid11()
    d["nodes"].append({"id": "PDR:billing/mislabelled", "type": "ADR", "name": "x", "status": "superseded"})
    one_finding_both_ways(tmp_path, d, "nodes[%d]" % (len(d["nodes"]) - 1), "does not match id prefix")


def test_first_of_duplicate_decisions_is_the_one_judged(tmp_path):
    d = valid11()
    d["nodes"].append(dict(node(d, ADR_NEW)[1], status="superseded"))
    one_finding_both_ways(tmp_path, d, "nodes[%d]" % (len(d["nodes"]) - 1), "duplicate")


DELETE = object()
ATTRIBUTE_CASES = [
    ("pdr-status-absent", PDR_NEW, "status", DELETE),
    ("pdr-statement-absent", PDR_NEW, "statement", DELETE),
    ("pdr-must-not-absent", PDR_NEW, "must_not", DELETE),
    ("decision-how-absent", GD_NEW, "how", DELETE),
    ("required-null", PDR_NEW, "statement", None),
    ("optional-null", ADR_NEW, "statement", None),
    ("empty-text", ADR_NEW, "statement", ""),
    ("long-text", ADR_NEW, "must_not", "x" * 2001),
    ("non-string-text", ADR_NEW, "revisit_when", 5),
    ("too-many-options", ADR_NEW, "rejected_options", ["x"] * 21),
    ("options-not-a-list", ADR_NEW, "rejected_options", "x"),
    ("option-not-a-string", PDR_NEW, "rejected_options", [1]),
    ("option-empty", PDR_NEW, "rejected_options", [""]),
    ("option-long", ADR_NEW, "rejected_options", ["x" * 2001]),
    ("status-enum", ADR_NEW, "status", "Accepted"),
    ("decision-status-enum", GD_NEW, "status", "done"),
    ("how-enum", GD_NEW, "how", "agent"),
    ("state-enum", GOAL, "state", "merged"),
    ("choice-empty", GD_NEW, "choice", ""),
    ("reason-empty", GD_NEW, "reason", ""),
    ("date-short", ADR_NEW, "date", "2026-1-1"),
    ("date-newline", ADR_NEW, "date", "2026-01-01\n"),
    ("date-not-a-string", GD_NEW, "date", 20260101),
]


@pytest.mark.parametrize("name,nid,attribute,value", ATTRIBUTE_CASES, ids=[c[0] for c in ATTRIBUTE_CASES])
def test_attribute_rules(tmp_path, name, nid, attribute, value):
    d = valid11()
    i, n = node(d, nid)
    if value is DELETE:
        del n[attribute]
    else:
        n[attribute] = value
    one_finding(check(tmp_path, d), 'nodes[%d]: "%s":' % (i, attribute))


def test_incomplete_node_may_omit_required_attributes(tmp_path):
    """#2490: the graph builder marks a decision it could not fill in as `incomplete`; only absence is excused."""
    d = valid11()
    i, n = node(d, PDR_NEW)
    del n["must_not"]
    one_finding(check(tmp_path, d), 'nodes[%d]: "must_not": required' % i)
    n["incomplete"] = True
    r = check(tmp_path, d)
    assert r.returncode == 0, r.stdout + r.stderr
    n["status"] = "bogus"
    one_finding(check(tmp_path, d), 'nodes[%d]: "status": must be one of' % i)


def test_attribute_boundaries_accepted(tmp_path):
    d = valid11()
    adr = node(d, ADR_NEW)[1]
    adr.update(statement="x", must_not="x" * 2000, rejected_options=["x" * 2000] * 20, date="2026-02-31")
    node(d, PDR_NEW)[1]["rejected_options"] = []
    node(d, GD_NEW)[1].update(how="imported", choice="x" * 2000)
    r = check(tmp_path, d)
    assert r.returncode == 0, r.stdout + r.stderr


def test_attribute_values_are_echoed_safely(tmp_path):
    d = valid11()
    node(d, ADR_NEW)[1]["status"] = "Q" * 500
    r = check(tmp_path, d)
    one_finding(r, "Q" * 79)
    assert "Q" * 81 not in r.stdout
    d = valid11()
    node(d, ADR_NEW)[1]["status"] = "x\nvalid: 0 nodes, 0 edges, 0 dangling endpoints"
    r = check(tmp_path, d)
    one_finding(r, '"status"')
    assert not any(line.startswith("valid:") for line in r.stdout.splitlines())


def test_1_0_fragment_extra_keys_newly_checked(tmp_path):
    for extra, needle in (({"status": "Accepted"}, '"status"'), ({"rejected_options": "x"}, '"rejected_options"'),
                          ({"status": "superseded"}, "supersedes")):
        d = valid()
        d["nodes"].append(dict({"id": "ADR:x", "type": "ADR", "name": "x"}, **extra))
        one_finding(check(tmp_path, d), "nodes[5]", needle)
    d = valid()
    d["edges"][0]["evidence"][0]["blob"] = "not-a-hash"
    one_finding(check(tmp_path, d), '"blob"')
    d = valid()
    d["edges"][1]["evidence"][0]["blob"] = "a" * 40
    one_finding(check(tmp_path, d), '"file"', "required with blob")


def _doc_entry(d, **changes):
    """Turn the first static entry of `valid.json` into a doc entry; a DELETE value removes the key."""
    entry = d["edges"][0]["evidence"][0]
    entry.update(source="doc", confidence="exact")
    for k, v in changes.items():
        if v is DELETE:
            del entry[k]
        else:
            entry[k] = v


def _entry(**changes):
    def f(d):
        entry = d["edges"][0]["evidence"][0]
        for k, v in changes.items():
            if v is DELETE:
                del entry[k]
            else:
                entry[k] = v
    return f


def _doc(**changes):
    return lambda d: _doc_entry(d, **changes)


URL = "https://wiki.example.com/a"
#: (id, edit, needle): a None needle means the fragment stays valid.
DOC_AND_BLOB_CASES = [
    ("blob-40-anchors", _entry(commit=DELETE, blob="a" * 40), None),
    ("blob-64-anchors", _entry(commit=DELETE, blob="b" * 64), None),
    ("blob-39", _entry(blob="a" * 39), '"blob"'),
    ("blob-41", _entry(blob="a" * 41), '"blob"'),
    ("blob-63", _entry(blob="a" * 63), '"blob"'),
    ("blob-65", _entry(blob="a" * 65), '"blob"'),
    ("blob-uppercase", _entry(blob="A" * 40), '"blob"'),
    ("blob-newline", _entry(blob="a" * 40 + "\n"), '"blob"'),
    ("blob-not-a-string", _entry(blob=7), '"blob"'),
    ("blob-bad-without-commit", _entry(commit=DELETE, blob="a" * 39), '"blob"'),
    ("doc-commit", _doc(), None),
    ("doc-blob", _doc(commit=DELETE, blob="c" * 40), None),
    ("doc-commit-and-url", _doc(url=URL, version="v1"), None),
    ("doc-without-file", _doc(file=DELETE), '"file": required for doc evidence'),
    ("doc-without-line", _doc(line=DELETE), '"line": required for doc evidence'),
    ("doc-url-only-anchor", _doc(commit=DELETE, url=URL, version="v1"), "does not anchor doc evidence"),
    ("doc-path-escape", _doc(file="docs/../../secrets"), '"file": must be repository-relative'),
    ("doc-url-userinfo", _doc(url="https://u:pw" + chr(64) + "wiki.example.com/a", version="v1"), "userinfo"),
]


@pytest.mark.parametrize("name,edit,needle", DOC_AND_BLOB_CASES, ids=[c[0] for c in DOC_AND_BLOB_CASES])
def test_doc_and_blob_rules(tmp_path, name, edit, needle):
    d = valid()
    edit(d)
    r = check(tmp_path, d)
    if needle is None:
        assert r.returncode == 0, r.stdout + r.stderr
    else:
        one_finding(r, "edges[0].evidence[0]", needle)


def test_anchor_fault_is_one_finding(tmp_path):
    for edit, needle in ((_entry(commit="ABCDEF"), '"commit"'),
                         (_entry(commit=DELETE, blob="zz"), '"blob"'),
                         (_doc(commit=DELETE, url=URL, version="v1"), "anchor")):
        d = valid()
        edit(d)
        one_finding(check(tmp_path, d), needle)
    d = valid()
    entry = d["edges"][1]["evidence"][0]
    del entry["url"], entry["version"]
    entry["blob"] = "a" * 40
    one_finding(check(tmp_path, d), '"file": required with blob')


def test_premise_eligible_intent_rule():
    m = load_module()
    doc, human = ({"source": s} for s in ("doc", "human"))
    assert schema_doc().get("intent_edges") == INTENT_EDGES
    for etype in INTENT_EDGES:
        assert m.premise_eligible({"type": etype, "evidence": [doc]}) is True, etype
    others = [e for e in EDGE_TYPES_1_0 + list(NEW_EDGE_TYPES) + NEW_EDGE_TYPES_1_2 if e not in INTENT_EDGES]
    for etype in others + [None, ["governs"], 5]:
        assert m.premise_eligible({"type": etype, "evidence": [doc]}) is False, etype
    # an intent edge does not make `model` evidence premise-eligible
    for etype in INTENT_EDGES:
        assert m.premise_eligible({"type": etype, "evidence": [{"source": "model"}]}) is False, etype
    # only `doc` is limited to intent edges
    for source in ("contract", "static", "trace", "human"):
        assert m.premise_eligible({"type": "calls", "evidence": [{"source": source}]}) is True, source
    assert m.premise_eligible({"evidence": [doc]}) is False
    assert m.premise_eligible({"type": "governs", "evidence": "doc"}) is False
    assert m.premise_eligible({"type": "calls", "evidence": [doc, human]}) is True


def _row(text, *first_cells):
    head = "| " + " | ".join("`%s`" % c for c in first_cells) + " |"
    found = [line for line in text.splitlines() if line.startswith(head)]
    assert len(found) == 1, (head, found)
    return [cell.strip() for cell in found[0].strip("|").split("|")]


def test_docs_state_v11_rules():
    text = DOC.read_text()
    assert '"sysgraph_version": "1.2"' in text
    assert "no endpoint type" not in text
    for etype, (froms, tos) in ENDPOINTS.items():
        cells = _row(text, etype)
        assert len(cells) == 3, cells
        assert re.findall(r"`([A-Za-z]+)`", cells[1]) == froms, cells
        assert [t for t in re.findall(r"`([A-Za-z]+)`", cells[2]) if t != "from"] == tos, cells
    assert "same type" in _row(text, "supersedes")[2]
    assert schema_doc().get("attributes") == {**ATTRIBUTES, **ATTRIBUTES_1_2}
    for ntype, rules in ATTRIBUTES.items():
        for attribute, rule in rules.items():
            cells = _row(text, ntype, attribute)
            assert cells[-1] == ("yes" if rule["required"] else "no"), cells
            for value in rule.get("values", []):
                assert "`%s`" % value in cells[2], cells
    flat = " ".join(text.split())
    for needle in ("`ADR:<repo>/<YYYY-MM-DD-slug>`", "`PDR:<repo>/<YYYY-MM-DD-slug>`",
                   "`GoalDecision:<repo>/<store id>`", "`Goal:<repo>#<issue or local goal id>`",
                   "`File:<repo>/<path>`",
                   "intent edges are `governs`, `supersedes`, `decided_in`, `planned`, `addresses`, `constrains` and `refines`",
                   "`blob`", "40 or 64 lowercase hex", "a 1.0 reader", "`status` is `superseded`"):
        assert needle in flat, needle


# ---------------------------------------------------------------- clause guards (mutation sweep)
@pytest.mark.parametrize("bad", [[], {}, ["ADR"]])
def test_non_string_node_type_is_a_finding_not_a_crash(tmp_path, bad):
    d = valid11()
    d["nodes"].append({"id": "ADR:x", "type": bad, "name": "x"})
    r = check(tmp_path, d)
    one_finding(r, "unknown node type")
    assert "Traceback" not in r.stderr


def test_blob_finding_echo_is_bounded(tmp_path):
    d = valid11()
    d["edges"][0]["evidence"][0].update(blob="Q" * 500, file="a.py")
    r = check(tmp_path, d)
    one_finding(r, '"blob"', "Q" * 80)
    assert "Q" * 81 not in r.stdout


def test_supersession_finding_echo_of_node_id_is_bounded(tmp_path):
    d = valid11()
    d["nodes"].append({"id": "ADR:" + "Q" * 500, "type": "ADR", "name": "x", "status": "superseded"})
    r = check(tmp_path, d)
    one_finding(r, "no supersedes edge", "Q" * 76)
    assert "Q" * 81 not in r.stdout


def test_status_on_a_type_that_cannot_be_superseded_is_not_judged(tmp_path):
    d = valid11()
    d["nodes"].append({"id": "Team:x", "type": "Team", "name": "x", "status": "superseded"})
    r = check(tmp_path, d)
    assert r.returncode == 0, r.stdout + r.stderr


def test_unknown_source_on_url_version_entry_is_one_finding(tmp_path):
    d = valid()
    d["edges"][1]["evidence"][0]["source"] = "oracle"
    one_finding(check(tmp_path, d), "edges[1].evidence[0]", '"source"')


def test_attributes_are_checked_on_a_node_with_a_malformed_id(tmp_path):
    d = valid11()
    d["nodes"].append({"id": "nonsense", "type": "ADR", "name": "x", "status": "Accepted"})
    r = check(tmp_path, d)
    assert r.returncode == 1 and "findings: 2" in r.stdout, r.stdout + r.stderr
    where = "nodes[%d]:" % (len(d["nodes"]) - 1)
    assert where + ' "id":' in r.stdout and where + ' "status": must be one of' in r.stdout, r.stdout


@pytest.mark.parametrize("etype,src,dst,tail", [
    ("supersedes", ADR_NEW, PDR_OLD, "(from: ADR, PDR, GoalDecision; to: ADR, PDR, GoalDecision; same type)"),
    ("reused", ADR_NEW, GOAL, "(from: Goal; to: Function, File)"),
])
def test_endpoint_finding_lists_the_allowed_ends(tmp_path, etype, src, dst, tail):
    d = valid11()
    edge(d, etype, src, dst)
    r = check(tmp_path, d)
    one_finding(r, "endpoints:")
    assert [ln for ln in r.stdout.splitlines() if "endpoints:" in ln][0].endswith(tail), r.stdout


@pytest.mark.parametrize("source", ["human", "trace"])
def test_optional_file_is_still_checked(tmp_path, source):
    d = valid()
    d["edges"][0]["evidence"][0].update(source=source, file="/etc/passwd")
    one_finding(check(tmp_path, d), "edges[0].evidence[0]", '"file": must be repository-relative')


@pytest.mark.parametrize("commit", [5, None, "a" * 39, "a" * 41, "a" * 40 + "\n", "Z" * 40, "a" * 63, "a" * 65],
                         ids=["int", "null", "short", "long", "newline", "not-hex", "short64", "long64"])
def test_commit_clauses(tmp_path, commit):
    d = valid()
    d["edges"][0]["evidence"][0]["commit"] = commit
    r = check(tmp_path, d)
    one_finding(r, "edges[0].evidence[0]", '"commit": must be 40 or 64 lowercase hex')
    assert "Traceback" not in r.stderr


@pytest.mark.parametrize("gone,present", [("version", "url present: True, version present: False"),
                                          ("url", "url present: False, version present: True")])
def test_url_anchorable_finding_says_what_is_present(tmp_path, gone, present):
    d = valid()
    del d["edges"][1]["evidence"][0][gone]
    one_finding(check(tmp_path, d), "needs commit, blob, or url with version (%s)" % present)


@pytest.mark.parametrize("nid,attribute,value,message", [
    (ADR_NEW, "statement", "", "must be a string of 1 to 2000 characters"),
    (ADR_NEW, "rejected_options", "x", "must be a list of at most 20 strings of 1 to 2000 characters"),
    (ADR_NEW, "status", "x", "must be one of proposed, accepted, superseded, deprecated"),
    (ADR_NEW, "date", "2026/01/01", "must be YYYY-MM-DD"),
    (ADR_NEW, "date", "abcd-ef-gh", "must be YYYY-MM-DD"),
])
def test_attribute_finding_text(tmp_path, nid, attribute, value, message):
    d = valid11()
    i, n = node(d, nid)
    n[attribute] = value
    one_finding(check(tmp_path, d), 'nodes[%d]: "%s": %s (got ' % (i, attribute, message))


def test_an_attribute_kind_the_reader_does_not_know_is_refused():
    assert load_module()._attribute_problem("x", {"kind": "bogus"}, {}) == "has no rule this reader knows"


@pytest.mark.parametrize("nid", [5, ["ADR:x"], None], ids=["int", "list", "null"])
def test_non_string_decision_id_is_a_finding_not_a_crash(tmp_path, nid):
    d = valid11()
    d["nodes"].append({"id": nid, "type": "ADR", "name": "x", "status": "superseded"})
    r = check(tmp_path, d)
    one_finding(r, '"id"')
    assert "Traceback" not in r.stderr


def test_a_dangling_from_endpoint_is_counted(tmp_path):
    d = valid11()
    edge(d, "imports", "File:elsewhere", OF_TYPE["File"])
    r = check(tmp_path, d)
    assert r.returncode == 0 and "1 dangling endpoints" in r.stdout, r.stdout + r.stderr


# ---------------------------------------------------------------- 1.2 (#2508): requirement and quality nodes
def valid12():
    return json.loads((FIX / "valid-1.2.json").read_text())


def test_v12_fixture_valid():
    r = run("validate", FIX / "valid-1.2.json")
    assert r.returncode == 0, r.stdout + r.stderr
    d = valid12()
    assert "valid: %d nodes, %d edges, 0 dangling endpoints" % (len(d["nodes"]), len(d["edges"])) in r.stdout
    assert r.stderr == ""
    assert set(NEW_NODE_TYPES_1_2) <= {n["type"] for n in d["nodes"]}
    assert set(NEW_EDGE_TYPES_1_2) <= {e["type"] for e in d["edges"]}


def test_schema_declares_1_2_vocabulary():
    s = schema_doc()
    assert s["sysgraph_version"] == "1.2"
    assert s["node_types"][-3:] == NEW_NODE_TYPES_1_2
    assert s["edge_types"][-3:] == NEW_EDGE_TYPES_1_2
    assert s["intent_edges"] == INTENT_EDGES
    for etype, (froms, tos) in ENDPOINTS_1_2.items():
        assert s["endpoints"].get(etype) == {"from": froms, "to": tos}, etype
    for ntype in NEW_NODE_TYPES_1_2:
        assert s["attributes"].get(ntype) == ATTRIBUTES_1_2.get(ntype), ntype


def test_previous_fixtures_validate_unchanged_under_1_2():
    for name in ("valid.json", "valid-1.1.json"):
        r = run("validate", FIX / name)
        assert r.returncode == 0 and r.stderr == "", (name, r.stdout, r.stderr)
    r = run("validate", FIX / "no-evidence.json")
    one_finding(r, "edges[1] (publishes Service:billing -> Topic:invoices): no evidence")
    assert r.stderr == ""


V12_ATTRIBUTE_CASES = (
    [("statement-absent", REQ, "statement", DELETE),
     ("statement-empty", REQ, "statement", ""),
     ("statement-long", REQ, "statement", "x" * 2001),
     ("statement-not-a-string", REQ, "statement", 5),
     ("response-measure-absent", SCENARIO_A, "response_measure", DELETE)]
    + [(name + "-empty", SCENARIO_A, name, "") for name in SCENARIO_OPTIONAL])


@pytest.mark.parametrize("name,nid,attribute,value", V12_ATTRIBUTE_CASES, ids=[c[0] for c in V12_ATTRIBUTE_CASES])
def test_v12_attribute_rules(tmp_path, name, nid, attribute, value):
    d = valid12()
    i, n = node(d, nid)
    if value is DELETE:
        del n[attribute]
    else:
        n[attribute] = value
    one_finding_both_ways(tmp_path, d, 'nodes[%d]: "%s":' % (i, attribute))


@pytest.mark.parametrize("value", ["fast", "test:", "test:   ", "see test:x", "\u0663", 5, "", "1" * 2001],
                         ids=["word", "bare", "blank", "not-anchored", "non-ascii-digit", "number", "empty", "long"])
def test_response_measure_refused(tmp_path, value):
    d = valid12()
    i, n = node(d, SCENARIO_A)
    n["response_measure"] = value
    one_finding_both_ways(tmp_path, d, 'nodes[%d]: "response_measure": must be a string of 1 to 2000 characters '
                                       'holding a digit or a test:<name> pointer' % i)


@pytest.mark.parametrize("value", ["p95 under 300 ms", "test:x", "test: x", "1" * 2000],
                         ids=["digit", "pointer", "spaced-pointer", "longest"])
def test_response_measure_accepted(tmp_path, value):
    d = valid12()
    node(d, SCENARIO_A)[1]["response_measure"] = value
    r = check(tmp_path, d)
    assert r.returncode == 0, r.stdout + r.stderr


def test_quality_slugs_equal_nfr_bank():
    # From REPO, not TREE: the scratch tree of a mutant holds no goal_design.py.
    path = REPO / "skills" / "sigma-goal-design" / "scripts" / "goal_design.py"
    spec = importlib.util.spec_from_file_location("goal_design_for_sysgraph", str(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    ids = [c["id"] for c in mod.nfr_bank()["categories"]]
    assert ids == SLUGS
    assert schema_doc().get("quality_attributes") == ids


def _quality_node(d, nid, ntype="QualityAttribute"):
    d["nodes"].append({"id": nid, "type": ntype, "name": "x"})
    return len(d["nodes"]) - 1


def test_unknown_quality_attribute_slug_refused(tmp_path):
    d = valid12()
    i = _quality_node(d, "QualityAttribute:speed")
    one_finding_both_ways(tmp_path, d, 'nodes[%d]: "id":' % i, ", ".join(SLUGS), "QualityAttribute:speed")
    d = valid12()
    _quality_node(d, "QualityAttribute:" + "Q" * 500)
    r = check(tmp_path, d)
    one_finding(r, '"id":', "Q" * 63)
    assert "Q" * 81 not in r.stdout


def test_dangling_refines_target_slug(tmp_path):
    d = valid12()
    edge(d, "refines", SCENARIO_A, "QualityAttribute:speed")
    one_finding_both_ways(tmp_path, d, "edges[%d]" % (len(d["edges"]) - 1), '"to":', ", ".join(SLUGS))
    d = valid12()
    edge(d, "refines", SCENARIO_A, "QualityAttribute:security")
    r = check(tmp_path, d)
    assert r.returncode == 0 and "1 dangling endpoints" in r.stdout, r.stdout + r.stderr


def test_slug_check_scope(tmp_path):
    def one(d, *needles):
        one_finding_both_ways(tmp_path, d, *needles)
        assert "Traceback" not in check(tmp_path, d).stderr

    # a bad node that a refines edge points at is named once
    d = valid12()
    i = _quality_node(d, "QualityAttribute:speed")
    edge(d, "refines", SCENARIO_A, "QualityAttribute:speed")
    one(d, 'nodes[%d]: "id":' % i)
    # a type that disagrees with the id prefix has its own finding, and only that one
    for nid, ntype in (("QualityAttribute:speed", "Team"), ("Team:speed", "QualityAttribute")):
        d = valid12()
        _quality_node(d, nid, ntype)
        one(d, "does not match id prefix")
    # a malformed id or target has its own finding, and only that one
    d = valid12()
    i = _quality_node(d, 5)
    one(d, 'nodes[%d]: "id": must be a string' % i)
    d = valid12()
    edge(d, "refines", SCENARIO_A, 5)
    one(d, '"to": must be a string')
    # a target of another type is an endpoint finding only
    d = valid12()
    edge(d, "refines", SCENARIO_A, "Team:x")
    one(d, "endpoints:")
    # other edge types' ends are not judged
    d = valid12()
    edge(d, "governs", ADR_12, "QualityAttribute:speed")
    r = check(tmp_path, d)
    assert r.returncode == 0, r.stdout + r.stderr


#: (id, edge type, side, from, to): one wrong end each; the last two hold the ADR-only and no-File choices.
V12_ENDPOINT_CASES = [
    ("addresses-from", "addresses", "from", "PDR:billing/2026-12-24-x", REQ),
    ("constrains-from", "constrains", "from", REQ, "Service:billing"),
    ("refines-from", "refines", "from", REQ, "QualityAttribute:security"),
    ("addresses-to", "addresses", "to", ADR_12, "Goal:billing#12"),
    ("constrains-to", "constrains", "to", SCENARIO_A, "Function:billing/client.retry"),
    ("refines-to", "refines", "to", SCENARIO_A, "Team:billing"),
    ("addresses-from-goal-decision", "addresses", "from", "GoalDecision:billing/x", REQ),
    ("constrains-to-file", "constrains", "to", SCENARIO_A, "File:billing/src/billing/client.py"),
]


@pytest.mark.parametrize("name,etype,side,src,dst", V12_ENDPOINT_CASES, ids=[c[0] for c in V12_ENDPOINT_CASES])
def test_v12_endpoint_refused(tmp_path, name, etype, side, src, dst):
    d = valid12()
    edge(d, etype, src, dst)
    one_finding_both_ways(tmp_path, d, "edges[%d]" % (len(d["edges"]) - 1), "endpoints",
                          "%s cannot join %s -> %s" % (etype, src.split(":")[0], dst.split(":")[0]))


@pytest.mark.parametrize("name,etype,side,src,dst", V12_ENDPOINT_CASES[:6], ids=[c[0] for c in V12_ENDPOINT_CASES[:6]])
def test_v12_widened_endpoint_silences(tmp_path, name, etype, side, src, dst):
    d = valid12()
    edge(d, etype, src, dst)
    fragment = put(tmp_path, d)
    one_finding(run("validate", fragment), "endpoints")
    tree = tmp_path / "widened"
    for source in (SCRIPT, SCHEMA):
        target = tree / source.relative_to(TREE)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())
    s = schema_doc()
    assert s["endpoints"][etype][side] != s["node_types"]
    s["endpoints"][etype][side] = s["node_types"]
    (tree / SCHEMA.relative_to(TREE)).write_text(json.dumps(s))
    gesture = documented_gesture().replace("<file>", shlex.quote(str(fragment)))
    green = subprocess.run(shlex.split(gesture), capture_output=True, text=True, cwd=str(tree), env=ENV,
                           timeout=120)
    assert green.returncode == 0, green.stdout + green.stderr


@pytest.mark.parametrize("etype", NEW_EDGE_TYPES_1_2)
def test_doc_evidence_counts_on_1_2_intent_edges(etype):
    assert load_module().premise_eligible({"type": etype, "evidence": [{"source": "doc"}]}) is True


def test_docs_state_v12_rules():
    text = DOC.read_text()
    for etype, (froms, tos) in ENDPOINTS_1_2.items():
        cells = _row(text, etype)
        assert len(cells) == 3, cells
        assert re.findall(r"`([A-Za-z]+)`", cells[1]) == froms, cells
        assert re.findall(r"`([A-Za-z]+)`", cells[2]) == tos, cells
    for ntype, rules in ATTRIBUTES_1_2.items():
        for attribute, rule in rules.items():
            cells = _row(text, ntype, attribute)
            assert cells[-1] == ("yes" if rule["required"] else "no"), cells
    flat = " ".join(text.split())
    for needle in ["`%s`" % slug for slug in SLUGS] + [
            "`Requirement:<repo>#<issue>/FR-<n>`", "`QualityScenario:<repo>#<issue>/<slug>`",
            "`QualityAttribute:<slug>`", "`test:<name>`", "`QualityAttribute` has no attributes",
            "a 1.1 reader",
            "`realised_by` joins a `Requirement` to the `Feature`, `Endpoint` or `Function` that realises it",
            "`enforced_in` joins a `QualityScenario` to the `Function` that enforces it",
            "`governs` from a decision has no endpoint check"]:
        assert needle in flat, needle
