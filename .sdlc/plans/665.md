# Plan: technology decisions as ADRs, and a new-infrastructure gate (#665)

**Goal**: #665 · **Lane**: large · **Base**: `main` · one PR · code in `.sdlc/work/665` (all paths below are relative to it).
**Order**: Part 1 (AC-4, AC-6, AC-10, AC-11 of the issue) green on its own, then Part 2 (the gate).

## Design (minimum)

- `skills/sigma-loop/scripts/decisions.py` (new, stdlib, py39): the one record parser and the one default-branch reader.
  - `record(name, text)` -> `{id, status, statement, must_not, applies_to, revisit_when}`. id = file stem. Flat fields via
    `frontmatter.parse`. `status` is stripped of quotes and case-folded; only `proposed|accepted|superseded|deprecated`,
    anything else is `None` and never binds. `applies_to` is `everything`, a flat comma list, `[a, b]`, or a YAML block
    list (`applies_to:` then `- a` lines, which `frontmatter.parse` alone reads as empty, so `record` reads them itself).
  - `binding(repo_root, sdlc_dir, remote, default)` -> accepted records under `<architecture.system_root>/decisions/` at
    `refs/remotes/<remote>/<default>` (one `git ls-tree` + one `git cat-file --batch`; each blob capped at READ_CAP).
    Never reads the working tree. Any failure (no ref, git error, oversize, invalid system_root) raises `CannotTell`.
    An absent folder on a readable ref is an empty list. The git pathspec is `posixpath.normpath(Resolved.value)` +
    `/decisions/`. A URL system_root (`Resolved.form == "url"`, no local path) is an empty list with a stated note.
  - `change_refusals(changes)`: pure rule over `(path, base_bytes, head_bytes, default_bytes)`.
  - `missing_blockers(artifact_text, components, rings, records)`: the AC-1 rule.
  - CLI: `binding` (lists accepted ids + applies_to, says how the ref was read) and
    `check-design <artifact> --component <name> ...` (exit 0 / 1 / 2). No `brief` verb.
- `skills/sigma-loop/scripts/infra_scan.py` (new) + `infra-components.json` (curated data): one matcher used by the
  detector and the gate. `detect` (unified diff on stdin) prints `new-infra<TAB>{hit}` lines; `check --base <ref>
  [--head <ref>] [--body <file>]` is the documented review gesture: exit 0 clear, 1 blocking finding, 2 cannot tell (which includes an
  empty diff: nothing was judged).
- Gate seams in `work.py`: `_adr_record_refusal` in `pr()` before the push; `_new_infra_review_refusal` in
  `_write_review_result` (the one seam every PR review route passes).

**Cost**: lint is one directory listing plus one capped read per record (linear). The reader is two git processes at any record count; bytes read grow
linearly with records (10x/100x: same process count). The detector renders its diff a second time (a second linear pass).
No lock, table, background process, or new `gh issue|pr|project|label` call. **Recovery**: every verb is read-only; rerun.

## Files

| File | Change |
| --- | --- |
| `skills/sigma-loop/scripts/decisions.py` | new: parser, default-branch reader, change rule, design-blocker rule |
| `skills/sigma-loop/scripts/infra_scan.py`, `infra-components.json` | new: matcher, curated list |
| `skills/sigma-init/scripts/architecture_doc.py` | finding `adr-name`; header code list |
| `skills/sigma-init/architecture-templates/architecture.md.tmpl` | `Ring` column, `decisions/` pointer |
| `skills/sigma-loop/scripts/work.py`, `docs/enforcement.md` | two refusals, two `ENFORCEMENT_GATES` rows, regenerated table |
| `skills/sigma-loop/scripts/risk-detect.sh` | category `new-infra` |
| `skills/{sigma-goal-design,sigma-goal-review,sigma-review,sigma-plan-review,sigma-retro}/SKILL.md` | prose |
| `docs/architecture-doc.md`, `docs/configuration.md`, `skills/sigma-init/templates/config.json.tmpl`, `CHANGELOG.md` | docs |
| `tests/test_adr_lint.py`, `test_decisions.py`, `test_adr_pr_refusal.py`, `test_infra_scan.py`, `test_new_infra_gate.py` | new |

