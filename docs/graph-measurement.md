# Does the graph help find code to reuse? The method and the stop rule

This page is the rule for [#2489](https://github.com/Agrim-Intelligence/sigma/issues/2489), stage 1. It is
written and committed before the first run. `tools/graph_replay.py run` refuses to start unless this page, the
tool, every `.py` file under `skills/sigma-kg/scripts/` and `skills/sigma-loop/scripts/` and every file under
`skills/sigma-kg/schema/` are committed, unmodified and not symlinks, and its report prints their git hashes. No model is called.

## The question and the decision

Should the [knowledge graph](knowledge-graph.md) push function candidates at a goal? Replay past goals: take
the repository as it was before each goal, ask for the functions the goal is likely to reuse, and compare a
ranker that follows graph links with rankers that do not.

- **Primary endpoint (the only one that decides):** reused functions, recall@10 = |top 10 and truth| / |truth|
  per goal, averaged over goals. Compared: the graph arm minus the **strongest** non-graph arm (the highest
  mean of N1 to N4), in points. So the graph must beat every non-graph arm by the threshold.
- n = the goals with a non-empty truth.
- n < 30, or partial builds on more than 5% of the goals that were built: **no verdict (do not push)**.
- Otherwise, graph mean minus the strongest non-graph mean of at least 10.0 points: **function candidates may
  be pushed**, by this exact ranker only. The shipped `find` does not rank, so the verdict says nothing in
  its favour.
- Otherwise: **do not push**.

A run with a `--tip` other than the one below says "no verdict". No other figure changes the verdict. The
thresholds and weights never change after the first run. If the tool has to be fixed after a run, the results
record both runs and why.

## Sample

TIP = `950957edd29a6f5860efaed3eeec740c51d69f4a`

Every goal on TIP's first-parent line that these subject shapes find, with no sampling. A commit belongs to goal
G when its subject has one of them, and G is an issue in the snapshot:

| Shape | Subject |
| --- | --- |
| title, goal, pull request | ends `(#G) (#PR)` |
| one part of a goal | ends `(#G, part N) (#PR)` or `(#G part N) (#PR)` |
| goal first | starts `#G` and ends `(#PR)` |
| merge of the goal branch | is `Merge pull request #PR from <owner>/sdlc/G` |
| old form | starts `sdlc: G` |

A number read this way can be a pull request; the snapshot says which, and such an entry is counted as "not an
issue". A subject that names several goals in one pair of parentheses, or that has none of these shapes, is not a
primary commit.

**Earlier slices.** A commit older than the goal's first such commit whose subject names `#G` (for example
`(#G part 1) (#PR)` or `#G slice 2a`) is also a goal commit: it moves the base back and its new references are
part of the truth. The other choice was to drop such goals; counting them keeps the sample and keeps the
earlier work out of the base. A commit that only mentions `#G` is counted the same way, which can add another
change's references to that goal's truth, equally for every arm.

The **base** is the first parent of the goal's oldest commit.

**Late-filed goals.** A goal whose issue `created_at` is later than the committer time of the goal's **own
first commit** is left out of the primary, counted, and reported on its own. The comparison is with the goal's
first commit and not with the base commit: the base is only the previous merge on main, so an issue filed while
main was quiet is newer than the base and still written before the work. Only an issue filed after the goal's
own first commit can describe work already done.

**Limit of this rule.** A squash merge leaves one commit on main, so a goal's "first commit" is often the merge
itself. An issue filed in the middle of the work, before the merge, then counts as not late. The report therefore
also gives, descriptive and never deciding, the same arms for the primary goals whose issue was filed before the
**base commit's** time. That set leaves out every issue written during the work, and also some written before it.

**Paths.** A test file has a `tests` path component or is named `test_*.py` or `*_test.py`. Always excluded:
`.sdlc/`, release notes and version manifests. A source file is any other `.py` file.

**Exclusions**, each counted by reason: issue not found (404); not an issue; no parent commit; more than 40
non-test `.py` files changed; no non-test `.py` change; the goal's own record found in the base tree; partial
graph build; no reused function (excluded from n). "Partial build" also covers a graph that fails schema
validation (any finding) or that produced no fragment.

## What every arm sees

**Candidates (all arms, identical):** every function and method (not classes) in non-test `.py` files at the
base, as `graph.py`'s parser reads them.

**Words (all arms, one function).** Every run of letters, digits and `_`, lower-cased, followed by its snake
and camel parts. Camel case is split before lower-casing. Parts and runs shorter than 3 are dropped. A match
is equality of two words, never a substring. Matching is done by the tool on the base file contents, so case
is ignored everywhere.

**Query (all arms, identical):** the issue title as it read at the base commit's time (what the first later
rename in the timeline replaced, else the current title). `#N` is removed, then the words, then these
stopwords, then duplicates, and the first 20 are kept: and, are, but, can, cannot, does, for, from, has, have,
into, its, make, not, one, only, should, that, the, their, them, then, there, these, this, use, was, when,
where, which, while, will, with, without

A secondary query adds the issue body. It is labelled **"may contain later edits"**, because GitHub's REST API
keeps no body history.

**Shared base score S(f):** BM25 with k1 1.2 and b 0.75. The document is the words of the function's whole
source span; a query word counts 2 more when it is in the function's name and 1 more when it is in its path;
the length is the span's lines. The corpus is the candidates. S'(f) = S(f) / max S.

## Arms

F(file) is the highest S' of the file's functions. Every tie is broken by path, then line.

| Arm | Score |
| --- | --- |
| N1, plain | S' |
| N2 | S' + 0.5 F |
| N3, popularity | S' + 0.25 R |
| N4 | S' + 0.5 F + 0.25 R |
| Graph | S' + 0.5 F + 0.25 N(file) |

