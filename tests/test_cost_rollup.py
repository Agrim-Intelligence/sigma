"""`phase_report.py cost --all` (#619): cost per merged goal per host, read from the journal.

Every test drives the documented gesture, the CLI, over hand-written journal lines. Nothing here
imports `cost_rollup`, launches a model, or talks to GitHub."""
import itertools
import json
import pathlib
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skills" / "sigma-loop" / "scripts"
SCRIPT = SCRIPTS / "phase_report.py"

_IDS = itertools.count(1)
CLAUDE, GPT, CODEX = "claude-sonnet-5", "gpt-5.6-terra", "codex-mini"


def _ts(seconds_ago=3600):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - seconds_ago))


def _row(kind, goal, ts=None, **fields):
    row = {"id": f"t:{next(_IDS)}", "actor": "t", "ts": ts or "2026-01-01T00:00:00Z",
           "kind": kind, "goal": goal}
    row.update(fields)
    return row


def _start(goal, phase="implement", **kw):
    return _row("phase", goal, phase=phase, state="start", **kw)


def _end(goal, phase="implement", model=CLAUDE, **kw):
    return _row("phase", goal, phase=phase, state="end", model=model, **kw)


def _spend(goal, cents, phase="implement", model=CLAUDE, **kw):
    fields = dict(phase=phase, model=model, **kw)
    if cents is not None:
        fields["cost_cents"] = cents
    return _row("spend", goal, **fields)


def _attempt(goal, cents, attempt_id=None, phase="implement", model=CLAUDE, **kw):
    """A measured, priced attempt as `phase_report.py end` writes it: a phase end and a spend."""
    attempt_id = attempt_id or f"a{next(_IDS)}"
    return [_end(goal, phase, model, attempt_id=attempt_id, **kw),
            _spend(goal, str(cents), phase, model, attempt_id=attempt_id, **kw)]


def _merge(goal, ts=None, subject_kind="goal", subject=None):
    return _row("merge_observed", goal, ts=ts, subject_kind=subject_kind,
                subject=goal if subject is None else subject,
                observation_key=f"k{next(_IDS)}")


def _sdlc(tmp_path, journal=True):
    sdlc = tmp_path / ".sdlc"
    sdlc.mkdir(parents=True, exist_ok=True)
    (sdlc / "config.json").write_text(json.dumps({"journal": {"enabled": journal}}))
    return sdlc


def _put(sdlc, rows, legacy=False, name="t.jsonl"):
    directory = sdlc / "ledger" / "events" if legacy else sdlc / "events"
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / name).open("a") as handle:
        for row in rows:
            handle.write((row if isinstance(row, str) else json.dumps(row)) + "\n")


def _cost(cwd, *args):
    return subprocess.run([sys.executable, str(SCRIPT), "cost", *map(str, args)],
                          cwd=str(cwd), capture_output=True, text=True)


def _lines(tmp_path, rows, *args):
    sdlc = _sdlc(tmp_path)
    _put(sdlc, rows)
    result = _cost(tmp_path, "--all", sdlc, *args)
    assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stderr
    return result.stdout.splitlines()


def _hand_sum_rows():
    return (_attempt("101", 120) + _attempt("101", 230)
            + _attempt("102", 75, model=GPT) + _attempt("102", 50, model=GPT)
            + _attempt("103", 40) + _attempt("103", 65, model=GPT)
            + _attempt("104", 999)
            + [_merge("101"), _merge("102"), _merge("103")])


RETENTION = ("journal retention: 30 days, approximate (whole files are dropped by age); "
             "these are not lifetime totals")
ORCHESTRATOR = ("orchestrator spend: unavailable (pass --batch <name> to price a batch's "
                "supervising session)")
NOCOVER = "action log does not cover this goal from its claim"
COUNTERS = ("    plan-review rounds: unavailable (no plan-review verdict recorded) | "
            "code-review rounds: unavailable (no code-review verdict recorded) | "
            f"send-backs: unavailable ({NOCOVER}) | parks: unavailable ({NOCOVER}) | "
            f"escalations: unavailable ({NOCOVER}) | first verify: unavailable ({NOCOVER})")
