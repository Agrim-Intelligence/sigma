# Parallelism

Running slices of one goal, or several goals, at once. Back to the [README](../README.md).

## Slice parallelism (optional, off by default)

A goal is planned as slices, and the loop runs them one after another — even when three of them touch
nothing in common. That isn't only slow: a long goal spends **one session's context** on work that had
no reason to share a window, so the last slice starts on a flushed one.

Turn it on:

```json
"parallel": { "enabled": false, "max_concurrent": 3 }
```

Then declare the slices beside the goal's plan, in `.sdlc/plans/<goal-stem>.slices.json`:

```json
[
  {"id": "s0", "title": "extract the config reader", "files": ["config/**"]},
  {"id": "s1", "title": "rewrite the loader", "needs": ["s0"], "files": ["engine/loader.py"]},
  {"id": "s2", "title": "new CLI flag",       "needs": ["s0"], "files": ["cli/**"]},
  {"id": "s3", "title": "migrate the schema", "needs": ["s1"], "files": ["db/**"], "size": "large"}
]
```

`needs`, `files`, `size` (`small` · `large`) and `status` (`pending` · `done`) are all optional.

```bash
slices.py plan     .sdlc "$goal" [--max N]   # the dispatch plan, wave by wave
slices.py frontier .sdlc "$goal"             # what is runnable right now, one id per line
slices.py check    .sdlc "$goal"             # validate only — exit 1 with the problems listed
```

**Waves, not a thread pool.** `plan` takes the runnable frontier (not done, every `needs` already
done), packs a **wave** of mutually non-conflicting slices capped at `max_concurrent`, and repeats.
Widest fan-out goes first, so a wave is never spent on leaves while the critical path waits, and the
ordering is fully deterministic — you can read the plan before anything is dispatched. `check` reports
unknown dependencies, duplicate ids, and **dependency cycles by their members** (you have to know
which edge to break).

**The conflict rule is deliberately paranoid.** Two slices conflict when their `files` globs *can*
overlap — `fnmatch` in both directions plus a literal-prefix check, so `engine/**` and
`engine/graph.py` are correctly seen as the same blast radius. **A slice that declares no files
conflicts with everything** and runs alone: an unknown blast radius is not something you may
parallelise, and one lost edit costs far more than one extra wave. Every slice that *does* declare
files is dispatched with **`isolation: worktree`**, so concurrent siblings can't see or stomp each
other's half-finished work.

**Where this stops, honestly.** `/sigma-loop` runs a wave's slices as **subagents** — fresh isolated
context each, which is a documented, dependable primitive. It does **not** drive the Claude desktop
app's "chips": that mechanism is app-internal and **not a public API for plugins**, so building on it
would be building on something that can move without notice. So a slice marked `"size": "large"` — too
big for one subagent's context — is dispatched as `session`, and the plan **prints the exact command
for you to start**:

```
claude --worktree 0007-cache-s3
```

The loop never runs it for you. It also never shells out to an unattended `claude -p`: that's uncapped
spend (the one exception is `/sigma-orchestrate` at the `unattended` [control level](control-levels.md), whose background launcher is
bounded by the seat limit, a weekly-usage stop and the memory guard), and it would put a second worker on one `.sdlc`, which every state file in the kit assumes never
happens. Leave `parallel` off, or ship no manifest, and every goal runs as one unit exactly as before.

## Goal-level parallelism (optional, off by default)