Not restructured: `work.py` and `architecture_doc.py` are extended at one seam each. Each new rule has one home (above).

## Steps

Every step: write the test, run it, see it fail for the stated reason, write the minimum code, see it pass. No commit
(`work.py commit` by the orchestrator only). No skip, xfail or quarantine. All fixtures are built in `tmp_path` (a committed
`requirements.txt` fixture would trip the new gate on this repo). Every test in a new file must be red on base: pair each
"allowed" assertion with a "refused" one in the same test.

### Part 1: records

1. **Lint names and fields (AC-6).** Tests in `tests/test_adr_lint.py` run the documented gesture
   `python3 skills/sigma-init/scripts/architecture_doc.py lint <dir>`. Every non-dot entry of `<dir>/decisions/` other than
   `README.md` must be a regular file matching `^\d{4}-\d{2}-\d{2}-[a-z0-9]+(-[a-z0-9]+)*\.md$` with a real calendar date;
   else `<path>:0: [adr-name] ...`, exit 1. A `decisions` that is not a directory, is unreadable, or is a symlink leaving
   `<dir>`, or an unreadable or oversize record: exit 2. No folder: unchanged. Runs even when `architecture.md` is missing.
   Each well-named record is parsed with `decisions.record` (written in this step, loaded by sibling path) and gets
   `<path>:1: [adr-frontmatter] ...`, exit 1, for: no frontmatter; unknown `status`; missing or empty `statement`; missing
   or empty `applies_to`; `must_not` or `revisit_when` present but empty or a block scalar (`|`, `>`). Those two are
   optional in an ADR (`must_not` is required only in a PDR, #2482). A block-list `applies_to` passes and reads as its items.
2. **Standard and scaffold (AC-4, AC-7).** Edit `docs/architecture-doc.md`: record format (MADR, name rule, `status`, and the
   four frontmatter fields `statement`, `must_not`, `applies_to`, `revisit_when`, with which are required), D-2 (service record in the service repo, cross-service centrally), only the default branch binds,
   acceptance and supersede PRs are opened by a person outside `work.py pr`, supersede = new record + old set to
   `superseded` and kept, the four rings and the optional `Ring` column, and a detectable list (new dependency, image,
   service, datastore) against an undetectable one (sync-vs-async and other pattern choices). Under `## Enforcing the rules`
   add the undetectable kind as a numbered map entry ending `Enforced by: review`. Template: `| Container | Technology |
   Ring |` and the pointer; `tests/test_architecture_scaffold.py` stays green (fresh scaffold lints clean).
   Doc assertions go in `test_adr_lint.py`.
3. **Reader (AC-10).** `tests/test_decisions.py` on a real two-repo fixture: accepted only on a goal branch is
   absent from `binding`; present once on `origin/main`; an uncommitted edit changes nothing; odd case/quotes parse;
   unknown/missing status and BOM never bind; missing ref, oversize record and git failure raise `CannotTell` (CLI exit 2,
   never "none"); a block-list `applies_to` on the default branch yields its items; a URL `system_root` yields an empty list
   and the note with no git call. The CLI takes the default branch from `work._default_branch` with `work._run`; empty answer is exit 2.
   The remote is the prefix of `--base` when it names a configured remote, else `origin`.
4. **`work.py pr` refusal (AC-11).** `tests/test_adr_pr_refusal.py`. `_adr_record_refusal(sdlc_dir, rec, run)` called in
   `pr()` before `_hs_push_stop`: a URL `system_root` -> one stderr line ("decision records live at <url>: not checked") and
   None, with no git call (tested); otherwise `<root>` is the normalised `Resolved.value` and it runs `git diff --name-status --no-renames -z <remote>/<base>...HEAD -- <root>/decisions/`;
   empty -> None with no further call. Else per path read merge-base, HEAD and default-branch bytes and apply
   `change_refusals`: (a) HEAD equals the default copy -> allowed; (b) HEAD accepted and base not -> refused; (c) base
   accepted and HEAD differs or is gone -> refused; (d) default accepted and HEAD differs or is gone -> refused.
   `proposed` drafts pass. A failed read or unreadable default branch with a touched record -> refused (cannot tell).
   Invalid `system_root` -> refused. Message starts `REFUSED:`, names the files, says a person opens that PR, and ends: "Unattended: run
   `git fetch <remote>`, then park the goal; do not retry." (asserted in the test).
   Register in `ENFORCEMENT_GATES` (condition text: covers `pr` only, a later push or hand-opened PR is not checked,
   system_root comes from local config); regenerate `docs/enforcement.md` with the command in
   `tests/test_enforcement_table.py`.

### Part 2: new-infrastructure gate

5. **Matcher and data (AC-2).** `tests/test_infra_scan.py`. `infra-components.json`: entries `{component, kind, names,
   images}` for broker, datastore, cache, queue, identity provider, observability backend (include `pika`, `aio-pika`,
   `amqplib`, `kafka-python`, `kafkajs`, `redis`, `rabbitmq`). Rules:
   - package names match only added lines of manifest basenames (`requirements*.txt`, `pyproject.toml`, `setup.py`,
     `setup.cfg`, `Pipfile`, `package.json`, `go.mod`, `Cargo.toml`, `pom.xml`, `*.gradle*`, `Gemfile`, `*.csproj`);
     lockfiles never;
   - whole-token equality, case-folded (`_`/`.` -> `-` for Python files, trailing `/vN` dropped for go.mod), comment
     lines ignored;
   - `Dockerfile*` / compose / `Chart.yaml` / `values*.yaml`: only `FROM`, `image:`, `repository:` and chart dependency
     `name:` references, tag/digest/registry stripped;
   - a name also on a removed line of the same file section is a version change, not an addition;
   - tokens: each added line is split by `[A-Za-z0-9@][A-Za-z0-9@._/+-]*`, so whitespace, quotes and `:=<>~!^[](),;{}` separate.
     Names in the data file carry each ecosystem's spelling. One fixture per spelling, each red without it:
     go.mod `require github.com/rabbitmq/amqp091-go v1.9.0` (module path); Maven `<artifactId>amqp-client</artifactId>`;
     Gradle `implementation 'com.rabbitmq:amqp-client:5.21'` (`:` splits group and artifact); csproj
     `<PackageReference Include="RabbitMQ.Client" />`; Cargo `lapin = "2"` and `[dependencies.lapin]` (for a `[...]` header
     the part after the last `.` is also a token); Gemfile `gem 'bunny'`;
   - `Chart.yaml`: only the value of an INDENTED `name:` / `- name:` line (dependency items; the column-0 chart name is
     not matched); its `repository:` URL is not matched. A maintainer's `name:` equal to a listed name is a known false hit;
   - a listed entry's `component` (e.g. `rabbitmq` for `pika`) is the name an ADR's `applies_to` must carry; an `extend`
     string is its own component;
   - hits deduplicated; output `{category, file, line, pattern_id}`, `pattern_id` = component (never line text);
   - `.sdlc/config.json` `architecture.new_infra: {"extend": [...], "exclude": [names or components]}`, read from the
     owning checkout (`--sdlc`, else git common dir), not the worktree. A malformed value is named on stderr and ignored
     (the built-in list still applies, no exclusion applies); an unreadable data file exits 2.
6. **Detector (AC-2).** `risk-detect.sh` pipes a second `emit_combined_diff` into `infra_scan.py detect` and feeds
   `add_cat new-infra`/`HITS`. No python3, a non-zero helper, or a missing end marker: one stderr line saying new-infra was
   not scanned (JSON and exit 0 unchanged). Update the header's category list. `tests/test_risk_detect.py` stays green.
7. **Review gesture and gate (AC-3, AC-5).** `tests/test_new_infra_gate.py`.
   - `infra_scan.py check`: diff is `git diff -U0 <base>...<head>` (without `--head`, also staged, unstaged, untracked).
     Unresolved base, git failure, or an empty diff -> exit 2. No hit -> 0. URL `system_root` with hits -> prints them and
     "new-infra NOT JUDGED: records live at <url>", exit 0 (skip, tested; nothing local could ever satisfy it). Otherwise
     every hit component needs an accepted id (from `binding`) that is in `--body` (boundary match
     `(?<![\w-])id(?![\w-])`) AND whose `applies_to` lists that component (case-folded equality; `everything` does not
     name it) -> 0. Else print each uncovered hit `file:line component` with either "covered by <id>, not named in the
     body" or "no accepted ADR applies_to it", and exit 1.
   - AC-5 control: fixture with an `adopt` Kafka row, `pika` added to `requirements.txt`, a local bare `origin` and a `gh`
     stub on PATH that only answers the default-branch read (no GitHub). The documented command must exit exactly 1;
     exit 2 is a test failure.
   - `_new_infra_review_refusal(sdlc_dir, manifest)` in `_write_review_result` for `approve`/`unblock`: None when
     `manifest.get("pr")` is None, or there is no work record or `worktree`; None with a stderr note for a URL
     `system_root`. Scan `manifest["base_ref"]...manifest["head_sha"]` (`<remote>/<base>`, never the record's bare `base`);
     either missing with a PR set -> cannot judge. No hit -> None with no `gh` call. Else take the slug from
     `_pr_repo(config, rec, run)` (config read from `sdlc_dir`) and read `gh api repos/<slug>/pulls/<n> --jq .body` with
     that explicit slug, plus the binding records; apply the same coverage rule as `check` (one shared function). Any
     failure, including a `_pr_repo` refusal -> "could not judge new-infra". The verdict is written as `block` through the
     existing path. The message names the components, says to get an ADR whose `applies_to` names each accepted and add its
     id to the PR description (an existing PR body is not rebuilt from later commits), and ends: "Unattended: run
     `git fetch <remote>`, then park the goal; do not retry." Register in `ENFORCEMENT_GATES`, regenerate the table.
   - Wrong-ref fixtures, each seen red with the scan changed to the record's bare `base`: (a) local `main` behind
     `origin/main`, where upstream added `pika` and the goal branch adds nothing listed -> `approve` stays (wrong ref
     blocks); (b) no local `main` at all, clean branch -> `approve` stays (wrong ref cannot resolve and blocks). In each,
     a second goal commit adding `kafkajs` becomes `block`, so the test is red on base.
     The same file asserts a manifest with no `pr` keeps `approve` with no `gh` call, and a URL `system_root` keeps
     `approve` with the note, each beside a case that blocks.
8. **Design blocker (AC-1).** Tests in `test_decisions.py`. `check-design` reports each `--component` that is not ring
   `adopt` (inventory row matched on Container or Technology cell, via `architecture_doc` helpers; no row, no Ring column
   or blank = not adopt), has no accepted record with it in `applies_to`, and is not named in the artifact's `## Blockers`.
   A record that only mentions it in prose does not count. Unreadable inventory/records/artifact -> exit 2.
   Prose: `sigma-goal-design` section 3 lists new components, adds the Blocker and runs the verb; `sigma-goal-review`
   section 1 runs the same command and REJECTs on exit 1 or 2.
9. **Prose (AC-3, AC-5, AC-8, AC-9).**
   - `sigma-review` risk surfaces: for `new-infra`, run from the goal worktree (the root checkout on the base diffs
     nothing), with `remote`, `base`, `worktree` and `pr` from the owning checkout's work record. The clause and commands:

     ```
     cd <worktree>
     git log --reverse <remote>/<base>..HEAD --format='%s%n%n%b' > <body-file>   # no PR yet
     gh api repos/<owner>/<repo>/pulls/<pr> --jq .body > <body-file>             # PR open; owner/repo from `git remote get-url <remote>`
     python3 "${CLAUDE_SKILL_DIR}/../sigma-loop/scripts/infra_scan.py" check --base <remote>/<base> --body <body-file>
     ```

     `<body-file>` is in the reviewer's scratch directory. Exit 1 or 2 is a blocking **Bug**. Before a PR the body is the
     commit messages, which is what `_pr_body` builds the PR body from. The pre-PR review normally precedes the goal's
     commit, so the file is then empty and any hit exits 1; the fix is `work.py commit --message` naming the covering ADR
     id (or getting one accepted), then re-review. Post-PR the reviewer fetches the body itself with the second command; a
     failed fetch leaves it empty, so hits still exit 1.
   - Tests copy the three commands out of the skill and substitute only the placeholders. Pre-PR: `pika` uncommitted, no
     commit -> exit 1; committed with a message naming the accepted `rabbitmq` ADR -> exit 0; naming an accepted ADR for
     another component -> exit 1; the same `check` run from the root checkout on the base -> exit 2. Post-PR: the `gh` line
     against a stub writes the body file and `check` reads it.
   - `sigma-plan-review` section 3: a plan making an architecturally significant choice no accepted ADR
     (`decisions.py binding`) records gets a FIX-FIRST finding naming the choice and requiring a `proposed` ADR draft
     before implement starts.
   - `sigma-retro` section 1 and Autonomous mode: list such decisions made during implementation and draft each as a
     `proposed` ADR in the goal worktree (never the root checkout) for human approval; run `work.py commit`, then
     `loop.py verify`, `work.py pr`, a fresh post-PR review and `work.py merge`, in that order (a commit after a green
     verify invalidates it); if the PR already merged, file a follow-up. Autonomous mode may write only `proposed`.
   - No ceiling is raised. The binding limit is `est_tokens` (chars/4), measured spare: plan-review 0, review-post-pr 1,
     review-pre-pr 12, retro 15 (words are looser). So each of `sigma-plan-review`, `sigma-review` and `sigma-retro`
     `SKILL.md` must not grow in characters: every added line is paid for by trimming explanation in the same file,
     including the command block above. Check each edit with `python3 evals/phase_context_budget.py` and
     `python3 evals/skill_structure.py`. Prose assertions in `test_new_infra_gate.py` pin the clauses;
     `tests/test_no_direct_gh_prose.py` stays green (`gh api` only).
10. **Docs and close-out.** Config key in `docs/configuration.md` and the template's `_architecture` comment (say a URL
    `system_root` skips the `pr` refusal and the new-infra gate, and that the
    exclusion file is local and agent-editable, so the gate is as strong as that); list limits in
    `docs/architecture-doc.md` (unlisted clients, lockfiles, `docs/**` not scanned, moved dependency between files is
    reported); `CHANGELOG.md` Unreleased; regenerate `docs/enforcement.md`.

## Break-and-see-red (one break at a time, each through the test named; restore after)

| Guard | Breaks (each alone) | Goes red in |
| --- | --- | --- |
| lint | name regex; date validity; slug case; non-regular entry; not-a-directory; symlink escape; each frontmatter clause (status, statement, applies_to, must_not, revisit_when); call site in `_lint` | `test_adr_lint.py` |
| parser/reader | status allow-list; quote/case fold; block-list `applies_to` reading; URL skip; default ref swapped for working tree or HEAD; `CannotTell` turned into `[]`; size cap | `test_decisions.py` |
| pr refusal | each of clauses (a)-(d); cannot-tell -> None; invalid root; URL skip; the unattended sentence; the call in `pr()`; order (moved after the push) | `test_adr_pr_refusal.py` |
| matcher | manifest-name filter; token equality -> substring; comment skip; image-line-only rule; removed-line netting; token split characters; each ecosystem spelling; Chart.yaml indented-name rule; exclude; extend; config from owning checkout; malformed exclude | `test_infra_scan.py` |
| detector | `add_cat new-infra`; incomplete-scan stderr line | `test_infra_scan.py` |
| check / gate | exit-2 -> 0; accepted-only id (let proposed count); any accepted id satisfies it (drop the `applies_to` match); id boundary match; empty diff -> 0; `base_ref` -> the record's `base`; `pr` is None skip; URL skip; explicit slug -> `{owner}/{repo}` (stub asserts the path); `approve` and `unblock` each; PR body read failure -> None; head_sha -> HEAD; call site | `test_new_infra_gate.py` |
| check-design | adopt exemption; `applies_to` -> any text mention; Blockers section scope (whole file); exit 2 -> 0 | `test_decisions.py` |

Record each observed red for the PR body. The AC-5 control is the documented gesture itself seen to exit exactly 1 on the fixture.

## Definition of done

- `python3 -m pytest tests/test_adr_lint.py tests/test_decisions.py tests/test_adr_pr_refusal.py tests/test_infra_scan.py tests/test_new_infra_gate.py` passes.
- `python3 -m pytest tests/test_risk_detect.py tests/test_architecture_doc.py tests/test_architecture_scaffold.py tests/test_work.py tests/test_enforcement_table.py tests/test_no_direct_gh.py tests/test_no_direct_gh_prose.py` passes.
- Both eval scripts print clean; the full `verify.command` passes.
- Review runs `/sigma-contract-check` (new verbs, new category, new config keys).
- The PR says that model behaviour for the prose-only clauses (component identification, AC-8, AC-9) is UNMEASURED, and
  that Cursor/Codex and a URL `system_root` are unverified. No paid model run.

## Tests

- `tests/test_adr_lint.py`
- `tests/test_decisions.py`
- `tests/test_adr_pr_refusal.py`
- `tests/test_infra_scan.py`
- `tests/test_new_infra_gate.py`

## Test map

The acceptance record's auto-ids repeat (AC-1 and AC-3 each name two statements), so those bullets cover both.
AC-1 = issue AC-4 + AC-7 and issue AC-1. AC-3 = issue AC-10 + AC-11 and issue AC-3. AC-5 = issue AC-2 + AC-5.
AC-7 = issue AC-8 + AC-9.

- AC-1: `tests/test_adr_lint.py`, `tests/test_decisions.py`
- AC-6: `tests/test_adr_lint.py`
- AC-3: `tests/test_decisions.py`, `tests/test_adr_pr_refusal.py`, `tests/test_new_infra_gate.py`
- AC-5: `tests/test_infra_scan.py`, `tests/test_new_infra_gate.py`
- AC-7: `tests/test_new_infra_gate.py`

## Reuse

- RU-1: extend `architecture_doc.py` lint and `resolve_system_root` (steps 1, 3, 4); `_first_table`/`_cell_name` for rings (step 8).
- RU-2: `frontmatter.parse` in `decisions.record` (step 1).
- RU-3: `work._default_branch` (steps 3, 4, 7).
- RU-4: the `_write_review_result` downgrade chain (step 7).
- RU-5: `risk-detect.sh` `emit_combined_diff` and `add_cat` (step 6).
- RU-6: new, `decisions.py` and `infra_scan.py`.

## Decisions

Design recommendations and defaults used (quote in the PR):

1. Ship only the record parser and a default-branch reader of accepted records; `decisions.py brief` is #2482.
2. PR targets `main` (the issue's `feature/architecture-aware-design` is not on origin).
3. Design "`applies_to`": an accepted ADR names a component only through that structured field (AC-1).
4. Every `new-infra` match needs an accepted ADR id in the PR body, even for an `adopt` component (AC-3), and that ADR's
   `applies_to` must name the hit component. This is STRICTER than AC-3's literal text ("names no accepted ADR", which any
   accepted id would satisfy); adopted from AC-1 and the issue's "names it", so an unrelated id cannot clear the gate.
5. Design format: MADR, `YYYY-MM-DD-<slug>.md`, status `proposed|accepted|superseded|deprecated`; `README.md` and dot
   files in `decisions/` are not records.
6. Design mechanisms 1 and 2: only the remote default branch's copy binds; `work.py pr` refuses accept/change (including
   supersede, deprecate, delete, rename, and a new file already `accepted`).
