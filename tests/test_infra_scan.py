"""#665 AC-2: the new-infrastructure matcher (`infra_scan.py` and `infra-components.json`) and the `new-infra` category
it gives `risk-detect.sh`. Every "no hit" assertion sits beside one that hits."""
import json
import os
import pathlib
import shutil
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
LOOP = ROOT / "skills" / "sigma-loop" / "scripts"
SCAN = LOOP / "infra_scan.py"
RISK = LOOP / "risk-detect.sh"
END = "# risk-detect:end\n"


def _diff(path, added, removed=(), start=1):
    body = "".join("-%s\n" % line for line in removed) + "".join("+%s\n" % line for line in added)
    return "diff --git a/%s b/%s\n--- a/%s\n+++ b/%s\n@@ -1 +%d @@\n%s" % (path, path, path, path, start, body)


def _detect(tmp_path, diff, end=END, script=SCAN, expect=0):
    proc = subprocess.run([sys.executable, str(script), "detect", "--repo-root", str(tmp_path)],
                          input=diff + end, capture_output=True, text=True)
    assert proc.returncode == expect, (proc.returncode, proc.stdout, proc.stderr)
    hits = []
    for line in proc.stdout.splitlines():
        category, raw = line.split("\t")
        assert category == "new-infra"
        hits.append(json.loads(raw))
    return hits, proc.stderr


def _components(tmp_path, path, added, removed=()):
    return [h["pattern_id"] for h in _detect(tmp_path, _diff(path, added, removed))[0]]


@pytest.mark.parametrize("path,line,component", [
    ("requirements.txt", "pika>=1.3", "rabbitmq"),
    ("requirements-dev.txt", "Kafka_Python==2.0", "kafka"),               # case and `_` folded in Python files
    ("pyproject.toml", 'dependencies = ["aio.pika[extra]>=9"]', "rabbitmq"),
    ("setup.py", "    install_requires=['redis'],", "redis"),
    ("setup.cfg", "    pymongo~=4", "mongodb"),
    ("Pipfile", 'psycopg2_binary = "*"', "postgresql"),
    ("web/package.json", '    "kafkajs": "^2.2.4",', "kafka"),
    ("package.json", '    "@sentry/node": "8",', "sentry"),
    ("go.mod", "require github.com/rabbitmq/amqp091-go v1.9.0", "rabbitmq"),   # the module path
    ("go.mod", "\tgithub.com/redis/go-redis/v9 v9.5.1", "redis"),              # trailing /vN dropped
    ("pom.xml", "      <artifactId>amqp-client</artifactId>", "rabbitmq"),
    ("build.gradle.kts", "implementation 'com.rabbitmq:amqp-client:5.21'", "rabbitmq"),   # `:` splits
    ("Api.csproj", '<PackageReference Include="RabbitMQ.Client" />', "rabbitmq"),
    ("Cargo.toml", 'lapin = "2"', "rabbitmq"),
    ("Cargo.toml", "[dependencies.lapin]", "rabbitmq"),
    ("Gemfile", "gem 'bunny'", "rabbitmq"),
    ("requirements.txt", "redis;python_version>'3'", "redis"),
    ("requirements.txt", "redis(>=5)", "redis"),
    ("requirements/prod.txt", "Kafka_Python==2.0", "kafka"),               # a `requirements/` folder, folded too
    ("svc/requirements/base.txt", "pika", "rabbitmq"),
    ("constraints.txt", "Kafka_Python==2.0", "kafka"),
    ("dev-requirements.txt", "Kafka_Python==2.0", "kafka"),
    ("ci/test_requirements.txt", "pika", "rabbitmq"),
    ("ci/constraints-py312.txt", "pika==1.3", "rabbitmq"),
    ("api.Dockerfile", "FROM redis:7", "redis"),
    ("deploy/worker.dockerfile", "FROM rabbitmq:3", "rabbitmq"),
    ("Dockerfile", "FROM --platform=linux/amd64 redis:7 AS cache", "redis"),
    ("deploy/Dockerfile.queue", "from docker.io/library/rabbitmq@sha256:abc", "rabbitmq"),
    ("docker-compose.yml", "    image: \"postgres:16\"", "postgresql"),
    pytest.param("compose.prod.yaml", "  - image: localhost:5000/confluentinc/cp-kafka:7", "kafka",
                 id="compose-list-item-image"),
    ("values.yaml", "  repository: bitnami/redis", "redis"),
    ("values-prod.yml", "    image: datadog/agent:7", "datadog"),
    pytest.param("charts/a/Chart.yaml", "  - name: redis", "redis", id="chart-dependency-item"),
    ("Chart.yaml", "- name: postgresql", "postgresql"),                    # an unindented dependency list
    ("Chart.yaml", "    name: kafka", "kafka"),
])
def test_each_ecosystem_spelling_hits_with_file_and_line(tmp_path, path, line, component):
    hits, _ = _detect(tmp_path, _diff(path, ["", line], start=4))
    assert hits == [{"category": "new-infra", "file": path, "line": 5, "pattern_id": component}], hits