Slice parallelism above runs ONE goal's implementation concurrently. This is a sibling capability one
level up: running MULTIPLE BACKLOG GOALS concurrently in a single session, each all the way through
its own research-through-PR lifecycle in its own worktree+branch. The target scenario is ONE person on
ONE machine working through a stack of their own assigned issues — not a team coordination mechanism
(the [team ledger](action-log-and-ledger.md#the-team-ledger-optional-off-by-default) already owns that).

Turn it on:

```json
"parallel": { "goals": { "enabled": false, "max_concurrent": 3 } }
```

`loop.py next-batch` returns up to `max_concurrent` goals in one call instead of `next`'s one — with
it off, or only one goal available, it's byte-identical to `next`. That one-goal case is
no longer run inline on hosts with subagents — every returned goal, batch of one included, is
dispatched to its own subagent; `parallel.goals.enabled` controls only how many can run
*concurrently* in one pass, and only with `work.enabled` on (one worktree per goal; off, `next-batch` clamps to one). Each returned goal is dispatched as
its own subagent running the full loop for that one goal; as each finishes, refill the freed slot with
`loop.py next --skip <the other still-live goals>`. **`--skip` is not optional on a refill** — the
existing writer-identity claim check can only tell whether the specific short-lived `loop.py` process
that wrote a claim is still literally running, and that process exits within moments of writing it,
regardless of whether a subagent is still actively working the goal minutes later. Omitting it risks
two subagents picking up the same goal — worse than not parallelising at all. Unlike slices, goals
carry no file-conflict graph: each gets its own worktree and PR, so overlap surfaces later as an
ordinary PR-rebase, not a silently lost edit.

On a host without subagents, `/sigma-loop` calls `loop.py next` for one goal at a time and runs it
inline. The code-level `HANDOFF` stops at 20 goals or the context threshold by default and directs a fresh `/sigma-loop`
session, bounding context on that host. With concurrent goal slots, the cap counts goals already
completed and goals still running; a `HANDOFF` stops new claims while the orchestrator waits to
record its active slots. Independent review still follows `reviewer.py resolve`.

A goal `next-batch` claims but never actually dispatches this run — more picks than free slots, or
one you deliberately leave out of a refill — is not cleaned up on its own: `mark_in_progress`'s
`sdlc:in-progress` label (or, local-goals mode, `status: in_progress`) sticks with no sanctioned way
to clear it short of hand-editing the issue. `loop.py release <dir> <goal> [reason]` is the sanctioned
counterpart to `mark_in_progress` — it removes the in-progress label/board card (or resets the local
status) and leaves an audit comment, without touching the goal label, closing the issue, or spending
any of `budget.max_iterations` (the goal was never actually worked, so it stays exactly as pending as
before it was claimed and can be picked right back up).

See [Zero-touch routines](routines.md#zero-touch-routines-optional-off-by-default) below for how a routine/cron
trigger uses this together with the session-active marker to drain a backlog unattended.

## Memory & sizing (read before running many goals in parallel)

Sigma itself cannot leak resident memory in the classic sense — every verb (`loop.py`, `work.py`,
`handoff.py`, the hooks) is a short-lived CLI that exits after each call; nothing stays resident
between them.

**The dominant cost of driving N goals via [goal-level parallelism](#goal-level-parallelism-optional-off-by-default)
is the N agent sessions themselves, not sigma.** An active session driving tool calls through a
goal is far heavier than an idle chat session — ten idle sessions is not the same memory footprint as
ten active goal slots. `parallel.goals.max_concurrent` is therefore effectively a **memory knob**: size
it to what your machine can sustain running that many *active* agent sessions concurrently, not just
to how many issues happen to be open.

**Token use is a separate sizing axis.** Codex goal and phase children start with fresh context;
Claude and Codex pass durable artifact paths and short outcomes between phases, while independent
review still reads the full relevant evidence. Keep stable instructions before varying goal text
where the host exposes prompt caching, and do not paste prior transcripts into new prompts. Cache
controls and compaction belong to the host, not this plugin; Sigma does not claim to set a
cache TTL or a model context limit. [OpenAI's model guidance](https://developers.openai.com/api/docs/guides/latest-model)
and [Anthropic's prompt caching guide](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)
describe the underlying mechanisms. Measure input, cached input, output, model mix and completed
goals before claiming savings; a cached-token total alone is not a quota or bill.

### The resource guard (derived limits, holds, shed)

Sigma reads the machine (memory, load, pressure, cores) and derives its own limits: a memory reserve
(`resource.reserve_fraction`, 0.20 of total memory), a share cap for all leases together
(`resource.max_share_fraction`, 0.60 of total memory) and a CPU reserve (`resource.cpu_reserve_cores`, one eighth
of the cores, at least 1), each a ratio of THIS machine (every key is in [configuration](configuration.md); a
fraction outside 0 to 1 reads as derived with a note; every default is **uncalibrated**, see the evidence below). Nothing is a
constant copied from a laptop, and nothing here ever pauses a process.

- **Admission, not interruption.** A goal pick is gated by the machine's limits, and a Sigma-spawned model session
  and a `loop.py verify` each take a lease first. When the machine has no room the answer is **HOLD** with a
  reason and a retry time: the picker leaves goals unclaimed, a verify exits 5 (`RESOURCE-HOLD`) without running or writing evidence, and the goal is
  not failed. The hold lifts by itself after consecutive healthy samples (hysteresis), so a dip and a hover do not
  flap. A hold never advertises a retry sooner than 30 seconds, the picker's floor. `resource.mode` is `enforce`,
  `observe` (logs the would-be hold, admits) or `off`; `SIGMA_RESOURCE_MODE` in the environment overrides it on
  every surface, `loop.py verify` included, so `observe` there admits with no config key and `enforce` there
  holds even when the config says `observe`. A verify hold shares exit 5 with the flaky-suite `UNVERIFIED`
  verdict; the stderr prefix tells them apart, and the final receipt records a hold as `RESOURCE-HOLD`, never as `UNVERIFIED`. What a run does on a verify hold (wait, verify again, never a code fix or a review cycle, park after 6 in a row) is [verify-hold](../skills/sigma-loop/references/verify-hold.md) (#2109).
- **Verify workers.** The granted worker count reaches the proving command as a `{workers}` token (replaced by an
  integer before the shell sees it), as `SIGMA_VERIFY_WORKERS`, as `PYTEST_XDIST_AUTO_NUM_WORKERS` for
  `-n auto`, and as `VITEST_MAX_FORKS` and `VITEST_MAX_THREADS`, which vitest 3.x or later reads (exported only when the installed vitest is 3.x or later: vitest 2.x aborts on them), so a
  `bash scripts/verify.sh` that runs vitest no longer starts cpus-1 workers whatever was granted. A positive cap the
  caller already set lower than the grant is kept, never raised. A literal `-n N` is never lowered: a warm cost record that cannot fit N holds instead. That hold records nothing: the cost ring is untouched and its lease is discarded, not released (#2106).
  The variable lowers `-n auto` only where whatever answers xdist's `pytest_xdist_auto_num_workers` hook reads it.
  xdist's own implementation does, but it is registered `trylast` and the hook returns the first answer, so **a
  project `conftest.py` that implements the hook overrides the variable unless it reads it too**. Sigma's own
  `tests/conftest.py` does (#2107): its answer is the smaller of its memory figure and the variable when that is a
  positive integer; unset, empty, zero or non-numeric changes nothing, and the variable never raises the count.
  Measured offline only (a unit test of the hook and a `-n auto` run of that test file at 1, 2 and no cap); a full
  `loop.py verify` of Sigma's suite under a real grant was not run.
- **Shed.** With `resource.shed` at `verify` (the default) and `enforce`, `resource.shed_after` (default 3) critical samples in a row stop the
  verify process group Sigma itself started (TERM, a grace, then KILL). The result is `RESOURCE-HOLD (shed)`,
  exit 5, no evidence, the goal not failed; rerun once admission reopens. The shed run's measured footprint is learned like any other run's, so when it
  was large the rerun of the same goal is admitted with fewer workers; when it was small the count can be the same. A session is never signalled.
- **Cold start.** Until a kind's ring holds one measured unit, a `goal` admits one unit at a time, and so does a `verify`
  run, but a cold `verify` is granted several workers (#2108): the room above the reserve divided by one cold
  per-worker estimate, at most the cpu-derived count and `resource.max_verify_workers`, never fewer than one, and a hold
  when there is no room above the reserve. The estimate is `resource.verify_cold_mb` or, derived, one eighth of total
  memory (uncalibrated; the real `sigma-cloud` per-worker figure is UNMEASURED). A smaller estimate admits more workers
  and an estimate that is too low is caught only by the shed, so the default is deliberately high. The lease reserves
  that estimate until the run has taught the ring, so the first verify of a cloud session no longer runs on one worker
  under `-n {workers}`; a literal `-n N` is still run as written. A
  model session admits up to the room above the reserve divided by the derived session cost, never fewer than one,
  so several supervisors on one machine each get a session. A session lease is taken around each launched session
  and released when it ends; the ring then gets one observation of the session tree (the supervisor, the model
  process and what it started, without a verify that holds its own lease). To seed a ring by hand, write
  `{"session": [<bytes>]}` into `observed.json` in the resource state directory (`SIGMA_RESOURCE_DIR`) while no
  session is running; the bound then follows the measured size.
- **The ring unit.** A ring value is bytes per sizeable process of the run: the lease's peak divided by the larger of
  its workers and the most processes of its tree whose footprint was at least a quarter of the largest (a heuristic,
  so helpers do not count). A `verify` admission is also bounded by 1.5 times the largest whole-run peak, kept in the
  ring `verify_run`; with no `verify_run` data the bound is absent.
- **A killed wrapper.** Before #1917 a `kill -9` of the verify wrapper freed its lease at once (its pid was dead) while the
  command it started kept running, so a second verify was admitted on top of it: measured by
  `tests/test_resource_lease_group.py`. The lease now records the command's process group when the command starts, and
  stays held while any process of that group is alive (a signal-0 probe, never a real signal), until the group is empty
  or the lease ttl (the verify timeout plus 60 seconds) passes, whichever is first. A lease with no recorded group, or a
  platform without process groups, follows its pid alone as before. A group that outlives its wrapper therefore holds the
  lease for at most the ttl; the wrapper's lifeline process stops that group after its grace in the usual case.
- **What the guard cannot cover.** Tests you run by hand outside the verify wrapper; memory used by other
  programs; a host's own subagent fan-out; Windows (the guard refuses there rather than guess).
- **Measured or not.** The macOS and Linux calibration runs are recorded in
  `docs/launch/evidence/resource-guard-macos-calibration.md` and
  `docs/launch/evidence/resource-guard-linux-calibration.md`; both records are measured runs (macOS: an enforce and an off arm; Linux: both arms in a 2 GiB container, where the off arm lost 2 of 4 verifies to the kernel and the guarded arm lost none), and neither fixes a ratio, so the five defaults stay uncalibrated.
  Every clause and the test that covers it is in `docs/launch/evidence/resource-guard-controls.md`.

Two things genuinely grow with a repo's own lifetime and are worth knowing about:

- **Per-process ledger entry files** (`.sdlc/ledger/entries/<actor>-<host>.<pid>.jsonl`, when
  `ledger.enabled`) — one new file per writing process, never compacted, so the count only ever goes
  up: an external audit of one adopter machine found 175 for a single actor after two and a half
  weeks, and `read_all()` unions every one of them at over a dozen call sites, including every claim
  and pre-work check. This is correctness-neutral by design (nothing reads them by name) but it is
  the read cost that grows. Entry-file compaction/coalescing is recorded as later work, not yet
  built, since it touches shared-branch semantics.
- **Append-only local logs** (`.sdlc/state/log/<goal>.jsonl`, when `action_log.enabled`) — grow for the
  life of a goal by design (the log IS the trace); nothing prunes them.

The embeddings cache (`.sdlc/state/embeddings.json`, used by `backlog_check.embed.enabled`) is the one
growth vector that IS bounded: a write drops the previous embedder identity's entries wholesale on a
provider/model swap, and each identity's own entries are capped with evict-oldest, so neither an
identity swap nor ordinary text-edit churn can grow the file without bound. One trade-off worth
knowing: swapping BACK to a previously-used identity no longer comes back cache-warm — it re-embeds
like any other fresh identity, since the old entries are dropped rather than kept around against a
possible return. The cap must also exceed the working corpus, or it never converges: a backlog even
one issue bigger than the cap re-embeds the overflow (`corpus − cap` calls) on every run instead of
settling down, so raise the cap rather than let it thrash.

When the machine turns critical, and when a verify is shed, the guard writes one `incidents/<utc-stamp>-<n>.json` next to `hold.json`: the largest processes with pid, parent pid, resident bytes, age, working folder and a scrubbed command line cut at 200 characters, no environment (#1914). At most 64 KB each, the 20 newest kept; `log.py slots` names the newest one under an hour old. The incident writer reads the process table through `resource_verify` (`ps`, and `lsof` for working folders), each with a timeout; those are the only child processes on this path, and the once-per-transition debounce flag lives in `last.json`, carried forward by the admit writers.

## Overlap with work in flight (`contention`)

Research ends a dossier with a `## Footprint` section:

```
## Footprint
blast_radius:
- src/payments/
contracts:
- cli:loop.py-next
```

Sigma compares it, literally (exact path or directory prefix; contract names exactly), with the footprints of
work in flight: goals in progress, this session's picks and PRs awaiting a merge. A goal with no list is never
held and never holds. The default `contention.mode` is `shadow`: it only logs what it would have held.

With `mode: "on"`:

- **pick**: any overlap leaves the goal untouched and takes the next one (a written `Blocked by` naming it
  wins over this).
- **`phase_report.py start <goal> plan`** refuses (exit 2) when an overlapping goal is already past this point,
  or is ahead in order, and names the `loop.py release` command to run.
- **`work.py pr`** warns on stderr; **`work.py merge`** holds a later goal (`PR #N opened — held: ...`) until the
  earlier one finishes. Both add the files the branch really changed.

A held PR waits for a person: run `loop.py verify` then `work.py merge`, or let the pair through with
`footprint.py allow <sdlc> <goal> --with <other> --reason "<why>"` (kept in this checkout, survives a new claim,
honoured at pick, `start plan` and merge). If the other PR was merged by hand, `loop.py reconcile-merges <sdlc>`
ends its hold.

Verbs: `footprint.py report <sdlc>` (checked picks, would-be holds, held PRs), `footprint.py baseline <sdlc>
[--since YYYY-MM-DD]` (merge-conflict parks per 100 recorded goals, from the action log), and `footprint.py allow`.
`/sigma-doctor` prints one row. To switch to `on`, read the shadow report first and set `contention.mode`.
Before you set `on`: a held PR waits for a person. Sigma never retries it, and it keeps holding later goals
that overlap it until it is merged, closed, parked or allowed.

**Sharing across machines** needs `contention.share: "comment"` on each machine. Each goal issue then carries one
comment with its planned paths and contract names; on a public repository that makes planned file names visible.
Comments from authors other than OWNER, MEMBER or COLLABORATOR (including a bot token with no association)
are ignored.

**Cost, computed and not measured.** No footprint on the candidate with `share: none`: no new network call. With
one: one in-flight list per pick or batch, plus, with `comment`, a comment read per in-flight goal whose
`updatedAt` moved (cached at pick; `start plan`, `pr` and `merge` read them uncached). At about 170 goals in
flight that is up to about 510 reads per goal; the list is capped at 500 and truncation is printed. That is the
ceiling of this design.

**Limits.** A host that skips `phase_report.py start` gets the pick hold and the merge recheck only. Hand merges
and `auto_merge: "off"` are not stopped. Two same-second accepts can both pass. A declared path with a space,
`*` or `?` makes that list unusable. Goals on different base branches are held too. A run whose candidates are
all held ends as `DONE` with a line naming the holds. A goal claimed with the `claim` verb rather than `next`
does not reset the earlier claim's record. A goal idle for 7 days (issue and footprint unchanged) stops
holding; a PR awaiting merge does not. Not measured: two real machines, comment read-after-write delay, a live
GitHub run, Cursor and Codex.

## Goal check

Code shortlists what a goal must be compared with, and the research and plan-review steps judge it; no
model is called by the code. A verified conflict parks the goal for a person before a plan exists.

**Two lines in `## Footprint`** (never bullets; optional, older installs ignore them):

```markdown
outcome: <one sentence: what is true when this goal is done>
decisions: <id>, <id>        (or: decisions: none)
```

`reuse.py brief <sdlc> "<goal>"` prints them, the ids of the decisions a person took (newest 10, no
words) and the `goal_check.py brief <sdlc> <goal>` command to run next.

**Candidates.** Goals in flight (and open goals with a footprint record) that share a path, a contract
or a declared decision id, plus recorded decisions of other goals (closed ones included) that a person
or an agent took, matched by id or footprint.

**Goals.** At most 5 goals are judged: goals in flight first, then, in the room left, the goals of other
records (a person's before an agent's, newest first). The rest are printed as `not judged`.

**Records.** A record the goal names in `decisions:` or answers `undoes` is always judged and takes no
goal's slot, however many there are. Of the other records, at most 5 are judged for each judged goal,
less that goal's named ones (so up to 25 in all); the rest are printed as `not judged`. A goal past the
five that has a named record is printed as `not judged` if it is in flight, and only its named records
are judged. A resolved question takes no slot.

**Answers**, under a `## Goal check` heading, one bullet per id:

- goals, in the research dossier: `- <goal id>: compatible -- <reason>` or
  `- <goal id>: opposes -- "<quote of this goal>" | "<quote of that goal>" <reason>`
- records, only in `<sdlc>/state/goal-check/answers~<goal>.md` (ignored by git):
  `- <record id>: compatible -- <reason>` or
  `- <record id>: undoes -- "<quote of the record>" | "<quote of this goal>" <reason>`

Code verifies each quote against the goal's own text or the record's `choice` and `reason`, never
against the dossier. A quote has 8 characters or more.

| Point | What happens |
| --- | --- |
| `phase_report.py end research`, `start plan` | refused on a missing or wrong answer, a conflict or copied record words; a conflict also parks |
| `work.py record-plan-review` (approving) | the same, plus a conflict the reviewer names |
| pick | a queued goal named in an open question is left unclaimed |
| `work.py merge` | both goals of a pair, or the goal that would undo a record, are held |
| applier | never answers a goal check park |

Only the goal that raised a question is refused; the other goal of a pair continues and cannot merge.
A verified `undoes` of an agent's record passes, and plan review judges it.

**Answering.** A person runs
`goal_check.py resolve <sdlc> <goal> (--with <other> | --record <id>) --reason "<why>"`, then unparks. The refusal and the hold lines print the command with this install's path; the parked
issue shows `<installed-sigma>` in its place.
Close or rewrite the losing goal first: `resolve` releases both. Disarm an auto-merge already armed on
the other goal. The pair is not asked again on that checkout.

**Settings.** It follows `contention.mode`: `shadow` (the default) and `on` both enforce; only `off`
disables it. A missing or rejected footprint never refuses: it prints `goal check: not run` or
`partial`. State is in `<sdlc>/state/goal-check/`; open questions stay until answered. After 90 days a
resolved question's file moves to `<sdlc>/state/goal-check-resolved/`, so it is still not asked again,
and unused answers are deleted. The moved files are never pruned: one small file for each resolved
question. A check lists their names (measured on one Linux machine, warm cache: 2 ms at 1,000 files,
22 ms at 10,000); pick and merge holds do not. `/sigma-doctor` shows the open count and the oldest age.

**Record words stay local.** A plan, dossier, acceptance or evidence file that repeats a matched
record's words is refused at the four phase points and at `work.py commit`, and the plan is not posted
as an issue comment.

**Cost per check** on a GitHub backlog: one listing of goals in flight (1 request per 100), one issue
read for each footprint record not in that listing (records are kept 30 days, so up to every goal of
the last 30 days), one goal text read per judged goal and one for this goal (the word check, only on a hit, reads each
hit record's goal and up to 5 answered goals), plus one comment read per
rival with `contention.share: "comment"`. The applier adds one issue and comment read for each ask it
is about to act on. Judgments stay at most 5 goals and their other records, plus the records this goal
names or answers `undoes`. Time is not measured.

**Limits.** A goal with no footprint is never judged; a queued goal never claimed is not compared; a
rival unchanged for 7 days is ignored. The word check sees copied text (a quote, or 40 characters; a
whole field of 20 to 39), not paraphrase, a raw `git commit`, or a comment an agent writes. State is one
machine's. `resolve` is trusted, not verified, and the hold line shows its command to the running
agent, which can run it; it is still recorded as `human`. A failed goal listing skips goal rivals with
a `partial` line. Hand merges, `auto_merge: "off"`, an armed auto-merge, the `claim` verb and a hand
start are not stopped. Model accuracy, a live GitHub run, two machines, Cursor and Codex are not
measured.

## Measuring a pick (opt-in, #1607)

When a pick is slow, turn the trace on for it:
`SIGMA_PICK_TRACE=1` in the environment, or `loop.py next .sdlc --trace`. Off by default, and
off it writes nothing and adds no `gh` call. On, each pick appends one JSON line to
`.sdlc/state/pick-trace.jsonl`: per named stage (reconcile sweep, auto-unpark sweep, stale-claim
reclaim, release of unstarted claims, pending fetch, dependency hold, the unit/scope/owner gates,
claim writes, and `other` for the rest) the number of `gh` calls by class (list, read, write,
graphql, project) and the seconds. Calls are counted once, at the single transport seam, retries
included; no issue text is recorded. The file rotates at 1 MB to `pick-trace.jsonl.1` (one
generation, so about 2 MB at most). `loop.py pick-trace-report .sdlc` prints each stage's median and
p90 calls and seconds across the recorded picks. The trace measures; it does not change a pick.
