# Core Record Format Contract

The core owns and publishes the format of every record it writes. This directory contains the versioned contract for all record types: vocabulary, validation rules, and golden examples.

## Overview

The Sigma core writes records to the `.sdlc/` directory in several formats and locations. This contract defines:

1. **What record kinds exist** — a closed vocabulary
2. **When they're written** — the conditions and enabled flags
3. **What fields they carry** — the schema per kind
4. **How to validate them** — a standard-library validator

The contract enables downstream readers to read, validate, and ingest core records with confidence that the schema will not break unexpectedly.

## Versioning

**Contract Version:** 1.5.0 (defined in `VERSION` file)

**Versioning Rules:**

- **MAJOR version bump:** Breaking schema change (e.g., removal or renaming of a required field, or splitting a kind into two incompatible shapes)
- **MINOR version bump:** Addition of a new record kind OR a new field added to an existing kind (backward-compatible; old readers still work)
- **PATCH version bump:** Documentation or validation improvements with no schema change

**Freeze Point 1 (this contract):** The nine record kinds listed below are frozen in v1.0.0. Breaking field changes require a major bump; additive kinds require a minor bump.

## Record Kinds

| Kind | Path | When Written | Written by | Schema |
|------|------|--------------|-----------|--------|
| **entries** | `.sdlc/ledger/entries/*.jsonl` | Always (ledger.enabled) | Core | `{id, actor, ts, kind, ...optional}` |
| **events** | `.sdlc/events/*.jsonl` | `journal.enabled`, or a managed-settings lock | Core | `{id, actor, ts, kind, goal, ...per-kind}` |
| **verify** | `.sdlc/state/verify/*.json` | Always (kept at least 7 days after the goal's `done`, then pruned by `goal_state_prune.py`; #458) | Core | `{goal_id, result, ...}` |
| **witness** | `.sdlc/state/witness/*.jsonl` | Always | Core | `{goal_id, witness_line, ...}` |
| **acceptance** | `.sdlc/acceptance/*.md` | P1 GOAL, explicitly captured | Core | JSON-valued frontmatter `{kind, goal, verify_command, drafted}` (`drafted` optional; `criteria_sha256` optional, absent in older records, #2222) plus 3–7 checklist statements, optionally followed by an `## Added criteria` section (`- [ ] <text> (added: <slice>; reason: <why>)`, at most 10; a parser that predates it stops at the next `##` and reads only the original 3–7, pinned by `golden/acceptance/42-extended.md`) |
| **plans** | `.sdlc/plans/*.md` | Always (hash only, body excluded) | Core | `{id, hash, frontmatter, ...}` |
| **goal_frontmatter** | `.sdlc/goals/*.md` | Always (frontmatter only) | Core | `{id, title, phase, ...}` |
| **config** | `.sdlc/config.json` | Always | User/operator | `{goal_default_model, ledger, ...}` |
| **managed_settings** | `.sdlc/managed-settings.json` | S1-G5: written by a policy writer | A policy writer or device mgmt | `{version, status, refreshed_at, locked}` |
| **slice_manifests** | `.sdlc/plans/*.slices.json` | Does not exist yet | TBD | `{goal_id, slices, ...}` |

**The events path moved in 1.1.0 (#2574/S1-G3).** Events are written to `.sdlc/events/*.jsonl` and
are **never published** — nothing stages them to a branch and no teammate pulls them. Two notes on
reading them:

- **One release of legacy history.** `.sdlc/ledger/events/*.jsonl` is no longer written, but every
  reader still reads it, unioned with the new path. The two are disjoint directories, so the union
  never double-counts. Nothing already published there is moved or deleted.
- **The `When Written` column was wrong before 1.1.0.** It read `Always (ledger.enabled)` for this
  row from #244 until #2574/S1-G3. Events have never gated on `ledger.enabled`; they gate on
  `journal.enabled`, the journal's own key and the only one read (the older key it replaced is not
  read at all since #2706). An organisation's `.sdlc/managed-settings.json` may also lock
  `journal.enabled`, and that lock beats the local key either way.

### Entries Kind Vocabulary

The entries stream carries 12 record kinds:

1. `claimed` — a goal claimed by a worker
2. `done` — a goal completed
3. `parked` — a goal deliberately deferred
4. `failed` — a goal encountered a permanent failure
5. `handoff` — work being handed to another worker
6. `ack` — acknowledgment of a handoff
7. `release` — a claim automatically released (auto-reclaim)
8. `note` — a personal note
9. `merged` — a PR actually landed (written after canonical GitHub merge facts are observed; new
   rows carry the ownership/merge-SHA-derived `merged_entry_key`). Historical `merged` rows without
   that field remain valid under this minor contract version; a present key must be lowercase
   64-hex.
10. `merge-armed` — a PR auto-merge was armed (distinct from merged; see ledger.py line 49)

11. `acceptance` — captured P1 intent, with `ref` to the Markdown record and `acceptance_sha256`
    (64 lowercase hexadecimal characters). Ledger opt-in controls this metadata only; the local
    Markdown record is written regardless. Commands and criteria are never copied into the ledger.

12. `lease-renew` — the claim holder's keep-alive (added in 1.5.0, #2076). Same shape as any entry:
    `{id, actor, ts, kind, goal}` with an optional `run_id`. A reader extends a held claim's lease to
    the entry's `ts` only when the entry comes from the claim's holder: the same `actor`, the same
    host token in the writer part of `id`, and a compatible `run_id` (equal, or absent on either side).
    Any other `lease-renew` is ignored, as is one dated more than 15 minutes ahead of the reader's
    clock, and a reader that does not know the kind ignores it. Written at most once per a third of
    the lease TTL by the claim holder; not a team-view kind, so it does not appear in `TEAM.md`.

### Lease renewal (1.5.0)

Adding a record kind is a MINOR bump, approved on #393. Rollout order: a consumer that validates entries
against 1.4 must accept 1.5 before a writer on 1.5 reaches its ledger, because a closed-vocabulary consumer
can stall on an entry kind it does not know. An older Sigma that reads the ledger ignores `lease-renew`
and so keeps treating a renewed claim as expired; upgrade readers first.

### Acceptance records (1.4.0)

Run `python3 skills/sigma-loop/scripts/acceptance.py record .sdlc <goal>` before code.
`<goal>` is an issue number or a local goal Markdown path. The source must contain a
`## Done when` section with 3–7 single-line checklist statements. If absent, the P1 agent writes
a draft file with that section and adds `--draft <file>`; for a GitHub goal the capture posts
the draft back as a comment before publishing the local record. `--verify-command` optionally
records a project-trusted proving command; local frontmatter is inherited when omitted.
Never put credentials in a command or criterion. `record` never rewrites an existing record; it returns it
unchanged. The one exception is `acceptance.py set-verify-command .sdlc <goal> (--verify-command CMD | --clear)`
(#2085): it rewrites the single `verify_command` line, atomically, only while no verify evidence exists for the
goal, the record format and version unchanged. It changes the record's sha256, which the ledger `acceptance`
event does not follow.

Each statement is at most 1024 characters and the whole UTF-8 file at most 32 KiB, including
frontmatter. `kind` is `"acceptance"`, `goal` is the filename stem, and `verify_command` is null
or a nonempty string. `drafted` (added in 1.4.0, optional) is `true` when the agent drafted the
criteria (no `## Done when` in the source) and `false` when they were copied from the source;
records written before 1.4.0 have no `drafted` line, stay valid, and read as unknown.
Values in the flat frontmatter are JSON literals. See
`golden/acceptance/42.md`; validate with `python3 contract/validate.py contract/golden/acceptance/42.md`.
`record` uses atomic create-only hard links; a filesystem without that support refuses. `set-verify-command`
uses an atomic same-directory replace.

Additive in #2222, record format and ledger vocabulary unchanged: `record` also accepts a `## Acceptance criteria`
heading in the source as an alias (written back as `## Done when`; the canonical heading wins wherever it sits) and
writes an optional `criteria_sha256` frontmatter line, the sha256 of the original block, at first record only.
`acceptance.py extend` is then the only writer: it appends `- [ ] <text> (added: <slice>; reason: <why>)` lines under
`## Added criteria` (at most 10, each line at most 1024 characters) and never touches the original block. A parser that
predates the section stops at the next `##` heading and reads the original 3–7 statements unchanged; see
`golden/acceptance/42-extended.md` (the original `42.md` is byte-identical). No ledger field, `vocabulary.json` entry or
golden `entries.jsonl` line changed.

Additive in #535, record format and VERSION 1.5.0 unchanged: `record` stores each original criterion as
`AC-<n>: <text>`. Unnumbered lines are numbered `AC-1` onward; lines that all carry ids keep them (gaps allowed).
Mixed, duplicate or malformed ids are refused. On a feature or bug goal the text after the id must open with the
EARS form (`[WHEN|WHILE|IF|WHERE ..., ]THE <x> SHALL [NOT] <y>`) or `MEASURED:`, `DOC:` or `PROCESS:`, else exit 2.
The type is read once, at first record, first hit wins: a local goal's `type:`; labels `bug`, `enhancement`,
`feature` (enforce) or `documentation`, `docs`, `chore` (warn); a `feat`/`fix` (enforce) or `docs`/`chore` (warn)
title prefix. An untyped goal warns. The 1024-character limit includes the id. Existing records are never renumbered
or linted and stay valid (`golden/acceptance/42.md` is one without ids); `extend` lines get no id and no check.
Retry the same capture after an outage or crash. Draft-comment retries first check the complete
comment for an identical marker and body; concurrent captures or an ambiguous acknowledgement
inside the source's bounded retry can still produce duplicate comments. The record remains unique.

PR publication requires a valid record when `verify.enforce` is on. `loop.py verify` runs the
repository command and recorded goal command through its existing evidence path; the second
runs only if the first passes. A local frontmatter command remains the fallback if the record
has no command. Both run in the goal worktree. Records are verbatim in PR/retro briefs; retro
grades each criterion with evidence. Changing or deleting the record invalidates green evidence. Multiple commands are recorded
as an ordered JSON array in the evidence `command` string; one command retains its literal string.
Keep the record with plan/research when committing a goal so future clones retain its intent.
If the main-checkout copy is lost, restore that file from the goal branch before verification
or publication; do not redraft from a subsequently edited issue. Review briefs can read the
committed local/remote goal branch directly when the main-checkout file is absent.

### Codex usage split (1.4.0)

The `phase` and `spend` events gain two optional numeric fields, written as strings:
`tokens_cached_in` and `tokens_reasoning_out`. They are SUBSETS, never addends:
`tokens_in` already includes cached input and `tokens_out` already includes reasoning, so
billable uncached input is `tokens_in - tokens_cached_in` and output is priced once, from
`tokens_out`. Both are written only for a Codex-measured phase whose rollout reported
`cached_input_tokens`; `"0"` is a measured zero, while an absent field means the split was not
reported (Claude, unmeasured, or a rollout without the split). Old readers ignore them.

### Events Kind Vocabulary

The events stream carries 13 record kinds:

1. `phase` — phase transition event
2. `gate` — gate verdict event
3. `verify` — test/verification event
4. `slice` — work slice event
5. `spend` — token/cost event
6. `retro` — retrospective event
7. `park` — goal park event
8. `scan` — discovery scan event
9. `run_stop` — run termination event
10. `model_choice` — model tier choice event
11. `merge_observed` — confirmation that a PR the core itself opened has merged, written whenever the journal is on (receipt-backed ownership proof is not yet supported: #2680)
12. `review_posted` — an approve, block, or unblock verdict that Sigma posted
13. `ci_observed` — the bounded final CI rollup seen by the merge gate

## Golden Examples

Real examples of each record kind are stored in `contract/golden/`:

- **entries.jsonl** — one line per entries kind (10 lines, including real merge-armed data)
- **events.jsonl** — one line per events kind (13 lines)
- **verify.json** — one real verify file from `.sdlc/state/verify/`
- **witness.jsonl** — one real witness file from `.sdlc/state/witness/`
- **plans.json** — one real plan file's frontmatter and hash
- **goal_frontmatter.md** — one real goal frontmatter file
- **config.json** — core config example

**External inputs** (written by systems outside core):

- **managed_settings.json** — S1-G5: now written by a policy writer (outside the core) to deliver org policy. The core reads it at merge and PR gates (merge gate S1-G5, pr gate #2116). On the first valid read it also writes two local enrolment markers (`.sdlc/state/managed-enrolled.json`, a file in the checkout's git dir) so a later deletion reads as `enrolled-policy-missing`, a refusing status (#423); the markers are not contract records. Atomic write pattern (temp file then rename).

**Deferred kinds** (documented but not yet written):

- **slice_manifests.json** — does not exist in this repo yet; will be added in a later contract version bump

## Vocabulary Source

**IMPORTANT:** `vocabulary.json` is **GENERATED** from `ledger.py` at build time. Never edit it by hand.

To regenerate after ledger.py changes:

```bash
python3 tools/generate_vocabulary.py > contract/vocabulary.json
```

If this checkout also carries a vendored copy of the contract, re-vendor it in the same step with
that checkout's vendoring tool, or the vendored `vocabulary.json` is left stale.

The generator writes LF bytes on every platform, and `contract/.gitattributes` pins `vocabulary.json`
to LF on checkout; a CRLF copy is drift.

The generator:
- Reads KINDS, EVENT_KINDS, EVENT_FIELDS, PHASE_KINDS, GATE_KINDS, VERDICTS, REASON_CLASSES, RETRO_GRADES from ledger.py
- Extracts the contract version from `contract/VERSION`
- Outputs deterministic JSON (sorted keys, consistent formatting)

**Sibling pins to update together (if ledger.py changes):**
- `contract/vocabulary.json` (generated)
- `tests/test_contract_generation.py::test_vocabulary_generated_from_ledger` (must pass)
- `tests/test_ledger.py::test_vocabulary_constants_match_spec_table` (must pass)

## Validation

To validate any record file against the contract:

```bash
python3 contract/validate.py <file>
```

**Examples:**
```bash
python3 contract/validate.py contract/golden/entries.jsonl
python3 contract/validate.py .sdlc/ledger/entries/*.jsonl
python3 contract/validate.py .sdlc/events/*.jsonl
```

The validator:
- Reads `vocabulary.json`
- Checks each record's `kind` is valid
- Checks the kind belongs to **that file's stream**, when the path names one — the two stream
  vocabularies below are disjoint, so a `merged` entry inside `events.jsonl` is refused even
  though it is a well-formed entry. The stream is taken from the path the examples above already
  pass: the parent directory (`.sdlc/ledger/entries/<actor>-<host>.<pid>.jsonl`) or the file stem
  (`golden/entries.jsonl`). A path naming neither is validated on `kind` alone, as before
- Verifies required fields are present (for entries: id, actor, ts, kind)
- Verifies no unknown fields per kind (for events)
- Exits 0 if all records valid, exits 1 with error details if any fail

## Design Decisions

### Opaque Goal and Issue References

Goal and issue fields are opaque strings (no numeric-only enforcement). This allows:
- Jira keys (PROJ-123)
- Other tracker IDs
- Future format changes without contract bumps

Validators at read time (downstream readers) own format enforcement if they need it.

### No Field-Level Type Validation

Field types (numeric, boolean, enum) are enforced by ledger.py's own validators (`append()`) and `loop.py emit`, not repeated here. The contract documents what fields exist; the core documents what values they carry.

### Managed Settings and Slice Manifests Deferred

These kinds are documented here (frozen in the contract) but not yet written by the core:

- **managed_settings.json** — Input to the core, written by S1-G5. Documented so Lanes B/C can design around it; content shape in Appendix.
- **slice_manifests.json** — Does not exist in v1.0.0. Recorded for future addition in v1.1 or later.

This is honest: the contract covers all kinds the core currently writes, plus documented placeholders for kinds coming soon.

## Related Documentation

- **ledger.py** (line 48-453) — the authoritative source of all constants
- **tests/test_contract_generation.py** — proof that vocabulary matches ledger.py
- A downstream reader may vendor a copy of this directory and pin it to this one; the copy is
  that reader's to keep in sync, not the core's.

---

**Last updated:** v1.0.0 (frozen)  
**Next review:** When core wants to ship new record kinds or breaking schema changes