FOOTER = [
    ORCHESTRATOR,
    "host: inferred from the model family; Cursor is never named; unrecognised ids read unknown",
    "complete: means complete among retained journal rows; pruning drops whole files, "
    "so early attempts can be missing",
    "host-reported: a `loop.py spend` that restates a measured attempt is counted twice",
    "average: complete goals only; an incomplete subtotal leaves out its unpriced attempts",
    "counters come from records on this machine; a log resumed in another container can be partial",
]


def test_three_merged_goals_two_hosts_match_the_hand_sum(tmp_path):
    out = _lines(tmp_path, _hand_sum_rows())
    assert out == [
        "cost rollup: records on this machine",
        RETENTION,
        "merged goals: 3",
        "per goal:",
        "  101: $3.50 | hosts: claude",
        COUNTERS,
        "  102: $1.25 | hosts: codex",
        COUNTERS,
        "  103: $1.05 | hosts: claude, codex",
        COUNTERS,
        "per host:",
        "  claude: priced $3.90 | merged goals 2 | complete 2 | average per complete goal $1.95",
        "  codex: priced $1.90 | merged goals 2 | complete 2 | average per complete goal $0.95",
        "priced total: $5.80",
        "mixed-host goals: 1",
        "unpriced attempts: 0 (in no dollar total)",
    ] + FOOTER


def test_rows_written_by_ledger_safe_append_are_rolled_up(tmp_path):
    sdlc = _sdlc(tmp_path)
    code = f"""
import sys
sys.path.insert(0, {str(SCRIPTS)!r})
import ledger
sdlc = {str(sdlc)!r}
def add(kind, goal, **fields):
    assert ledger.safe_append(sdlc, kind, goal, stream=ledger.EVENTS, **fields), kind
add("phase", "7", phase="plan", state="start")
add("phase", "7", phase="plan", state="end", tokens_in="1", tokens_out="2", attempt_id="x1",
    model="claude-sonnet-5", unpriced_turns="0")
add("spend", "7", phase="plan", model="claude-sonnet-5", tokens_in="1", tokens_out="2",
    cost_cents="42", attempt_id="x1")
add("merge_observed", "7", subject_kind="goal", subject="7", pr=1, merge_sha="a" * 40,
    observation_key="b" * 64)
"""
    subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True)
    result = _cost(tmp_path, "--all", sdlc)
    assert result.returncode == 0, result.stderr
    assert "  7: $0.42 | hosts: claude" in result.stdout.splitlines()
    assert "unpriced attempts: 0 (in no dollar total)" in result.stdout


def test_both_journal_dirs_are_read_and_copies_count_once(tmp_path):
    sdlc = _sdlc(tmp_path)
    copied_idless = _spend("1", "10")
    copied_attempt = _spend("1", "20", attempt_id="same")
    _put(sdlc, [copied_idless, copied_attempt, _merge("1"), _merge("2")])
    _put(sdlc, [copied_idless, copied_attempt, _spend("2", "5")], legacy=True)
    _put(sdlc, [_spend("3", "30", attempt_id="twice"), _spend("3", "30", attempt_id="twice"),
                _merge("3")])
    result = _cost(tmp_path, "--all", sdlc)
    assert result.returncode == 0, result.stderr
    out = result.stdout.splitlines()
    assert "  1: $0.30 | hosts: claude" in out
    assert "  2: $0.05 | hosts: claude" in out
    assert "  3: $0.30 | hosts: claude" in out


def test_only_goal_merge_observations_and_merged_goals_count(tmp_path):
    out = _lines(tmp_path, _attempt("1", 100) + _attempt("2", 200) + _attempt("3", 400)
                 + [_merge("1"), _merge("1"), _merge("2", subject_kind="branch")])
    assert "merged goals: 1" in out
    assert [line for line in out if line.startswith("  ") and "hosts:" in line] == [
        "  1: $1.00 | hosts: claude"]
    assert "priced total: $1.00" in out


def test_phase_without_price_is_counted_and_in_no_total(tmp_path):
    out = _lines(tmp_path, _attempt("1", 120) + [
        _start("1", "review"), _end("1", "review", attempt_id="u", unpriced_turns="0"),
        _merge("1")])
    assert "  1: $1.20 (incomplete: 1 unpriced attempts) | hosts: claude" in out
    assert "priced total: $1.20" in out
    assert "unpriced attempts: 1 (in no dollar total)" in out