R(f) = log(1 + c) / the highest such value, where c is the number of other non-test `.py` files at the base
whose words contain the function's name. It is counted from text, with no graph. N(file) is the highest F of
the neighbour files: joined by an `imports` edge either way, or `planned` or `reused` by the same goal node of
the base graph. Against N2 the only difference is the graph links.

**Also reported, never deciding.** The shipped `find`: for each query word in order, `graph_query.match` then
`graph_query.walk` (depth 2, budget 10000); its function nodes that are candidates (no classes, no test
files), in the order returned; the lists are merged round-robin, duplicates dropped, first 10.

## Ground truth (no model)

Candidates at the base that the goal's commits newly reference. For each goal commit and each added or modified
non-test `.py` file (renames followed): the targets referenced after, minus the targets referenced before. A
reference is one that `ast` alone resolves:

1. a bare name defined at module level in the same file;
2. `from M import n`;
3. `a.n` where `a` comes from `import M`, `import M as a`, `from P import M` or `a = _load("M")`, and
   `_load("M").n`;
4. `self.n` or `cls.n` to a method of the enclosing class.

Only the loader named `_load` is followed: calls through `_load_loop_script`, `_sibling` or `_load_sibling` are
not references, for every arm alike.

`M` is the file of that name beside the referring file, else the only base file with that name, else it is
ignored. A reference inside a function whose body already existed at the base is moved code and is skipped.
Only targets that are base candidates and still exist after the commit count. Dynamic dispatch is missed,
equally for every arm.

## The leak guard

Each goal is built in a private clone the tool makes and removes; the source repository is only read. Before
every build the checkout must pass four clauses, each able to refuse on its own: HEAD is the base; no changed,
untracked or ignored file outside the graph's cache; no goal commit is HEAD or an ancestor of it; no plan,
research or acceptance file of this goal is in the base tree. The last one excludes the goal and counts it; any
other refusal aborts the run. `control` plants one leak per clause and succeeds only if each is refused by its
own clause.

## What the report gives besides the verdict

Every arm's mean recall@10 and recall@5. For the graph against the strongest non-graph arm: mean, median,
quartiles, wins/ties/losses, a bootstrap 95% interval (10000 resamples, seed 2489), and splits by area and
month. Exclusions by reason.

Secondary and descriptive: the same arms on the title-and-body query; late-filed goals; goals filed before the
base commit; recall for changed
source files and changed test files that existed at the base (a file scores its best function, or BM25 over its
text and path when it has none; the graph version adds 0.25 N; tests are ranked among test files); the count of
new files, which cannot be found and are not scored; recall on the `reuse` and `extend` rows the goal's own
research record names (few goals have them).

## Expected size and known bias, stated before the run

The plan review estimated about 44 usable goals with a median of 2 targets, so the interval may be about as
wide as the 10-point threshold. That estimate used only the `(#G) (#PR)` and `sdlc: G` shapes (211 goals at
TIP); with all the shapes above TIP has 241 goals. It also estimated that about 96% of targets are reachable through an import or
`_load`, which the graph arm's links follow: read a graph win with that in mind.

## Departures from the plan

The plan at `.sdlc/plans/2489.md` is left as reviewed. This page differs from it, all before the first run:

- the sample takes more subject shapes than `(#G) (#PR)` and `sdlc: G`;
- an issue is late-filed against the goal's first commit, not the base commit, and the base-commit cut is added
  as a descriptive figure;
- the frozen set also holds `skills/sigma-kg/schema/`.

## Running it

```
python3 tools/graph_replay.py snapshot --source FULL --tip TIP --repo OWNER/NAME --out SNAP
python3 tools/graph_replay.py control  --source FULL --tip TIP
python3 tools/graph_replay.py timing   --source FULL --commit SHA
python3 tools/graph_replay.py run      --source FULL --tip TIP --snapshot SNAP --out DIR
```

`FULL` is a full clone made for this (a shallow or partial one is refused). `snapshot` is the only step that
uses the network (`gh api`, GET); its file holds issue text and stays in a scratch directory. `--out` must be
outside this repository. POSIX only, Python 3.10 or newer; tried only on Linux with 3.13.

`run` appends each finished goal to `DIR/goals.jsonl`, stops after `--max-seconds` (default 6000, exit 4) and,
run again with the same `--out`, skips what is finished. A changed rule, tool, loaded script or snapshot is
refused. `goals.jsonl` is rewritten on a resume through a temporary file and a rename, so a kill cannot lose
finished goals. The limit is checked before each goal, so a run can pass it by one goal. `report.md` is written
only when every goal is done. Outputs hold goal numbers, figures, months and
areas, no issue text and no machine paths.

**Cost.** One graph build and one scoring pass per goal, in one process. Measured with `timing` on a 4-CPU Linux container,
graph build only: 4.5 s at the oldest first-parent commit (311 files) and 15.3 s at TIP (2408 files). The
independent code review of this tool measured a full pass, without printing any arm figure: about 40 minutes,
about 25 s for each late goal, 69 s for the first one, and a peak of about 1 GB of memory. It used the narrower
goal set of 211, so the 241 goals here will take longer. At 10x the goals and
10x the tree this is days, over many resumed runs; at 100x the graph passes its memory budget, builds go
partial and the rule gives "no verdict".

## Stage 2

Stage 2 (a paid model run) is not built. `python3 tools/graph_replay.py stage2` reads only
`docs/graph-stage2-approval.json`, and only when it is committed and unmodified: without `approved_by` it exits
2 "no recorded approval", without a positive `spending_limit_usd` it exits 2 "no spending limit", and with both
it exits 3 "stage 2 is not implemented". Nothing from a snapshot or an issue is read as approval.
