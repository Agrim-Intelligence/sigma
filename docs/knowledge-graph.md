# Knowledge graph

The optional, self-improving project memory. Back to the [README](../README.md).

## Self-improving knowledge graph (optional, off by default)

Sigma can accumulate a **knowledge graph** of what it learns, so research and analysis compound
across runs instead of evaporating — and it gets *sharper* over time, not noisier. It's **opt-in**
(`knowledge_graph.enabled: false` by default) and built by an external tool (default **graphify**,
`pip install graphifyy`) — the core stays zero-dep.

**Write side — what feeds it** (two objectives: *enhance the learnings* and *build a knowledge base
around the code*):
- **External research** — every `WebSearch` / `WebFetch` is auto-captured to
  `.sdlc/knowledge/research/web/` by a fail-open hook (only when KG is enabled; a hard no-op otherwise).
  The breadcrumb is a *scrubbed summary* — source + subject + a short excerpt with secret-shaped
  substrings redacted, never the raw page — and `.sdlc/knowledge/` is gitignored, so captures stay local.
- **Internal analysis** — durable findings and Retrospective **lessons** you write to
  `.sdlc/knowledge/analysis/`.
- **The code** — graphed too, but only at `scope: full`.

Turn it on in `.sdlc/config.json`:
```json
"knowledge_graph": {
  "enabled": true,
  "scope": "full",
  "builder": "graphify",
  "auto_refresh": false
}
```
`scope` is **`full`** (code + external research + internal analysis) or **`research`** (skip code —
internal analysis + external research only). Then **`/sigma-kg`** builds, refreshes, and queries it;
a query does not save anything by itself. Saving the answer back into the graph is a separate step,
`graphify save-result` (the `/graphify` skill's query flow calls it), which files the answer under
`graphify-out/memory/` for the next build to read; that is what makes each query improve the next. The bare
`graphify query` command only prints (and appends to graphify's own query log, outside the graph). Checked against the installed graphify's help and source on 2026-10-14.) The builder is a **soft dependency**: if it isn't installed, `/sigma-kg` says so and the rest
of the SDLC runs unaffected.

`auto_refresh: true` rebuilds the graph at the end of each Retrospective **without being asked** —
`loop.py record` invokes the builder itself whenever a goal is recorded with a `--retro-grade`, so it
works the same on Claude Code, Cursor or Codex. It needs an **LLM backend for the builder**, and
Sigma never picks one for you (that would silently bill you): with none configured every refresh
fails and says so, `/sigma-doctor` carries a standing row for it that quotes the builder's last recorded words, and a graph that was never built (or has fallen behind the corpus) is announced at most once a day, by whichever fires first — session start or a `loop.py next` pick — on every host. For graphify set one of
`GEMINI_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `DEEPSEEK_API_KEY`, `MOONSHOT_API_KEY` or
`OLLAMA_BASE_URL`. The **first** build extracts the whole corpus; graphify caches per file, so every
later refresh re-bills only what changed — usually the one note Retrospective just wrote. The rebuild at the end of
Retrospective happens at `scope: research` only: `scope: full` is not auto-refreshed (it needs a code extract plus a
merge) and declines by name instead. `/sigma-doctor` reports `auto_refresh: true` with `scope: full` at once, with
the fix.

In the reuse search the graph adds to plain search and never replaces it: see
[reuse and test design](reuse-and-test-design.md#graph-and-plain-search).

### The self-improving loop

A graph that only grows rots into noise. Sigma closes the loop so it stays useful:

- **Find gaps** — a query (or a recall) that comes up empty is logged as a **gap** (`kg.py gap log`,
  done automatically by `/sigma-context`). The graph tracks **what it doesn't know yet**; review it with
  `kg.py gap list`.
- **Prune itself** — `kg.py maintain` reports **stale** notes (citing a repo path that no longer
  exists), **duplicates**, and corpus size vs a threshold, each with the exact **`apply:` command**
  to archive it. Report-only, **archive-not-delete**, and a trim of the shared analysis notes always
  needs your approval — so the corpus self-cleans instead of bloating. The local web captures are
  the one set that may be bounded **automatically**, and only if you opt in
  (`web_retention_enabled: true`): by age and by a byte bound derived from the disk they sit on,
  archived under `.sdlc/knowledge/archive/`, never deleted, the count printed whenever anything moves.
- **Fill the gaps** — when the backlog empties but gaps remain (and budget allows), `/sigma-loop` can
  promote the oldest gap into a fill-goal (research → write analysis → refresh → `gap resolve`),
  budget-gated and parking anything that needs you. The graph **fills what it didn't know.**

The cycle: **enrich → find gaps → prune → fill → repeat** — cleaner and denser every run.

### Context recall — never lose the thread

The **read side** is **`/sigma-context`**: a pre-flight that, before a goal runs, pulls the **relevant
slice** of project memory back into context — retrieval by **relevance, not recency** — so a crucial
earlier finding isn't missed just because the context window flushed. It's gated on the KG (a no-op
when disabled), and `/sigma-loop` + `/sigma-goal` run it automatically at the start of each goal. It
assembles a short, **cited** brief from the **north-star** (vision-first) + the **graph**
(`graphify query`) + **past issues / 🔒 Critical Insights** + the **conventions** (`.sdlc/project.md` +
governing `CLAUDE.md`).

For on-demand pull *during* a run, expose the graph as a live tool: run **`python -m graphify.serve
graphify-out/graph.json`** from graphify's own Python environment (its source defines that entry point; it needs the
`mcp` extra, `pip install "graphifyy[mcp]"`, and a default graphify install raises an ImportError saying so; the server
was read, not started), or use the `/graphify <path> --mcp`
skill flag, or add that server to your Claude Code config. There is no `graphify --mcp` command: the installed graphify
answers `unknown command '--mcp'` (checked 2026-10-14). With the server up, the
agent can query it whenever it hits unfamiliar code, keeping the working window small while the full
history stays a query away. The full closed loop: **record** (issues / journey) → **ingest**
(`/sigma-kg`) → **recall** (`/sigma-context` + MCP) → run.

> Keep `.sdlc/knowledge/research/` and the builder's output (`graphify-out/`) out of git — they're
> machine-accumulated. Commit `.sdlc/knowledge/analysis/` to version your curated learnings.

System graph fragments (typed nodes and edges with evidence on every edge) are specified in [system-graph.md](system-graph.md).

## The local graph (`graph.py`)

A graph of one git checkout, built from its own files with no model and no network. It is a
[system graph fragment](system-graph.md): files, Python functions and classes, imports, the modules loader
functions name, the paths each plan's `## Files` section names (`planned`) and the code each research
record's reuse table marks `reuse` or `extend` (`reused`), and every ADR and PDR file with what it governs and
supersedes ([below](#decision-records-in-the-graph)), and every [goal decision](#goal-decisions-in-the-graph) with
the goal it was made in. Those edges cite a file, a line, that file's
git blob id and HEAD's commit time. It also holds [goals and what they changed](#goals-and-what-they-changed),
whose edges cite a commit id or an issue URL. It does not need
`knowledge_graph.enabled`. Besides your own commands, `reuse.py candidates`
and `check-research --at-research` (only for a report with a `new` row) build it, which may update the ignored fact store
([existing functions before new ones](reuse-and-test-design.md#existing-functions-before-new-ones)).


```
python3 <installed-sigma>/skills/sigma-kg/scripts/graph.py build
python3 <installed-sigma>/skills/sigma-kg/scripts/graph.py build . --out graph.json
python3 <installed-sigma>/skills/sigma-kg/scripts/graph.py status
python3 <installed-sigma>/skills/sigma-kg/scripts/graph.py check
```

`DIR` (default `.`) is any path in the checkout. `build` prints the counts and a sha256 of the fragment;
`--out` writes the fragment itself, replacing the file in one step (a symlink is refused). Tracked files are read from the working tree, so an uncommitted edit is
in the graph; untracked files are counted and not read. Two builds of the same tree, git refs and goal files
(below) give the same bytes.

| Exit | Meaning |
| --- | --- |
| 0 | done, including a build that had to run in memory (the output says why) |
| 1 | the produced fragment fails `sysgraph.py validate`; nothing is written to `--out` |
| 2 | usage, or refused: not a git checkout, no commit, no memory reading, no `fcntl`, Python older than 3.10 |
| 3 | partial, `covered N of M` files: over the memory budget (while parsing, assembling, validating or serialising), or a file too large for it; nothing is written to `--out` |
| 4 | `--out` could not be written (missing folder, not a regular file, full disk); what was there is left as it was |

### Goals and what they changed

**Goal facts.** When the [dependency map](dag.md) refreshes (`discovery.dag.mode` set, GitHub
source), it also writes `.sdlc/state/dag-goals.json`: each listed or outside issue's title (secrets redacted,
at most 200 characters), epic (the one `Part of epic #N.` line), feature and URL. No body or comment is
stored, and no GitHub call is added. `build` reads that file and the stored map, with no network call, and
prints `goals: N, read <age> ago` (N is the number of goals in the file) or `goals: none known`. It makes a
Goal node per goal, `part_of` edges to its epic and feature, `blocked_by` edges from the map, and sets `state`
only while the map says the issue is open or closed. An edge whose issue has no URL or revision is skipped and
counted `goal_no_anchor`.

Limits: titles exist only with the map on and a GitHub source; a goal never listed while open has no title; a
goal gone from the open lists has no `state`; a machine that takes the map from the ledger snapshot gets no
titles; only a full refresh updates them, so the printed age is the file's own. The file keeps at most 5,000
goals, the longest unread dropped first. A file or map written for another repository than the configured
one is ignored. A failed refresh leaves it as it was; a failed write of it prints
`dag: goal facts not saved` and keeps the map. A missing, damaged or over 16 MiB file reads as `none known`.

**`changed` edges** (Goal to File) come from first-parent history up to the merge base with `origin/HEAD`,
else `origin/main`, else `origin/master`. With none of those, HEAD is walked and the output says unmerged
commits may count; with one that shares no history with HEAD, nothing is read. A commit is linked by, in
order: a `Merge pull request #P from <owner>/sdlc/N` subject (goal N); a trailing run of two or more `(#N)`
(all but the last, which is the pull request, at most 8); a single trailing `(#N)` only when N is already a
known goal (goal facts, open or closed issue in the map, plan or research file, `.sdlc/acceptance/N.md` or
`.sdlc/evidence/goals/N/`). Everything else is counted `unattributed`, never guessed. Only files still in the
view get an edge, with the newest 8 commits as evidence. Subjects written by other repositories' rules may
all be unattributed. Because only first parents are walked, a goal that landed on a feature branch which was
then merged to the default branch with a merge commit is left unattributed (the merge commit's subject names
no goal); squash-merged landings are not affected.

A shallow clone's boundary commits are skipped (each would look like it added the whole tree), and `build`
and `status` print `change history is partial (shallow clone)`.

At most the newest 20,000 commits are read (`history: newest 20000 commits only`). `git log`'s output is held
in memory whole, before the budget can look at it, so its bytes (commits times changed paths) are not bounded:
a history of very large commits can pass the budget, and the build then ends with exit 3.

### Asking it a narrow question

```
python3 <installed-sigma>/skills/sigma-kg/scripts/sysgraph.py query --seeds <term>
python3 <installed-sigma>/skills/sigma-kg/scripts/graph.py find <term>
python3 <installed-sigma>/skills/sigma-kg/scripts/graph.py who <file or function>
python3 <installed-sigma>/skills/sigma-kg/scripts/graph.py why <term>
python3 <installed-sigma>/skills/sigma-kg/scripts/graph.py history <term>
```

Questions answer from files, functions and plan or research records. They do not yet follow `changed`,
`part_of` or `blocked_by` edges, and a goal known only from the map or from commits is not matched.

Every question builds the graph of the checkout first (so it costs what `build` costs, and writes the same
cache), then answers a bounded part of it. Nothing runs these for you.

- `query` prints one JSON document, one node or edge per line: `as_of` (HEAD's commit time), `seeds`,
  `unmatched_seeds`, `nodes`, `edges`, `cut`, `not_indexed`, `unread_note`, `gap`, `check`, `check_cut`, and `gap_list`
  when a gap was due.
- `find` prints the same as text. `who` prints one line per file or goal record that imports, plans or reuses
  the file (or one of its functions): its first evidence line, then `+N more`. Files that import come first.
- `why` and `history` cannot be answered yet (`why` does not read the graph's decision records, and `history`
  does not read `changed` edges). They say so, print the `git` command that can answer, build nothing and log no gap.

A path may be written as the answers print it (`pkg/b.py`, `pkg/b.py::run`), with `./`, or in full inside the
checkout. A term is matched on its own, and the first rule with a hit wins for it: exact id or path; then file name,
name without its extension, function or method name, goal number (`681` or `#681`); then the same ignoring
case. Every match is kept. There is no substring or similarity match.

| Flag | Range | Default |
| --- | --- | --- |
| `--depth` (`query`, `find`) | 0 to 6 | `query` 2, `find` 1; `who` is always 1 and refuses the flag |
| `--budget` (`query`, `find`: nodes; `who`: sources) | 1 to 500 | `query` 40, `find` 50, `who` 50 |
| `--dir` | any path in the checkout | `.` |

At most 20 terms. With several, the node budget takes one node from each in turn. `cut` says how much within
the depth was left out; `who` says how many sources were not shown, and how many lines when a source was due
more than once. `who` takes files and functions: on a goal or a plan or research record it says so. Every node and edge names a file and line (a goal: its record, and the issue number
when the goal id is one), a confidence, and `staleness`: `committed` (the cited file's bytes are HEAD's),
`uncommitted`, or `unread`. Evidence from a plan or research record says `recorded, not re-verified`.
`check` is a `git grep` (for `history`, a `git log`; for a goal, a `git ls-files` of its records) you can run to
check the answer, built from what matched: a file's name (its stem for `.py`, its folder for `__init__.py`), a
function's name, or else the term. A goal record, and a file nothing imports or names, also gets a
`git ls-files` that shows it exists. `check` holds at most `--budget` commands; the rest are counted
(`check_cut`, `checks cut: N`). `why` and `history` match only tracked file names. In text output, control,
format and separator characters from names are written as `\uXXXX`; a check command leaves them out of the word
it searches for, or uses `*` in a path.

| Exit | Meaning |
| --- | --- |
| 0 | answered, an empty answer too |
| 1 | the assembled graph fails `sysgraph.py validate`; nothing is answered and no gap is logged |
| 2 | usage (a value out of range, more than 20 terms, a term that is only control characters), or refused: not a git checkout, or what `build` refuses |
| 3 | partial build; nothing is answered and no gap is logged |
| 4 | a knowledge gap was due and not recorded; the answer is still printed, with `not recorded: <reason>` |
| 5 | `why` and `history` |

**Gaps.** When no term of a `query`, `find` or `who` matches, each term adds one line to the main checkout's
`.sdlc/knowledge/gaps.md` (`kg.py gap log`; when any term matches, nothing is logged), and the answer prints the
`kg.py gap list` command that shows it. A term the graph never read is still unknown to it, so it is logged too;
when anything was left out, the answer says so beside it (`unread_note`, `note:`), counting the files not parsed
or not read, the paths skipped, the untracked files and the languages without a parser. Terms are stripped of
terminal sequences and control characters, redacted and cut to 200 characters first. The line is written only
when git ignores that file (`sigma-init` sets that up), it is not a symlink and it stays inside the main
checkout. With `knowledge_graph.enabled`, open gaps are what `/sigma-loop`'s gap closing works from.

**Limits.** Absence in an answer is not proof: run the printed check. Calls are not recorded, so `who` on a
function says so and lists the importers of its file, which do not necessarily call it. At most 8 evidence
lines are kept for one edge; the rest are counted (`+N more`, `evidence_cut`). With `core.autocrlf` on, an
unchanged file can read `uncommitted`.

### Loader names

Scripts that load a sibling by name have no `import` line to follow. List the loader functions:

```json
{ "knowledge_graph": { "loaders": ["_load", "_load_loop_script", "_sibling", "_load_sibling"] } }
```

A loader defined in the calling file needs no list: a function there whose one parameter becomes the last part
of the path given to `spec_from_file_location` (`directory / (name + ".py")`, or the last argument of `join`
or `joinpath`, directly or through local variables) is followed by that parameter's position or keyword. If
another parameter also reaches the path (`_sibling(skill, name)`), only a file name that is unique resolves.
Not followed, counted as `unfollowed_loader`: a whole path passed in (`_load(path, name)`), a choice between a
passed path and a name, and two parameters in the last part. Also not followed, and not counted: a wrapper that
only calls a loader, and `handle.attribute` calls. A file that defines its own function of a listed name uses
that definition, so a listed name applies only in files that do not define it.

The list is for loaders imported from elsewhere; a listed name's first argument is the module. Those four are
Sigma's own. `_load("reuse")` (or `"reuse.py"`) resolves to `reuse.py` beside the caller, else
to the only file of that name. A call that cannot be resolved is counted, not guessed: `ambiguous_loader`,
`missing_loader`, `non_literal_loader`, `unfollowed_loader`, `invalid_loader` (a path in the literal).

### Decision records in the graph

Every non-dot file but `README.md` in the two record folders ([format](architecture-doc.md#decision-records)) is
one `ADR` or `PDR` node, tracked or not, readable or not. `build` prints `decision files: N  nodes: M`, `M` counted in
the graph it built; `status` builds no graph and prints `decision files: N`.
Its `governs` edges come from `applies_to`: `everything`, `contract:<name>` and a bare component name go to the
`Repo` node (the last two are counted under `unresolved`), `path:<glob>` to each matching tracked file that has a
`File` node, `feature:<name>` to that unit in the main checkout's `.sdlc/features/` (to `Repo`, not judged, where
that folder does not exist). A record with no other target governs `Repo`. A `supersedes` edge joins a decided
record to a `superseded` record of the same kind. A record failing clause 1, 2 or 3 below is marked `unplaced`,
and `status` lists every one. A file whose name needed escaping (control or undecodable bytes) has a node and no edge.

`graph.py check [DIR]` judges the record files of DIR's working tree. It needs only git, not `knowledge_graph.enabled`.

| Clause | Fails when |
| --- | --- |
| 1 | a file in a record folder is not read as a record: misnamed, not a regular file, unreadable, or over 1 MiB |
| 2 | the record declares nothing: no `applies_to`, an empty or block-scalar one, or no frontmatter |
| 3 | an item resolves to nothing: a `path:` matching no tracked file, a `feature:` not in the registry, an item that can never match, or a prefix with no value. Not asked of `superseded` or `deprecated` records |
| 4 | a `superseded` record that no `accepted`, `superseded` or `deprecated` record `supersedes`; a `supersedes` naming a missing id, itself or the other kind; or a decided record superseding one that is not `superseded` |

Exit 0 pass (with no record files it prints `no decision records exist`), 1 one line per fault
(`clause N: <ADR|PDR|GoalDecision> <path>: <why>`), 2 usage or cannot tell (bad config, a folder that cannot be listed or
leaves the checkout, git failing). `work.py pr` refuses only what the branch broke
([what refuses](architecture-doc.md#decision-records)).

Limits. A bare component name and `contract:` are never judged. A `feature:` unit that exists only on a goal
branch, or that the main checkout has not pulled, reads as missing. A hand-opened pull request is not checked.
Edges grow as records times matched files.

A broad glob on many records is the costly case, and edges are not capped. Measured on 2026-12-24 (Linux container,
4 cores, 15 GiB, Python 3.13.18), 20,000 files and 40 records each with `path:src/**`: `build` made 800,000 `governs`
edges with a 1.46 GiB peak (two runs, 13.6 s and 13.8 s); `check` on the same tree took 0.1 s and 35 MiB, since it
builds no edges. Ten times the files or records means about ten times the edges and was not run. `build` stops at its
memory budget (half of what is available) with `partial` and exit 3; narrow the globs, or use `everything`, which
is one edge per record.

Cost is records times `applies_to` items times tracked files, and nothing is cached. Measured on 2026-12-24
(Linux container, 4 cores, 15 GiB, Python 3.13.18), 100 records of three items each (two `path:` globs that match,
one that does not), two runs: at 3,600 tracked files `check` took 0.6 s and a warm `build` 0.8 s (0.17 s with no
records; 3,771 edges, 38 MiB peak); at 36,000 files `check` took 5.1 to 5.2 s and a warm `build` 5.9 to 6.2 s
(0.7 s with no records; 36,820 edges, 127 MiB). `work.py pr` runs the same check when the repository holds a
record. 1,000 records or 360,000 files were not run; linear extrapolation puts ten times both at about 100 times
the 36,000-file figure.

### Goal decisions in the graph

`build`, `status` and `check` also read every goal decision, whether or not `decision_log` or `rulebook.records` is on:

- the [local decision log](decision-rulebook.md#local-decision-log), `.sdlc/state/decision-outbox/*.json` of the
  **main** checkout (git-ignored, on by default);
- the tracked store, `.sdlc/<store_dir>/*.json` and its `archive-<year>.json` files, of the checkout DIR is in, as ADRs
  are. `store_dir` comes from the main checkout's config. An uncommitted store record in the main checkout is not seen
  from a goal worktree.

Names that start with `_` or do not end in `.json` are not records. Each record is one `GoalDecision` node. Where one id
is in several places, one copy counts and the others are not judged: the loose tracked file, then the archive of the
lowest year, then the local copy. A record that names a goal has a `decided_in` edge to it; any other governs `Repo`.

**No text of a record enters the graph**: not `choice`, `reason`, `rule_id`, `answer`, `area`, `origin` or the raw
`issue`. A file written with `--out` holds a record's id, `how`, date and goal, and on its edge the path of the record
file and the git blob hash of the **whole** file, `choice` and `reason` included. Whoever holds that file cannot read the
text, but can test a guess at it: if a local record's other fields are known and its text is short or predictable, the
right guess gives the same hash. Do not pass on an `--out` file built with local records if that matters. A local goal's
id includes its slug (`0001-x`), which also enters the graph, but only when that goal's file exists. A file whose name is not a record id is shown as `<folder>/<unrecognised:hash>` with no edge. (If git tracks that file it is also a
`File` node under its own name, like any tracked file.)

A goal is named by a number, `12` or `#12`, a local goal id (`0001-x`) or its goal file (`.sdlc/goals/0001-x.md`).

| Clause | Fails for a goal decision when |
| --- | --- |
| 1 | it is not read as a record: a symlink or not a regular file, unreadable, over 1 MiB, not a JSON object, not named as a record id, an `id` that differs from the file name, a `how` that is not `autonomous`, `human` or `imported`; an archive that is not `{"records": [...]}`, or an entry in it that is not an object with a record id |
| 2 | its `issue` is missing or names no goal. `null` means the whole repository and passes |
| 3 | it names a local goal with no file in `.sdlc/goals/` of the main checkout or of DIR. A GitHub number is never judged: that would need the network |
| 4 | not asked: a goal decision records no supersession and no status |

`build` and `status` print `goal decisions: N` (`build` adds `nodes: M`) and list every unplaced one, only where there
is one. `check` prints `goal decisions: N  faults: F` and counts its faults toward exit 1. It exits 2 with
`goal decisions: cannot tell: <why>` when the config is unreadable, `.sdlc/state`, the local log or the store is a
symlink, a folder cannot be listed, or a yearly archive is larger than one 200th of the available memory (or memory
cannot be read). `build` and `status` print that line and go on.

Limits. A fault in a local record turns `check` red on that machine only: CI has no local log, and `work.py pr` never
reads it ([what `pr` refuses](architecture-doc.md#decision-records)). For the same reason two machines on one commit can
build different graphs. To repair a record, edit the named field, or delete the file. Nothing prunes the local log, and
a year's archive grows without limit until it ends in "cannot tell" at the memory bound. Every unplaced record is
printed, never truncated.

Nothing is cached: each run reads and parses every record once. Measured on 2026-12-24 (Linux
container, 4 cores, 15 GiB, Python 3.13.18, warm file cache, two runs, a checkout of two files): 10,000 local records of
about 0.9 KB took `check` 0.3 s (32 MiB) and `build` 0.6 s (62 MiB peak); 100,000 took 2.1 s (117 MiB) and 5.3 s (382 MiB).
With no record they took 0.1 s. An archive of 10,000 records (9.2 MB) took 0.1 s and 0.4 s; one of 100,000 (92 MB) was
over the 82 MB bound of that machine and gave "cannot tell". A cold file cache was not measured.

### The store

Parsed facts are cached by content hash in `.sdlc/state/graph/facts.sqlite` in the **main** checkout, shared by
its worktrees, so only a changed file is parsed again. It is written only if git ignores the database, its
`-wal` and `-shm` files and `build.lock`, and the folder resolves inside the checkout; otherwise the build runs
in memory, as it does when any of those files is a symlink. A deleted store is rebuilt. A damaged one (corrupt,
not a database, failed check, wrong schema, or SQLite reporting `unsupported file format` or `Could not decode`)
is deleted and rebuilt. A locked, busy, full, read-only or disk I/O failure keeps it, and that build runs in memory. To start over, delete the folder `.sdlc/state/graph/` while no build is running. Damage
that SQLite reports as a disk I/O error does not heal by itself; delete the folder. After a complete build the
store holds at most four times the rows that build used; the least recently seen are dropped.

`status` reports the store path, its state (`ok`, `absent`, `uninitialised`, `damaged`, `locked`, `not
ignored`, `refused` for a symlink or a folder outside the checkout), rows, size and how many of this checkout's files are cached. It creates and deletes nothing. It
reports `locked` while a build holds the store exclusively, or holds it without having opened it yet.

### Limits

- Memory budget: half of the machine's available memory at start (cgroup v1 and v2 limits included). A file whose size
  times 100 does not fit in what is left is skipped. There is no time limit.
- Assembly is all in memory, and each build reads and hashes every `.py`, plan and research file.
- Only Python is parsed; every other file is a `File` node only. `unparsed languages` counts, by extension, the
  other code in a fixed table (`LANGUAGES` in `graph.py`): shell, PowerShell, JavaScript, TypeScript, Go, Rust,
  Java, Kotlin, Scala, Ruby, PHP, C, C++, C#, Swift, Objective-C, Lua, Perl, R, SQL and `.pyi`. A file with any
  other extension, or none, is not counted there, even if it is code (`.vue`, `.dart` or a script with no
  extension). No `calls` or `tested_by` edges yet.
- Imports are resolved from the source text: beside the file, then the checkout root, then the standard
  library, then the only path that ends that way; a package wins over a module of the same name. When `X` in
  `from X import name` is found, `name` is looked for only inside `X`. `sys.path` changes are not followed.
- A backticked word in a plan's Files section that has a `/` or an extension is read as a path, so
  `module.function` there is counted under `planned_path`.
- A file is opened without following any link and read no further than its listed size. One that changed between
  the listing and the read is counted as `changed`, one that cannot be opened as `unreadable`; both are named
  under `not read` and stay `File` nodes with no functions or edges of their own, and the build still exits 0.
- Skipped and counted: symlinks, submodules, anything that is not a regular file inside the checkout, paths
  that are not UTF-8, hold a control character or `::`, or are too long for a node id.
- Linux and macOS. macOS and Windows were not run.

### Measurements

Measured on 2026-12-23: a Linux container (kernel 6.18), 4 cores, 15 GiB of memory, Python 3.13.18. Wall time
is the whole `build` command, timed around the process; peak memory is the child process's `ru_maxrss` read from
outside with `wait4`, which was within 1 MiB of the figure `build` prints (`VmHWM`, read after validation and
serialisation);
each row is three runs, the loader names above configured, the operating system's file cache warm. "1x" is a
clone of this repository (3,566 tracked files, 1,312 of them `.py`). "10x" holds that tree plus nine copies
under `c1/` to `c9/`, every copied `.py`, plan and research file made different by a trailing `# copy N`
line (identical files share one cache row, so plain copies would measure nothing), and nine more copies of
each plan and research record at the root under new goal numbers: 45,137 tracked files.

| run | 1x wall | 1x peak memory | 10x wall | 10x peak memory |
| --- | --- | --- | --- | --- |
| cold (no store) | 9.4 to 9.6 s | 193 to 199 MiB | 100 to 116 s | 1,528 MiB |
| warm (nothing changed) | 1.6 to 1.7 s | 188 to 189 MiB | 20 to 24 s | 1,653 to 1,654 MiB |
| after editing one file | 1.6 to 1.7 s | 190 MiB | 19 to 21 s | 1,654 to 1,655 MiB |

1x parsed 2,348 files (17 more were duplicates of another) into 45,379 nodes and 44,844 edges, with a 13 MB
store. 10x parsed 23,480 into 463,267 nodes and 444,260 edges, with a 128 MB store. The memory budget on
this machine was about 7.6 GiB. At 10x a warm build is mostly assembly, validation and serialisation, which this
design redoes each time. 100x was not run; extrapolating linearly from these two sizes it would need about
16 GiB, over the budget here, and end with exit 3.

Editing `graph.py`, `zones.py` or `reuse.py` (or upgrading the plugin, or Python) changes the parser key, so the
next build parses everything again: the store then holds old and new rows, up to four times one build's (51 MB
observed here after three such edits).

Parse memory, one file per fresh process (`VmHWM` after parsing minus before): the five largest tracked `.py`
files here (484 to 773 KB) took 48 to 89 bytes per source byte, which is why the skip rule multiplies by 100.
Generated, very dense files took far more: 725 bytes per source byte for a 2 MB list literal and 942 for 2 MB
of one-name lines. Such a file can push one parse past the budget before the next check sees it. The factor is not
1000, which would cover those, because it would then skip this repository's largest file (773 KB) as too large,
and so make the build partial, whenever less than about 740 MiB of the budget remained.

Goals and history, measured on 2026-12-24 on the same kind of container (kernel 6.18, 4 cores, 15 GiB,
Python 3.13.18). On a shallow clone of this repository (68 commits, 49 walked) a build took 12.5 s cold and
2.2 to 2.3 s warm, against 12.0 s and 2.1 to 2.2 s for the previous `graph.py` on the same clone; `git log`
alone took 0.013 to 0.014 s for 132 KB (one run cold, three warm for each build). Generated repositories with
15 changed paths per commit (about this repository's average): at 680 commits (10x) `git log` took 0.044 s for
562 KB; at 20,000 commits it took 1.3 to 1.4 s for 16.6 MB (139 MiB in git), and a whole build of that 500-file
repository took 8 to 9.5 s at 388 to 396 MiB, and 300,000 `changed` edges. 100x this repository's tree was
not run.

With no network (`unshare -rn python3 <installed-sigma>/skills/sigma-kg/scripts/graph.py build`) a cold build of the 1x clone
exited 0 with the same sha256.