7. Design mechanism 3 (merge step refuses accepted-record changes) is **not** included: it is not an AC, and `merge()`
   would have to read a vetted head that may not exist locally, in a long path with its own park semantics. Follow-up.
8. Ring column optional for lint; a missing ring or row counts as not `adopt`.
9. The binding ref is as fresh as the last fetch (no fetch is added); `binding` says so.
10. A URL `architecture.system_root` has no local records: the `pr` refusal and the new-infra gate skip and say so.
    Blocking would be unclearable. `check-design` still asks for a Blocker (naming the component satisfies it).

## Follow-ups and risks

- Risk: a goal that adds listed infrastructure and is reviewed before its first commit takes one extra review cycle
  (step 9); it counts toward `work.max_review_cycles` only if posted as a PR block.
- Follow-ups: merge-step refusal (decision 7); acceptance auto-id collision (TD-1); `risk_new_infra` commit gate row (TD-4,
  unmapped category is dropped today).
- Risk: existing review-record tests whose worktree is a real directory but not a git repo would now turn `approve` into
  `block`. Run `tests/test_work.py`, `test_reviewer_failure_parks.py`, `test_review_context.py`, `test_b6_459.py`,
  `test_provable_route.py`, `test_test_review.py`, `test_land_no_tests_2116.py` in step 7; fix the gate's skip condition
  or the fixture's realism, never by weakening an assertion or skipping.