@pytest.mark.parametrize("path,line", [
    ("notes.txt", "pika"),                                  # not a manifest
    ("package-lock.json", '"kafkajs": "1"'),                # lockfiles never
    ("poetry.lock", 'name = "pika"'),
    ("go.sum", "github.com/rabbitmq/amqp091-go v1.9.0 h1:x="),
    ("requirements.txt", "pikachu==1"),                     # whole token, never a substring
    ("requirements.txt", "my-pika-helper==1"),
    ("requirements.txt", "# pika"),
    ("go.mod", "// github.com/streadway/amqp"),
    ("pom.xml", "  <!-- amqp-client -->"),
    ("build.gradle", "/* amqp-client */"),
    ("build.gradle", " * amqp-client"),
    ("setup.cfg", "; pymongo"),
    ("Dockerfile", "RUN apt-get install redis"),            # only FROM / image: / repository:
    ("docker-compose.yml", "  redis: {}"),
    ("values.yaml", "  name: redis"),                        # `name:` counts in a chart only
    ("Chart.yaml", "name: redis"),                          # the chart's own name
    ("Chart.yaml", "    repository: https://charts.example.com/redis"),
    ("src/app.py", "import pika"),
    ("deploy/prod.txt", "pika"),                            # .txt counts only directly in `requirements/`
    ("requirements/README.md", "pika"),
    ("docs/requirements.txt", "pika"),
    (".sdlc/requirements.txt", "pika"),
])
def test_what_does_not_hit(tmp_path, path, line):
    assert _components(tmp_path, path, [line]) == []
    assert _components(tmp_path, "requirements.txt", ["pika"]) == ["rabbitmq"]


def test_a_name_also_removed_in_the_same_file_is_a_version_change(tmp_path):
    assert _components(tmp_path, "requirements.txt", ["pika==2", "redis"], removed=["pika==1"]) == ["redis"]
    assert _components(tmp_path, "Dockerfile", ["FROM redis:7"], removed=["FROM redis:6"]) == []
    # removed from ANOTHER file: the dependency moved, and is reported
    moved = _diff("requirements.txt", [], removed=["pika"]) + _diff("pyproject.toml", ['"pika",'])
    assert [h["file"] for h in _detect(tmp_path, moved)[0]] == ["pyproject.toml"]


def test_hits_are_deduplicated_and_carry_no_line_text(tmp_path):
    hits, _ = _detect(tmp_path, _diff("requirements.txt", ["pika  # s3cret-value"]) * 2)
    assert hits == [{"category": "new-infra", "file": "requirements.txt", "line": 1, "pattern_id": "rabbitmq"}]


def test_a_removed_line_of_a_noprefix_free_diff_keeps_the_path_with_spaces(tmp_path):
    hits, _ = _detect(tmp_path, _diff("my app/requirements.txt", ["pika"]).replace("+++ b/my app/requirements.txt",
                                                                                "+++ b/my app/requirements.txt\t"))
    assert [h["file"] for h in hits] == ["my app/requirements.txt"]


def test_input_without_the_end_marker_is_not_a_clean_scan(tmp_path):
    _detect(tmp_path, _diff("requirements.txt", ["pika"]), end="", expect=3)
    assert _detect(tmp_path, _diff("requirements.txt", ["pika"]))[0]


def _config(root, value):
    (root / ".sdlc").mkdir(exist_ok=True)
    (root / ".sdlc" / "config.json").write_text(json.dumps({"architecture": {"new_infra": value}}))