def test_partly_priced_phase_and_bad_cost_values_are_unpriced(tmp_path):
    rows = [_end("1", attempt_id="part", unpriced_turns="2"),
            _spend("1", "900", attempt_id="part")]
    for number, bad in enumerate([None, "-5", "1.5", "abc", "1" * 5000]):
        rows.append(_spend("1", bad, attempt_id=f"bad{number}"))
    rows.append(_spend("1", "700", attempt_id=["list"], tokens_in="9"))
    rows.append(_spend("1", "2", attempt_id=["list"], tokens_in="8"))
    rows += _attempt("1", 33) + [_merge("1")]
    out = _lines(tmp_path, rows)
    # the list-valued attempt_id reads as absent: two id-less priced rows, never one group
    assert "  1: $7.35 (incomplete: 6 unpriced attempts) | hosts: claude" in out
    assert "priced total: $7.35" in out


def test_rows_without_attempt_id_are_not_double_counted(tmp_path):
    tokens = dict(tokens_in="10", tokens_out="20")
    out = _lines(tmp_path, [
        _end("1", **tokens), _spend("1", "50", **tokens),
        _end("2", model=CLAUDE, **tokens), _spend("2", "60", model="", **tokens),
        _merge("1"), _merge("2")])
    assert "  1: $0.50 | hosts: claude" in out
    assert "  2: $0.60 | hosts: claude" in out
    assert "unpriced attempts: 0 (in no dollar total)" in out


def test_a_start_without_an_end_is_one_unpriced_attempt(tmp_path):
    at = lambda n: f"2026-01-01T00:00:0{n}Z"
    rows = []
    # a: a matched pair
    rows += [_start("a", ts=at(1))] + _attempt("a", 10, ts=at(2))
    # b: two starts, one end
    rows += [_start("b", ts=at(1)), _start("b", ts=at(2))] + _attempt("b", 10, ts=at(3))
    # c: a lone start in plan beside an end without a start in implement
    rows += [_start("c", "plan", ts=at(1))] + _attempt("c", 10, ts=at(2))
    # d: a lone start only
    rows += [_start("d", ts=at(1))]
    # e: an orphan end earlier than a lone start
    rows += _attempt("e", 10, ts=at(1)) + [_start("e", ts=at(2))]
    # f: two starts, then two end rows of one attempt_id
    rows += [_start("f", ts=at(1)), _start("f", ts=at(2)),
             _end("f", attempt_id="ff", ts=at(3)), _end("f", attempt_id="ff", ts=at(4)),
             _spend("f", "10", attempt_id="ff", ts=at(4))]
    # g: a start and its end in the same second, the end written first
    rows += _attempt("g", 10, ts=at(1)) + [_start("g", ts=at(1))]
    rows += [_merge(goal) for goal in "abcdefg"]
    out = _lines(tmp_path, rows)
    assert "  a: $0.10 | hosts: claude" in out
    assert "  b: $0.10 (incomplete: 1 unpriced attempts) | hosts: claude, unknown" in out
    assert "  c: $0.10 (incomplete: 1 unpriced attempts) | hosts: claude, unknown" in out
    assert "  d: unavailable (1 unpriced attempts) | hosts: unknown" in out
    assert "  e: $0.10 (incomplete: 1 unpriced attempts) | hosts: claude, unknown" in out
    assert "  f: $0.10 (incomplete: 1 unpriced attempts) | hosts: claude, unknown" in out
    assert "  g: $0.10 | hosts: claude" in out


def test_path_named_goals_share_one_identity(tmp_path):
    out = _lines(tmp_path, _attempt(".sdlc/goals/foo.md", 10) + _attempt("bar", 20)
                 + [_start(".sdlc/goals/baz.md")] + _attempt("baz", 30)
                 + [_merge("foo"), _merge(".sdlc/goals/bar.md"), _merge("baz")])
    assert "merged goals: 3" in out
    assert "  foo: $0.10 | hosts: claude" in out
    assert "  bar: $0.20 | hosts: claude" in out
    assert "  baz: $0.30 | hosts: claude" in out


