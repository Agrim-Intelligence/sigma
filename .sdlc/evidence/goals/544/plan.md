# Plan: #544 hold goals whose files or contracts overlap in-flight work
**Goal**: #544 · **Lane**: large · **Base**: 9df626e (1.0.44) · one PR · code worktree `.sdlc/work/544`
**Inputs**: `.sdlc/research/544.md`, `.sdlc/acceptance/544.md` (not edited), issue amendment AC-5..AC-8.

## Scope
**In**: AC-1, 2, 3, 5, 6, 7; AC-8 shadow log and report; an AC-4 baseline count verb; recheck at `work.py pr` and `work.py merge` with the actual changed files.
**Deferred (the issue stays open)**: ledger transport of footprints (versioned contract change), trial merge against other branches, footprint growth after plan approval beyond the `pr`/`merge` diff recheck, plan-approval refusal on an unreadable footprint, 7-day escalation to the owner, ledger claims as a second in-flight source (the in-progress label covers claims), the "printed pair goes to a person" step beyond a printed line.
**Not closable by a PR**: AC-4 (30 days of counts) and the human review in AC-8.

## Rules (the whole behaviour)
1. **Config** `contention`: `mode` is `on` or `off` only when written exactly, anything else is `shadow`; `share` is `comment` only when written exactly, anything else is `none`; `shared_files` defaults to `["CHANGELOG.md"]`. A non-object block reads as defaults.
2. **Footprint (declared)** is the last `## Footprint` section of the dossier that `review_context.phase_doc_file(sdlc, goal, "research")` resolves (slugged names included): `blast_radius:` (repo-relative file or `dir/`) and `contracts:` (names matching `[A-Za-z0-9_.:/-]{1,200}`). Rejected, for declared entries only: `..`, leading `/`, a space, `*` or `?`, `.` alone, more than 200 entries, a dossier over 1 MiB (`[`/`]` are literal). No section, no entries or any rejection = **no declared list**: one stderr line on a rejection, and the goal is **never held and never holds**, at pick, `start plan` or merge, whatever its diff says (AC-3).
3. **Match** is literal: each path is stripped of leading `./` and trailing `/`, then compared by `waves._covers` both ways (exact or directory prefix). `waves.clash`/`_norm` are **not** called: they truncate at `*?[` and treat an empty list as `*`. Contracts match by exact set intersection. `shared_files` entries are normalised the same way (one with `*` or `?` is ignored with a stderr line); a file entry removes that path, a `dir/` entry removes every path at or under it (a broader declared parent is not removed). Shared files are never subtracted from contracts. Paths under `.sdlc/` are dropped from a diff.
4. **In flight**: open issues with the goal and in-progress labels, all assignees, not parked and not blocked; plus this session's in-flight goals (covers two picks of one batch); plus local awaiting-merge records. Local mode: goal files `in_progress` plus the same two local sets. The candidate itself and goals with no declared list are excluded. A record whose issue and footprint are both unchanged for 7 days is ignored and printed; a local awaiting-merge record is never ignored (another machine sees it only as an in-progress issue, so the 7 days apply there).
5. **Record and order**: the first stage that writes a record (`start plan`, else `pr`) sets `accepted`. A goal is **cleared** once it has proceeded past `start plan` (in `on`, after passing; in `shadow`, always) **or has a PR** (`pr` sets and publishes `cleared: true`; locally a work record with a PR also counts). `cleared` is never set back within a claim; a new claim (the pick moves the goal into in-progress; a resume of an already in-progress goal is not one) resets `cleared`, `accepted` and the diff list, and edits an existing footprint comment the same way. An in-flight goal with a declared list but **no record** is not cleared (unless it has a PR) and is ordered last. At pick, any overlap holds. At `start plan`, publish with `cleared: false`, then read; wait if the other is `cleared`, or its `(accepted, number)` is lower; otherwise set `cleared: true`. At `merge`, write my record if absent, then hold only if the other is `cleared` AND its `(accepted, number)` is lower (an uncleared rival is waiting on us: no deadlock). A written `Blocked by` in the other body naming me means I am not held; if it contradicts the order, print both and say a person decides. In `off` nothing is written, so a goal planned under `off` is judged cleared only by its PR.
6. **pr and merge** (declared list only): the footprint becomes declared plus the diff, `git diff --name-only --no-renames -z <remote>/<base>...HEAD`, split on NUL: literal paths, no 200 cap, no parser rejection, no glob handling (same record, `accepted` kept). `pr` never blocks the push (the work must leave the machine): it warns on **stderr only** (its stdout line is unchanged) and logs. In `on`, `merge` returns `PR #N opened — held: shares <item> with #A; after #A finishes run loop.py verify <sdlc> <goal> then work.py merge <sdlc> <goal>, or footprint.py allow <sdlc> <goal> --with A --reason "..."`. It starts `PR #N opened —`, never `PARK:`, which SKILL.md step 6 and `landing.md` already route to `record review` (no new landing route). A later re-run that returns `PARK:` is recorded parked, which clears `awaiting_merge`, so the goal leaves flight. **A held PR keeps holding later overlappers** (awaiting-merge, never stale) until it merges (reconcile records done), is closed (reconcile parks), is recorded parked, or the later goal gets `allow`. Nothing re-runs the merge by itself: doctor and `footprint.py report` list held PRs with both commands.
7. **Shadow**: every check of a candidate with a footprint appends one record (goal, stage, others, item names) to `.sdlc/state/contention-shadow.jsonl`, rotated at 1 MiB; no hold, no refusal. `off` does nothing at all: no read, record, log or hold. `on` logs too.
8. **Errors** (unreadable list, comment, dossier or state dir) never stop a pick, a phase or a merge; each is one stderr line naming what was not checked.
9. **Sharing**: `share: none` posts nothing and reads no footprint comments. With `comment`, one comment per goal issue marked `<!-- sigma:footprint -->`, edited in place, holding a fenced JSON block (declared paths, contracts, diff paths kept literal, `cleared`); read through `fetch_comments_strict` (trusted authors only), either brand spelling. The server `createdAt` of the first post is `accepted`, except that a reset claim writes a new `accepted` into the block; without sharing it is local time. **Edits address the numeric comment id**: `gh_api._comment` returns `id` = node_id (gh_api.py:456-465), which REST PATCH refuses, so it also carries `databaseId` (REST `id`; on the `gh` fallback parsed from the `url`'s `issuecomment-<n>`); with no numeric id, print "not updated" and post no duplicate. If the body would pass 60,000 characters, diff paths are published as their parent directories (coarser, errs to waiting). **Freshness**: `start plan`, `pr` and `merge` read rival comments uncached; only the pick may use the cache keyed on issue `updatedAt` (a comment edit may not move it; unmeasured).

## Files
| File | Change |
| --- | --- |
| `skills/sigma-loop/scripts/footprint.py` (new) | Owner of the whole rule set above; hides parse, match, record store, transport, order, log. Public: `pick_hold`, `on_claim`, `start_plan_refusal`, `recheck`, `shadow_stats`, `held_prs`, CLI `report`, `baseline`, `allow`. Source and git runner are passed in |
| `skills/sigma-loop/scripts/loop.py` | wrapper `_contention_pick_hold` right after the dependency hold; one `on_claim` call after a claim succeeds; `contended` list for the empty-pick line and `--land`, and `_next_untraced`'s unlabelled-backlog note runs only when `not held and not contended` |
| `skills/sigma-loop/scripts/phase_gate.py` | `start_refusal`: `if phase == "plan": return footprint.start_plan_refusal(...)` |
| `skills/sigma-loop/scripts/work.py` | wrapper `_contention_merge_hold`; one call in `merge`, one in `pr` |
| `skills/sigma-loop/scripts/sources.py` | `list_in_flight()` (via `_list_issues`, updatedAt and body) and `footprint_comment(goal, body, comment_id)` (behind `hsg.blocks_issue_write`) |
| `skills/sigma-loop/scripts/gh_api.py` | `update_issue_comment` (REST PATCH by numeric id, idempotent); `_comment` also carries `databaseId` |
| `skills/sigma-loop/scripts/legacy.py` | add `<!-- sigma:footprint` to `MARKERS` |
| `skills/sigma-doctor/scripts/doctor.py` | `_contention_row` beside `_dag_shadow_row`: mode, share, checked picks, would-be holds, days, held PRs; says "covers this checkout only" when `share: none` |
| `skills/sigma-init/templates/config.json.tmpl` | `contention` block and `_contention` note (planned file names become visible on a public repo with `comment`) |
| `skills/sigma-research/SKILL.md`, `skills/sigma-loop/references/picking.md` | prose (Task 6) |
| `docs/configuration.md`, `docs/parallelism.md`, `docs/enforcement.md` (generated), `docs/launch/write-surface.json`, `CHANGELOG.md` | docs and ratchets |
| `tests/test_footprint.py`, `tests/test_footprint_hold.py` (new) | pure rules; seams |

`zones.py classify` is run at Implement on each path; no existing file is restructured (one seam each).

## Tasks
Test runner: `PY=$HOME/.sigma-venv312/bin/python`, run from the worktree. Each task: write the tests, see them red, write the code, see them green, then run its mutation controls (M ids below) and see red for each, restore.

**T1 Rules, pure** (rules 1-3, 5). `tests/test_footprint.py`: settings strictness; parser accept and each rejection; literal match (bracket path, path with a space); shared entries (`./` spelling, `dir/`); `order(mine, other)` table including no-record; cleared never downgraded. Then `footprint.py`. Run `$PY -m pytest tests/test_footprint.py -q`.

**T2 Records and pick hold** (rules 4, 7, 8). Record store `.sdlc/state/footprints/<stem>.json` (already ignored; records not in flight and untouched for 30 days are pruned). `list_in_flight`, `pick_hold`, loop wrapper. `tests/test_footprint_hold.py` with a fake gh runner modelled on `tests/test_pick_dependency_gate.py`, asserting zero write argv and no lock on a hold, a slugged dossier name (`<n>-slug.md`) read, a new claim resetting `cleared`/`accepted` (a resume not), `off` reading and writing nothing, no unlabelled-backlog note when everything is contended, claim after the rival closes, two picks of one `next-batch`, `--land`, local mode, shadow claims and logs, broken state dir still claims. Run `$PY -m pytest tests/test_footprint_hold.py tests/test_pick_dependency_gate.py -q`.

**T3 After research** (rule 5, AC-6). `start_plan_refusal` and the `phase_gate` line. The refusal text carries the whole instruction, so no budgeted prose needs it, and works for both drivers: shared item and goal, `loop.py release <sdlc> <goal> "waiting on #A"`, then "in the loop, pick another goal; under `--land`, end the run and run `--land <goal>` again after #A finishes"; redo research on resume if a contract is shared. The release keeps its ordinary audit comment (it undoes a claim; the hold writes nothing). Tests drive `phase_report.py start <dir> <goal> plan --model off` through `main`: exit 2 in `on`, exit 0 in shadow (and `cleared` set), two racers give exactly one refusal, a rival whose comment body changed while its `updatedAt` did not is read afresh, a record-less rival does not refuse. Run `$PY -m pytest tests/test_footprint_hold.py -q` and `$PY -m pytest $(rg -l 'phase_gate|phase_report' tests) -q`.

**T4 Sharing** (rule 9). `update_issue_comment`, `databaseId`, `footprint_comment`, marker, pick-only read cache. Tests: `none` posts and reads nothing; `comment` posts once then edits, against a fake whose `node_id` differs from `id` and which rejects a PATCH by node id; `gh` fallback id from the url; untrusted author ignored; legacy spelling read; foreign issue not written; a diff path with a space round-trips. Run `$PY -m pytest tests/test_footprint_hold.py tests/test_legacy_compat.py tests/test_no_direct_gh.py $(rg -l 'gh_api' tests) -q`.

**T5 pr and merge recheck, levers, report** (rules 6, 7). Seam in `merge` after the review gate and independent-review hold, before protection and any arm or merge call (with `auto_merge: off` Sigma merges nothing, so it is not reached). Seam in `pr` after the PR is found or created. `allow`, `report` (checked picks, would-be holds with items, days, held PRs, first day), `baseline [--since YYYY-MM-DD]` (from `actionlog` `recorded` rows: goals with an outcome, those parked or failed whose detail `loop._reason_class` calls `merge_conflict`, per 100; prints "no records" rather than 0; skips bad lines). Tests: held line starts `PR #N opened —`, names both commands, and no merge argv is sent; merge holds the later goal **with no `start plan` run for either** (both records come from `pr`); no declared list is neither held nor holds, whatever the diffs share; diff paths with brackets, a space, and more than 200 files all match; `pr` stdout unchanged while warning; a PARK record drops the flag and the holding; shadow merges; earlier goal merges; `allow` passes; unreadable diff merges with a note; baseline counts. Run `$PY -m pytest tests/test_footprint_hold.py -q` and `$PY -m pytest $(rg -l 'work\.merge\(|work\.pr\(' tests) -q`.

**T6 Surface, docs, ratchets.**
1. Config template and `docs/configuration.md`: `$PY -m pytest tests/test_config_discoverability.py tests/test_docs_template_mismatches.py -q`.
2. Doctor row with tests in `tests/test_footprint_hold.py`: `$PY -m pytest tests/test_doctor.py -q`.
3. `ENFORCEMENT_GATES` rows for both wrappers (the pick row also names the `start plan` refusal), then `$PY skills/sigma-doctor/scripts/enforcement_table.py > docs/enforcement.md`; `$PY -m pytest tests/test_enforcement_table.py -q`.
4. Write surface: `$PY tools/readiness/write_surface.py check . docs/launch/write-surface.json`, add each new row with its true gate text; `$PY -m pytest tests/test_write_surface.py -q`.
5. Research SKILL Output template gets the `## Footprint` block (two keys, "omit if unknown"). Budget headroom there is 46 words and 5 tokens: shorten existing prose by at least what is added; never raise a ceiling. In `picking.md` replace the "goals carry no file-conflict graph" sentence with one of no greater length naming the `contention` hold (orchestrator headroom 43 tokens). `running.md` and `landing.md` are not edited. `$PY evals/phase_context_budget.py` then `$PY -m pytest tests/test_phase_context_budget.py tests/test_skill_structure.py tests/test_skill_smoke.py tests/test_emit_prose.py tests/test_no_direct_gh_prose.py -q`.
6. `docs/parallelism.md` (hold, limits, cost, the three verbs, how to switch to `on`) and `CHANGELOG.md`: `$PY -m pytest tests/test_docs.py tests/test_doc_claims.py tests/test_doc_links.py tests/test_public_surface.py tests/test_public_records_text.py -q`.
7. Run `baseline` on this repo's action log and record the number (or "no records") in the PR body; turning `on` stays the owner's step.

## Cost (computed, not measured)
- `off`, or no footprint on the candidate with `share: none`: zero new network calls and at most one dossier read.
- Candidate with a footprint: one in-flight list per pick (per batch: memoised in `batch["map"]`; session picks are added locally). With `comment`, plus one comment read per candidate without a local dossier and, at pick, per in-flight goal whose `updatedAt` moved; `start plan`, `pr` and `merge` each read every in-flight goal's comment uncached.
- 10x (about 170 in flight): 2 list pages, up to 170 cold comment reads at pick then cached, and 170 at each of the three uncached stages (about 510 reads per goal). 100x (1,700): the list is capped at 500 and truncation is printed as "not all checked"; reads are too many. **This is the ceiling**; ledger transport (deferred) is the answer. Matching is candidates x in-flight x 200 x 200 worst case, in memory.
- Disk: records only for in-flight or recent goals (30-day prune); shadow log at most two files of about 1 MiB.
- Upgrade effect: default `shadow` only reads and writes local ignored files.

## Guards and their named mutation controls
Each mutation is applied alone and the named test must go red.
| M | Break | Test that fails |
| --- | --- | --- |
| M1 | overlap read returns nothing | `test_overlap_holds_with_zero_writes` |
| M2 | "no footprint" treated as `*` | `test_candidate_without_list_is_claimed` |
| M3a-f | drop each parser rejection alone (`..`, absolute, space, glob, over 200, over 1 MiB) | its own case in `test_parser_rejects` |
| M4a / b / c | no shared subtraction / subtract from contracts too / shared entries not normalised or `dir/` matched exactly | `test_only_shared_files_no_hold` / `test_shared_entry_never_hides_contract` / `test_shared_entry_spellings` |
| M5 | contract match removed | `test_same_contract_holds` |
| M6a / b | `mode` accepts any casing as `on` / shadow holds | `test_typo_is_shadow` / `test_shadow_claims_and_logs` |
| M7 | `share` check removed | `test_share_none_sends_and_reads_nothing` |
| M8a / b / c / d / e | at start plan drop `cleared`; drop the order clause; compare number only; read before publish; use the cache | `test_cleared_rival_wins`; `test_earlier_uncleared_rival_wins`; `test_accepted_beats_number`; `test_two_racers_one_waits`; `test_edit_without_updated_at_is_seen` |
| M9a / b / c | at merge drop the `cleared` requirement / the order requirement / "a PR counts as cleared" | `test_merge_ignores_waiting_rival` / `test_earlier_goal_merges` / `test_merge_holds_without_start_plan` |
| M10 | written blocker ignored | `test_written_blocker_wins` |
| M11a / b / c / d | each in-flight exclusion alone: self, parked or blocked, 7-day stale; apply the 7 days to awaiting-merge | one test each; `test_awaiting_merge_never_stale` |
| M12 | session picks not added | `test_two_picks_of_one_batch` |
| M13 | pick seam removed / start-plan line removed / merge call removed | `test_overlap_holds_with_zero_writes` / `test_start_plan_refuses` / `test_merge_holds_later` |
| M14 | `allow` ignored | `test_allow_passes_that_pair_only` |
| M15 | error handling removed | `test_unreadable_never_stops` |
| M16 | diff files not unioned | `test_merge_uses_actual_diff` |
| M17 | untrusted comment accepted / foreign guard removed | `test_untrusted_footprint_ignored` / `test_foreign_issue_not_written` |
| M18 | `off` clause removed | `test_off_does_nothing` |
| M19 | PATCH by node id | `test_comment_edit_uses_numeric_id` |
| M20 | dossier looked up by exact name | `test_slugged_dossier_is_read` |
| M21a / b / c | diff paths through `_norm` / parser rejection / 200 cap | `test_bracket_path_is_literal` / `test_diff_path_with_space_round_trips` / `test_diff_paths_are_literal[over200]` |
| M22a / b | `cleared` downgraded in a claim / not reset on a new claim | `test_cleared_never_downgraded` / `test_a_new_claim_resets_and_a_resume_does_not` |
| M23a / b | record-less rival treated as cleared or ordered first; no-declared-list goal enters the diff check | `test_recordless_rival_is_last` / `test_no_list_never_merge_held` |
| M24 | `contended` left out of the not-held condition | `test_contended_is_not_unlabelled_backlog` |

## Done when
All `## Tests` green; every M control seen red and restored; every T6 command green; the full suite compared with the baseline run (run by the orchestrator, not here); the documented `footprint.py report` and `baseline` commands run once on this repo. **Not measured** and stated so in the PR: two real machines, comment read-after-write delay, a live GitHub run, Cursor and Codex.

## Known limits (state in docs)
Hosts that skip `phase_report.py start` get the pick hold and merge recheck only. Hand merges and `auto_merge: off` are not stopped. Same-second `accepted` with the higher number checking first can let both pass. A goal with no declared list is outside the check even if its diff collides. A rival with no record and no PR (a host that skips `start plan`) does not make anyone wait until the merge recheck. A declared path containing a space, `*` or `?` makes that list unusable. A released goal's record is ignored while it is not in flight and reset on its next claim. Goals on different base branches are held too. A run whose candidates are all held ends as `DONE` with a line naming the holds. The released slot's live agent marker may delay a same-machine re-pick (verify in T3 and record the result).

## For Plan-Review or the owner
1. Ordering is applied only between goals past their pick (rule 5), not "accepted first" at pick: the plain rule lets two overlapping goals run together.
2. `pr` warns and `merge` holds (rule 6): blocking the push would strand work in a container.
3. A held PR waits for a person (`loop.py verify` then `work.py merge`) and meanwhile holds later overlapping goals (rule 6).

## Reuse
- RU-1: `footprint.py` loads `waves.py` and calls `_covers` on its own literally-normalised paths (no fourth matcher; `clash` is unusable because `_norm` truncates at `*?[`).
- RU-2: pick hold sits beside `_map_dependency_hold` and follows the same skip, stderr and `_land_not_taken` pattern.
- RU-3: shadow log copies `dag_pick`'s append, rotate and stats shape, with its own file.
- RU-4: the after-research wait is one branch in `phase_gate.start_refusal`.
- RU-5: footprint comments are read with `fetch_comments_strict`.
- RU-6: the refusal tells the agent to use the existing `loop.py release`.
- RU-7: new parser in `footprint.py`; no machine-read footprint exists.

## Tests
- `tests/test_footprint_hold.py::test_overlap_holds_with_zero_writes`
- `tests/test_footprint_hold.py::test_claimed_after_rival_finishes`
- `tests/test_footprint_hold.py::test_baseline_counts_conflict_parks`
- `tests/test_footprint_hold.py::test_same_contract_holds`
- `tests/test_footprint_hold.py::test_start_plan_refuses`
- `tests/test_footprint_hold.py::test_merge_holds_later`
- `tests/test_footprint_hold.py::test_merge_holds_without_start_plan`
- `tests/test_footprint_hold.py::test_merge_uses_actual_diff`
- `tests/test_footprint_hold.py::test_shadow_claims_and_logs`
- `tests/test_footprint_hold.py::test_candidate_without_list_is_claimed` pin: a goal with no footprint is already claimed on the base (AC-3 keeps that behaviour)
- `tests/test_footprint_hold.py::test_only_shared_files_no_hold`
- `tests/test_footprint_hold.py::test_comment_posts_once_then_edits`

## Red record
Changed after Implement (needs re-review): `## Tests` names behaviour tests instead of the two whole files.
`footprint.py` was written before its tests, so no red was recorded then. The red is recorded afterwards, with the final
test bytes, against the base sources plus a no-op stand-in module as `footprint.py` (public functions return None or
empty). `test_comment_posts_once_then_edits` is the two-machine comment-sharing hold test; against the stand-in it fails
at the first post, before it reaches its hold line.
The pure-rule tests in `tests/test_footprint.py` and every test in `tests/test_footprint_hold.py` that is not listed
above have no red-before-green proof. They run in the full verify.

## Test map
- AC-1: `tests/test_footprint_hold.py::test_overlap_holds_with_zero_writes`
- AC-2: `tests/test_footprint_hold.py::test_claimed_after_rival_finishes`
- AC-3: `tests/test_footprint_hold.py::test_candidate_without_list_is_claimed`
- AC-4: `tests/test_footprint_hold.py::test_baseline_counts_conflict_parks`

## Amendment criteria
Not in the acceptance record, so kept out of the test map. All in `tests/test_footprint_hold.py`:
AC-5 `test_same_contract_holds`; AC-6 `test_start_plan_refuses`; AC-7 `test_only_shared_files_no_hold`; AC-8 `test_shadow_claims_and_logs` (the human review is the owner's).