def test_extend_adds_a_component_and_exclude_drops_a_name_or_a_component(tmp_path):
    lines = ["pika", "aio-pika", "redis", "Acme_Broker"]
    assert _components(tmp_path, "requirements.txt", lines) == ["rabbitmq", "rabbitmq", "redis"]
    _config(tmp_path, {"extend": ["acme-broker", "acme/queue"], "exclude": ["PIKA", "redis"]})
    assert _components(tmp_path, "requirements.txt", lines) == ["rabbitmq", "acme-broker"]
    assert _components(tmp_path, "compose.yaml", ["  image: ghcr.io/acme/queue:1"]) == ["acme/queue"]


@pytest.mark.parametrize("value", [{"exclude": "pika"}, {"exclude": [1]}, {"extend": "x", "exclude": ["pika"]},
                                   ["pika"]])
def test_a_malformed_override_is_named_and_excludes_nothing(tmp_path, value):
    _config(tmp_path, value)
    hits, err = _detect(tmp_path, _diff("requirements.txt", ["pika"]))
    assert [h["pattern_id"] for h in hits] == ["rabbitmq"] and "architecture.new_infra" in err, err


def _git(repo, *args):
    proc = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


def _repo(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    for key, value in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git(repo, "config", key, value)
    (repo / ".gitignore").write_text(".sdlc/\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "init")
    return repo


def test_the_config_is_the_owning_checkouts_not_the_worktrees(tmp_path):
    repo = _repo(tmp_path)
    tree = tmp_path / "tree"
    _git(repo, "worktree", "add", "-q", "-b", "g", str(tree))
    assert _components(tree, "requirements.txt", ["pika"]) == ["rabbitmq"]
    _config(repo, {"exclude": ["rabbitmq"]})
    assert _components(tree, "requirements.txt", ["pika"]) == []


def test_an_unreadable_component_list_cannot_tell(tmp_path):
    copy = tmp_path / "scripts"
    shutil.copytree(LOOP.parent.parent, tmp_path / "skills", dirs_exist_ok=True)
    copy = tmp_path / "skills" / "sigma-loop" / "scripts"
    diff = _diff("requirements.txt", ["pika"])
    assert _detect(tmp_path, diff, script=copy / "infra_scan.py")[0]
    (copy / "infra-components.json").write_text("{")
    assert "unreadable" in _detect(tmp_path, diff, script=copy / "infra_scan.py", expect=2)[1]


# --- the category in risk-detect.sh --------------------------------------------------------------------------------

def _risk(project, *args, script=RISK, env=None):
    proc = subprocess.run([shutil.which("bash"), str(script), *args], capture_output=True, text=True,
                          env=dict(env or os.environ, CLAUDE_PROJECT_DIR=str(project)))
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout), proc.stderr


def test_risk_detect_reports_new_infra_uncommitted_untracked_and_committed(tmp_path):
    repo = _repo(tmp_path)
    assert "new-infra" not in _risk(repo)[0]["matched"]
    (repo / "requirements.txt").write_text("flask\npika\n")
    out, err = _risk(repo)
    assert out["matched"] == ["new-infra"] and out["hits"] == [
        {"category": "new-infra", "file": "requirements.txt", "line": 2, "pattern_id": "rabbitmq"}], (out, err)
    assert err == ""
    _git(repo, "add", "-A")
    assert _risk(repo)[0]["matched"] == ["new-infra"]                     # staged
    _git(repo, "checkout", "-qb", "g")
    _git(repo, "commit", "-qm", "add")
    assert _risk(repo)[0]["matched"] == []
    assert _risk(repo, "--base", "main")[0]["matched"] == ["new-infra"]   # committed


@pytest.mark.parametrize("config", ["diff.noprefix", "diff.mnemonicprefix", "diff.external", "diff.hide.textconv"])
def test_a_users_diff_settings_do_not_hide_a_hit(tmp_path, config):
    repo = _repo(tmp_path)
    (repo / "requirements.txt").write_text("flask\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "flask")
    (repo / "requirements.txt").write_text("flask\npika\n")
    (repo / ".git" / "info" / "attributes").write_text("requirements.txt diff=hide\n")
    _git(repo, "config", config, "true")
    out, err = _risk(repo)
    assert [h["file"] for h in out["hits"]] == ["requirements.txt"], (out, err)


@pytest.mark.parametrize("attribute", ["-diff", "binary"])
def test_a_diff_attribute_does_not_hide_a_hit_from_risk_detect(tmp_path, attribute):
    repo = _repo(tmp_path)
    (repo / ".gitattributes").write_text("requirements.txt %s\n" % attribute)
    (repo / "requirements.txt").write_text("flask\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "flask")
    _git(repo, "checkout", "-qb", "g")
    (repo / "requirements.txt").write_text("flask\npika\n")
    hit = {"category": "new-infra", "file": "requirements.txt", "line": 2, "pattern_id": "rabbitmq"}
    assert _risk(repo)[0]["hits"] == [hit]                                # unstaged
    _git(repo, "add", "-A")
    assert _risk(repo)[0]["hits"] == [hit]                                # staged
    _git(repo, "commit", "-qm", "add")
    assert _risk(repo, "--base", "main")[0]["hits"] == [hit]              # committed


def _bin_with(tmp_path, *tools, python=None):
    folder = tmp_path / "bin"
    folder.mkdir()
    for tool in tools:
        os.symlink(shutil.which(tool), folder / tool)
    if python is not None:
        (folder / "python3").write_text(python)
        (folder / "python3").chmod(0o755)
    return folder


@pytest.mark.parametrize("python", [
    None, "#!/bin/sh\nexit 1\n",
    # these two read the feed to the end, so only the check on `pathspecs` can notice
    '#!/bin/sh\n[ "$2" = pathspecs ] || while read -r _; do :; done\n',
    '#!/bin/sh\ncase "$2" in pathspecs) echo x; exit 1 ;; *) while read -r _; do :; done ;; esac\n',
], ids=["no-python3", "python3-fails", "no-pathspecs", "pathspecs-fails"])
def test_a_scan_that_cannot_run_says_so_and_keeps_the_rest(tmp_path, python):
    repo = _repo(tmp_path)
    (repo / "requirements.txt").write_text("pika\n")
    (repo / "auth.py").write_text("x\n")
    folder = _bin_with(tmp_path, "git", "awk", "sed", "grep", "sort", "bash", python=python)
    out, err = _risk(repo, env=dict(os.environ, PATH=str(folder)))
    assert out["matched"] == ["sensitive"] and err.count("new-infra was not scanned") == 1, (out, err)
    assert _risk(repo)[0]["matched"] == ["new-infra", "sensitive"]


PATHSPEC_VARS = ("GIT_LITERAL_PATHSPECS", "GIT_GLOB_PATHSPECS", "GIT_NOGLOB_PATHSPECS", "GIT_ICASE_PATHSPECS")


def _committed_hit(tmp_path, folder=""):
    repo = _repo(tmp_path)
    _git(repo, "checkout", "-qb", "g")
    (repo / folder).mkdir(exist_ok=True)
    (repo / folder / "requirements.txt").write_text("pika\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "add")
    return repo


def test_an_inherited_literal_pathspec_setting_does_not_hide_a_hit_from_risk_detect(tmp_path):
    repo = _committed_hit(tmp_path)
    out, err = _risk(repo, "--base", "main", env=dict(os.environ, GIT_LITERAL_PATHSPECS="1"))
    assert out["matched"] == ["new-infra"], (out, err)


def test_no_git_call_of_risk_detect_inherits_a_pathspec_setting(tmp_path):
    """GLOB, NOGLOB and ICASE alone change no result here, so each name is checked in what git is handed."""
    repo = _committed_hit(tmp_path)
    log = tmp_path / "seen"
    folder = tmp_path / "shim"
    folder.mkdir()
    (folder / "git").write_text("#!/bin/sh\nenv | grep '_PATHSPECS=' >> '%s'\necho call >> '%s'\nexec '%s' \"$@\"\n"
                                % (log, log, shutil.which("git")))
    (folder / "git").chmod(0o755)
    env = dict(os.environ, PATH="%s%s%s" % (folder, os.pathsep, os.environ["PATH"]), **dict.fromkeys(PATHSPEC_VARS, "0"))
    out, err = _risk(repo, "--base", "main", env=env)
    seen = log.read_text().split()
    assert "call" in seen and set(seen) == {"call"} and out["matched"] == ["new-infra"], (sorted(set(seen)), out, err)


def test_a_crlf_from_the_pathspec_listing_does_not_hide_a_hit(tmp_path):
    repo = _committed_hit(tmp_path)
    folder = tmp_path / "shim"
    folder.mkdir()
    (folder / "python3").write_text(
        "#!/bin/sh\nif [ \"$2\" = pathspecs ]; then '%s' \"$@\" | awk '{ printf \"%%s\\r\\n\", $0 }'; exit 0; fi\n"
        "exec '%s' \"$@\"\n" % (sys.executable, sys.executable))
    (folder / "python3").chmod(0o755)
    env = dict(os.environ, PATH="%s%s%s" % (folder, os.pathsep, os.environ["PATH"]))
    out, err = _risk(repo, "--base", "main", env=env)
    assert out["matched"] == ["new-infra"], (out, err)


@pytest.mark.parametrize("state", ["committed", "staged", "unstaged"])
def test_a_non_ascii_path_is_reported_as_it_is_named(tmp_path, state):
    name = "caf\u00e9/requirements.txt"
    repo = _committed_hit(tmp_path, "caf\u00e9")
    args = ("--base", "main")
    if state != "committed":
        args = ()
        (repo / name).write_text("pika\nredis\n")
        if state == "staged":
            _git(repo, "add", "-A")
    out, err = _risk(repo, *args)
    assert [h["file"] for h in out["hits"] if h["category"] == "new-infra"] == [name], (out, err)


# --- #2506: the added manifest types and encodings ------------------------------------------------------------------

ADDED = [
    pytest.param("requirements-dev.in", "Kafka_Python", "kafka", id="requirements-in"),
    pytest.param("ci/constraints.in", "pika==1.3", "rabbitmq", id="constraints-in"),
    pytest.param("requirements/base.in", "Kafka_Python", "kafka", id="requirements-folder-in"),
    pytest.param("gradle/libs.versions.toml", 'amqp = { module = "com.rabbitmq:amqp-client" }', "rabbitmq",
                 id="versions-toml"),
    pytest.param("Directory.Packages.props", '<PackageVersion Include="RabbitMQ.Client" Version="6" />', "rabbitmq",
                 id="packages-props"),
    pytest.param("svc/Containerfile.queue", "FROM redis:7", "redis", id="containerfile-prefix"),
    pytest.param("api.Containerfile", "FROM redis:7", "redis", id="containerfile-suffix-upper"),
    pytest.param("deploy/worker.containerfile", "FROM rabbitmq:3", "rabbitmq", id="containerfile-suffix-lower"),
]


@pytest.mark.parametrize("path,line,component", ADDED)
def test_the_added_manifest_types_hit(tmp_path, path, line, component):
    assert _components(tmp_path, path, [line]) == [component]


def test_the_added_types_are_found_through_real_git(tmp_path):
    """Through `pathspecs()`: git renders only what they name."""
    repo = _repo(tmp_path)
    _git(repo, "checkout", "-qb", "g")
    cases = [case.values for case in ADDED]
    for path, line, _ in cases:
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(line + "\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "add")
    out, err = _risk(repo, "--base", "main")
    assert sorted(h["file"] for h in out["hits"]) == sorted(path for path, _, _ in cases), (out, err)


UTF16 = [
    pytest.param("requirements.txt", "pika\n", "utf-16", 1, id="manifest-bom"),
    pytest.param("requirements.txt", "flask\npika\n", "utf-16-le", 2, id="manifest-no-bom-le"),
    pytest.param("requirements.txt", "flask\npika\n", "utf-16-be", 2, id="manifest-no-bom-be"),
    pytest.param("Dockerfile", "FROM rabbitmq:3\n", "utf-16", 1, id="dockerfile-bom"),
]


@pytest.mark.parametrize("path,text,encoding,line", UTF16)
def test_utf16_manifests_are_read(tmp_path, path, text, encoding, line):
    repo = _repo(tmp_path)
    _git(repo, "checkout", "-qb", "g")
    (repo / path).write_bytes(text.encode(encoding))
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "add")
    out, err = _risk(repo, "--base", "main")
    assert out["hits"] == [{"category": "new-infra", "file": path, "line": line, "pattern_id": "rabbitmq"}], (out, err)


@pytest.mark.parametrize("path,text,component", [("Dockerfile", "FROM redis:7\n", "redis")])
def test_a_utf8_bom_does_not_hide_the_first_line(tmp_path, path, text, component):
    repo = _repo(tmp_path)
    _git(repo, "checkout", "-qb", "g")
    (repo / path).write_bytes(b"\xef\xbb\xbf" + text.encode())
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "add")
    out, err = _risk(repo, "--base", "main")
    assert [h["pattern_id"] for h in out["hits"]] == [component], (out, err)


def test_dropping_a_bom_is_not_a_new_dependency(tmp_path):
    assert _components(tmp_path, "Dockerfile", ["FROM redis:8"], removed=["\ufeffFROM redis:7"]) == []
    assert _components(tmp_path, "Dockerfile", ["FROM redis:8"]) == ["redis"]


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le"])
def test_risk_detect_reads_an_untracked_utf16_manifest(tmp_path, encoding):
    repo = _repo(tmp_path)
    (repo / "requirements.txt").write_bytes("flask\npika\n".encode(encoding))
    out, err = _risk(repo)
    assert out["hits"] == [{"category": "new-infra", "file": "requirements.txt", "line": 2,
                            "pattern_id": "rabbitmq"}], (out, err)


def _infra_limits():
    text = (ROOT / "docs" / "architecture-doc.md").read_text(encoding="utf-8")
    return " ".join(text.split("\n## New infrastructure\n")[1].split("\n## ")[0].split("\nLimits:\n")[1].split())


def test_the_docs_name_what_is_read_and_not_read():
    limits = _infra_limits()
    read = limits.split("Only these files are read.")[1].split("Lockfiles")[0]
    for name in ("`*requirements*.in`", "`constraints*.in`", "`.in`", "`*.versions.toml`",
                 "`Directory.Packages.props`", "`Containerfile*`", "`*.Containerfile`", "`*.containerfile`",
                 "UTF-16", "byte-order mark"):
        assert name in read, name
    assert "Kubernetes manifests and Helm `templates/` are not read" in limits
    assert "Also not read" not in limits


def test_a_kubernetes_manifest_is_not_scanned(tmp_path):
    """The documented limit."""
    assert _components(tmp_path, "k8s/deployment.yaml", ["        image: redis:7"]) == []
    assert _components(tmp_path, "values.yaml", ["        image: redis:7"]) == ["redis"]


def test_detect_refuses_when_git_fails_beside_a_git_entry(tmp_path, monkeypatch):
    """#2505: `detect` refuses to read a config it cannot place, not to run: the hook still reports, from the built-in
    list, and says so on stderr. The raise itself is pinned on `owning_sdlc` in test_decisions.py. (The plan's id.)"""
    (tmp_path / "None").mkdir()                        # no config is read, not one at ./config.json nor at None/
    for decoy in (tmp_path / "config.json", tmp_path / "None" / "config.json"):
        decoy.write_text('{"architecture": {"new_infra": {"exclude": ["rabbitmq"]}}}')
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".git").write_text("gitdir: %s\n" % (tmp_path / "gone"))
    (tmp_path / "sub").mkdir()
    hits, err = _detect(tmp_path / "sub", _diff("requirements.txt", ["pika"]))
    assert [h["pattern_id"] for h in hits] == ["rabbitmq"] and "built-in list" in err, (hits, err)


def test_detect_reports_from_a_bare_repository_layout_with_no_config(tmp_path):
    bare, seed, tree = tmp_path / "proj" / ".bare", tmp_path / "seed", tmp_path / "proj" / "tree"
    subprocess.run(["git", "init", "-q", "-b", "main", str(seed)], check=True)
    for args in (["config", "user.email", "t@example.invalid"], ["config", "user.name", "t"],
                 ["config", "commit.gpgsign", "false"], ["commit", "-q", "--allow-empty", "-m", "c"]):
        subprocess.run(["git", "-C", str(seed), *args], check=True)
    subprocess.run(["git", "clone", "-q", "--bare", str(seed), str(bare)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(bare), "worktree", "add", "-q", str(tree), "main"], check=True,
                   capture_output=True)
    hits, err = _detect(tree, _diff("requirements.txt", ["pika"]))
    assert [h["pattern_id"] for h in hits] == ["rabbitmq"] and "pass --sdlc" in err, (hits, err)