def test_every_host_reported_spend_row_is_added(tmp_path):
    tokens = dict(tokens_in="10", tokens_out="20")
    rows = []
    # 1: restates a measured attempt, counted twice (the documented limit)
    rows += _attempt("1", 120, **tokens) + [_spend("1", "120", **tokens)]
    # 2: beside an id-carrying end with no spend
    rows += [_end("2", attempt_id="n", **tokens), _spend("2", "80", **tokens)]
    # 3: tokens only, beside a measured attempt
    rows += _attempt("3", 10) + [_spend("3", None, tokens_in="1", tokens_out="1")]
    # 4: an id-less partly priced end with the row's own tokens takes no row
    rows += [_end("4", unpriced_turns="2", **tokens), _spend("4", "50", **tokens)]
    # 5: an unmeasured end (no tokens) plus a hand-written spend: the end stays unpriced
    rows += [_end("5"), _spend("5", "70", **tokens)]
    # 6: the same with neither carrying tokens
    rows += [_end("6"), _spend("6", "70")]
    # 7: an end whose tokens differ from the row's
    rows += [_end("7", tokens_in="1", tokens_out="2"), _spend("7", "70", **tokens)]
    rows += [_merge(goal) for goal in "1234567"]
    out = _lines(tmp_path, rows)
    assert "  1: $2.40 | hosts: claude" in out
    assert "  2: $0.80 (incomplete: 1 unpriced attempts) | hosts: claude" in out
    assert "  3: $0.10 (incomplete: 1 unpriced attempts) | hosts: claude" in out
    assert "  4: $0.50 (incomplete: 1 unpriced attempts) | hosts: claude" in out
    assert "  5: $0.70 (incomplete: 1 unpriced attempts) | hosts: claude" in out
    assert "  6: $0.70 (incomplete: 1 unpriced attempts) | hosts: claude" in out
    assert "  7: $0.70 (incomplete: 1 unpriced attempts) | hosts: claude" in out


def test_malformed_field_types_do_not_break_the_rollup(tmp_path):
    huge = "1" * 5000
    rows = _attempt("1", 25, ts="2026-01-01T00:00:00Z")
    for index, phase in enumerate([["p"], {"p": 1}]):
        rows.append(_end("1", phase, attempt_id=f"ph{index}"))
        rows.append(_start("1", phase))
    for index, ts in enumerate([None, 5, ["t"]]):
        row = _end("1", "review", attempt_id=f"ts{index}")
        row["ts"] = ts
        rows.append(row)
    no_ts = _end("1", "review", attempt_id="nots")
    del no_ts["ts"]
    rows.append(no_ts)
    for index, turns in enumerate([2, ["2"], huge]):
        rows.append(_end("1", "plan", attempt_id=f"u{index}", unpriced_turns=turns))
        rows.append(_spend("1", "1", "plan", attempt_id=f"u{index}"))
    for index, cents in enumerate([["5"], 5, None]):
        row = _spend("1", "0", "retro", attempt_id=f"c{index}")
        row["cost_cents"] = cents
        rows.append(row)
    rows += [_spend(["g"], "9"), _spend("", "9"), _spend(1, "9"), _merge(["g"]), _merge("1")]
    rows.append(_end("1", "goal", model=["claude-x"], attempt_id="m"))
    out = _lines(tmp_path, rows)
    # unpriced: 2 bad-phase ends (their starts are matched), 4 bad-ts ends, 3 bad-cost
    # spends, 1 list model, 1 huge unpriced_turns. A number or list there reads as absent.
    assert "  1: $0.27 (incomplete: 11 unpriced attempts) | hosts: claude, unknown" in out
    assert "merged goals: 1" in out


def test_incomplete_and_unavailable_goals_leave_the_average(tmp_path):
    out = _lines(tmp_path, _attempt("1", 100) + _attempt("2", 101)
                 + _attempt("3", 900) + [_end("3", "review", attempt_id="u"),
                                         _end("4", attempt_id="v"),
                                         _end("5", model=GPT, attempt_id="w")]
                 + [_merge(goal) for goal in "12345"])
    # (100 + 101) / 2 rounds half up
    assert ("  claude: priced $11.01 | merged goals 4 | complete 2 | "
            "average per complete goal $1.01") in out
    assert ("  codex: priced unavailable | merged goals 1 | complete 0 | "
            "average per complete goal unavailable") in out


def test_merged_goal_with_no_spend_reads_unavailable_not_zero(tmp_path):
    out = _lines(tmp_path, [_merge("9")])
    assert "  9: unavailable (0 unpriced attempts) | hosts: unknown" in out
    assert ("  unknown: priced unavailable | merged goals 1 | complete 0 | "
            "average per complete goal unavailable") in out
    assert "priced total: unavailable" in out
    assert not any("$0.00" in line for line in out)


def test_host_comes_from_model_family_and_unknown_is_not_mixed(tmp_path):
    rows = []
    for goal, model in (("1", CLAUDE), ("2", GPT), ("3", CODEX), ("4", f"{CLAUDE},{GPT}"),
                        ("5", "gemini-3"), ("6", "")):
        rows += _attempt(goal, 10, model=model) + [_merge(goal)]
    rows += _attempt("7", 10) + _attempt("7", 10, model="gemini-3") + [_merge("7")]
    out = _lines(tmp_path, rows)
    assert "  1: $0.10 | hosts: claude" in out
    assert "  2: $0.10 | hosts: codex" in out
    assert "  3: $0.10 | hosts: codex" in out
    assert "  4: $0.10 | hosts: unknown" in out
    assert "  5: $0.10 | hosts: unknown" in out
    assert "  6: $0.10 | hosts: unknown" in out
    assert "  7: $0.20 | hosts: claude, unknown" in out
    assert "mixed-host goals: 0" in out
    assert not any(line.startswith("  cursor") for line in out)


def test_journal_off_says_so_and_reads_nothing(tmp_path):
    sdlc = _sdlc(tmp_path, journal=False)
    _put(sdlc, _hand_sum_rows())
    result = _cost(tmp_path, "--all", sdlc)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "cost rollup: records on this machine",
        "journal: off (journal.enabled is not true); journal not read",
        RETENTION,
        ORCHESTRATOR,
    ]


def test_retention_and_orchestrator_lines_print_in_every_mode(tmp_path):
    sdlc = _sdlc(tmp_path)
    _put(sdlc, _hand_sum_rows())
    for extra in ([], ["--by", "goal"], ["--by", "host"], ["--by", "model"], ["--window", "7"]):
        result = _cost(tmp_path, "--all", sdlc, *extra)
        assert result.returncode == 0, result.stderr
        out = result.stdout.splitlines()
        assert out[1] == RETENTION, extra
        assert out[-len(FOOTER):] == FOOTER, extra


def test_by_selects_sections_and_model_labels(tmp_path):
    rows = _hand_sum_rows() + [_merge("105")] + _attempt("101", 1, model=f"{GPT},{CLAUDE}")
    sdlc = _sdlc(tmp_path)
    _put(sdlc, rows)

    def sections(*args):
        result = _cost(tmp_path, "--all", sdlc, *args)
        assert result.returncode == 0, result.stderr
        out = result.stdout.splitlines()
        return out, [line for line in out if line.startswith("per ")]

    assert sections()[1] == ["per goal:", "per host:"]
    assert sections("--by", "goal")[1] == ["per goal:"]
    assert sections("--by=host")[1] == ["per host:"]
    out, heads = sections("--by", "model")
    assert heads == ["per model:"]
    start = out.index("per model:") + 1
    labels = [line.split(":")[0].strip() for line in out[start:out.index("priced total: $5.81")]]
    assert labels == [f"{CLAUDE}", f"{CLAUDE},{GPT}", GPT, "unrecorded"]
    assert (f"  {GPT}: priced $1.90 | merged goals 2 | complete 2 | "
            "average per complete goal $0.95") in out


def test_window_selects_goals_by_merge_time_and_keeps_all_attempts(tmp_path):
    day = 86400
    rows = (_attempt("new", 10, ts=_ts(20 * day)) + [_merge("new", ts=_ts(day))]
            + _attempt("old", 20, ts=_ts(60)) + [_merge("old", ts=_ts(10 * day))]
            + _attempt("again", 30) + [_merge("again", ts=_ts(10 * day)),
                                       _merge("again", ts=_ts(day))]
            + _attempt("bad", 40) + [_merge("bad", ts="not-a-time")])
    out = _lines(tmp_path, rows, "--window", "7")
    assert "window: merged in the last 7 days" in out
    assert "merged goals: 2" in out
    assert "  new: $0.10 | hosts: claude" in out
    assert "  again: $0.30 | hosts: claude" in out
    out = _lines(tmp_path, [], "--window=45")
    assert "window: merged in the last 45 days (exceeds the 30-day retention)" in out
    assert "merged goals: 3" in out


def test_dir_is_optional_and_accepted_on_either_side_of_all(tmp_path):
    sdlc = _sdlc(tmp_path)
    _put(sdlc, [_merge("9")])
    for args in (["--all"], ["--all", sdlc], [sdlc, "--all"], ["--all", ".sdlc", "--by", "goal"],
                 ["--by", "goal", "--all"]):
        result = _cost(tmp_path, *args)
        assert result.returncode == 0, (args, result.stderr)
        assert "merged goals: 1" in result.stdout, args


def test_dir_goal_form_is_not_run_as_the_rollup(tmp_path):
    sdlc = _sdlc(tmp_path)
    _put(sdlc, _hand_sum_rows())
    result = _cost(tmp_path, sdlc, "101")              # #395's per-goal form: the local action log
    assert result.returncode == 0, result.stderr
    assert result.stdout == "cost #101: no phase cost recorded\n"      # not the rollup


def test_bad_arguments_are_refused_with_their_reason(tmp_path):
    _sdlc(tmp_path)
    (tmp_path / "empty").mkdir()
    window = "--window must be a number of days from 1 to 36500"
    by = "--by must be goal, host or model"
    cases = [
        (["--all", "--bogus"], "unknown flag --bogus"),
        (["--all=x"], "--all takes no value"),
        (["--all", "--by", "nope"], by),
        (["--all", "--by"], by),
        (["--all", "--window"], window),
        (["--window", "--all"], "cost needs --all"),
        (["--all", "--window", "0"], window),
        (["--all", "--window", "-1"], window),
        (["--all", "--window", "abc"], window),
        (["--all", "--window", "36501"], window),
        (["--all", "--window", "100000"], window),
        (["--all", "missing"], "not a directory"),
        (["--all", "empty"], "cannot read config.json"),
        ([".sdlc"], "cost needs --all"),
        ([], "cost needs --all"),
        (["--all", ".sdlc", "b"], "cost --all takes at most one directory"),
    ]
    for args, reason in cases:
        result = _cost(tmp_path, *args)
        assert result.returncode == 2, (args, result.stdout)
        assert f"phase_report.py cost: {reason}" in result.stderr, (args, result.stderr)
        assert "usage:" in result.stderr, args
        assert result.stdout == "", args


def test_unreadable_file_is_warned_and_bad_lines_are_skipped(tmp_path):
    sdlc = _sdlc(tmp_path)
    _put(sdlc, _attempt("1", 10) + [_merge("1"), "not json", "[" * 100000, "[1]"])
    (sdlc / "events" / "x.jsonl").mkdir()
    result = _cost(tmp_path, "--all", sdlc)
    assert result.returncode == 0, result.stderr
    out = result.stdout.splitlines()
    assert "warning: 1 journal file(s) unreadable; totals are incomplete" in out
    assert "  1: $0.10 | hosts: claude" in out


def test_two_idless_ends_close_two_starts(tmp_path):
    tokens = dict(tokens_in="10", tokens_out="20")
    pair = [_end("1", **tokens), _spend("1", "10", **tokens)]
    again = [_end("1", ts="2026-01-01T00:00:01Z", **tokens), _spend("1", "10", **tokens)]
    out = _lines(tmp_path, [_start("1"), _start("1")] + pair + again + [_merge("1")])
    assert "  1: $0.20 | hosts: claude" in out


def test_an_idless_end_takes_no_spend_from_another_phase(tmp_path):
    tokens = dict(tokens_in="10", tokens_out="20")
    out = _lines(tmp_path, [_end("1", "plan", **tokens), _spend("1", "70", **tokens),
                            _merge("1")])
    assert "  1: $0.70 (incomplete: 1 unpriced attempts) | hosts: claude" in out


def test_a_model_only_on_the_spend_row_sets_the_host(tmp_path):
    # the spend is a second later than its end, so it is not the group's first row
    out = _lines(tmp_path, [
        _end("1", model="", attempt_id="s"),
        _spend("1", "10", attempt_id="s", ts="2026-01-01T00:00:01Z"), _merge("1")])
    assert "  1: $0.10 | hosts: claude" in out


def test_only_a_positive_unpriced_turns_count_makes_a_phase_partly_priced(tmp_path):
    out = _lines(tmp_path, [_end("1", attempt_id="n", unpriced_turns="-1"),
                            _spend("1", "10", attempt_id="n"), _merge("1")])
    assert "  1: $0.10 | hosts: claude" in out
