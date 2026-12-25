# The architecture document standard

One architecture document per system, with a fixed skeleton, two required diagrams and a
technology inventory, checked by a dependency-free linter. This page is the standard for a
repository that adopts Sigma. It is not Sigma's own architecture; that is
[architecture.md](architecture.md).

## What this is

The document answers "what is this system made of, and why" in one place a reader and an agent
can both find. It is arc42-lite: eleven sections, a system-context diagram and a container diagram
drawn as Mermaid `flowchart` blocks with C4 naming, and a table naming the technology of every
container. `architecture_doc.py lint` checks the structure; it does not judge the content.

## The skeleton

Eleven level-2 headings, each present exactly once:

1. **Context and scope**: who uses the system and which external systems it talks to; holds the
   system-context diagram.
2. **Constraints**: what the design may not change (platforms, regulation, deadlines).
3. **Solution strategy**: the few decisions that shape everything else.
4. **Building blocks**: the containers; holds the container diagram.
5. **Runtime view**: how the important requests flow.
6. **Deployment**: where each container runs.
7. **Cross-cutting concepts**: logging, configuration, security and the like.
8. **Decisions**: links to the [decision records](#decision-records).
9. **Quality requirements**: the measurable qualities the system must keep.
10. **Risks and technical debt**: what is known to be fragile.
11. **Technology inventory**: one row per container, naming its technology.

Matching is case-insensitive, on level-2 (`##`) headings outside code fences, with an optional
leading number (`## 4. Building blocks` counts). Order is not enforced. A heading that appears
twice is a finding.

## Required diagrams

Two diagrams are required: a Mermaid `flowchart` under **Context and scope** (the system-context
diagram) and one under **Building blocks** (the container diagram). Requiring both goes slightly
beyond "every heading is present", because a missing diagram is otherwise invisible.

Draw C4 as a flowchart and name each node `id["Name [Technology]"]`:

```mermaid
flowchart TB
    user["Customer [Person]"]
    ext["Payments [External system]"]
    web["Web UI [TypeScript]"] --> api["Billing API [Python]"]
    user --> web
    api --> ext
```

- The technology is the text inside the **last** `[...]` of the label, so
  `cache["Cache [v2] layer [Redis]"]` is the container `Cache [v2] layer` written in Redis. Put
  the technology last: `web["Web UI [TypeScript] serves [beta] pages"]` reads as the container
  `Web UI [TypeScript] serves` written in `beta`.
- A line break in a label (`<br>`, `<br/>`, `<br />`) counts as a space, so
  `web["Web UI<br/>[TypeScript]"]` is the container `Web UI`.
- A node whose technology is `Person` or `External system` is not a container and needs no row.
- A node with no `[Technology]` at all is a finding.
- The label forms read are `id["..."]`, `id("...")`, `id{{"..."}}`, `id[...]` and the shaped forms
  `id[("...")]`, `id(["..."])`, `id[["..."]]`, `id(("..."))`, `id[/"..."/]`, `id[\"..."\]`,
  `id[/"..."\]` and `id[\"..."/]`; the shape punctuation is not part of the name. A node defined on an edge line (`web["..."] --> api["..."]`) is read too. An id is
  letters, digits and `_` (any script, so `café[...]` counts) joined by single hyphens. A
  `subgraph` title is not a container, nor is anything on a `%%` comment line, in edge text
  `-->|...|`, or on a `click`, `style`, `classDef`, `class`, `linkStyle` or `direction` line. When
  an id is defined twice, the first definition is the one read.
- Mermaid's own C4 keywords (`C4Context`, `C4Container`, `C4Component`, `C4Dynamic`,
  `C4Deployment`) are reported as unsupported: that syntax is experimental and not rendered by
  every host, while `flowchart` is.
- Every flowchart under Building blocks is read as a container diagram, not only the first: each
  of its nodes needs a Technology inventory row unless its technology is Person or External
  system. An extra flowchart there (a deployment sketch, a sub-flow) will produce findings; put it
  under another heading.

Under **Technology inventory**, the first table lists each container by the exact name used in
its label (trimmed and case-folded; no partial match, so a row `Billing API Gateway` does not
cover `Billing API`). Only the first table counts, its header row is not a container, and a cell
written bold (`**Web UI**`), as a link (`[Web UI](architecture.md)`) or as code
(`` `Web UI` ``) is read without that wrapper:

```markdown
| Container | Technology |
| --- | --- |
| Web UI | TypeScript |
| Billing API | Python |
```

Other diagrams (sequence, state, entity-relationship, class) are welcome in the other sections;
every ```` ```mermaid ```` block must open with a supported keyword: `flowchart`, `graph`,
`sequenceDiagram`, `stateDiagram-v2`, `erDiagram` or `classDiagram`. A leading `%%` comment and
a leading `---` front-matter block are skipped.

Bracket and quote balance is checked per line: on each line the counts of `[` and `]`, `(` and
`)`, and `{` and `}` must match and the number of `"` must be even, counted over the whole line,
quoted label text included. So a label cannot hold a lone bracket; write `&#91;` for a literal
`[`. Braces are not counted in `erDiagram`, `classDiagram` and `stateDiagram-v2` blocks, where
they open multi-line bodies. `subgraph` and `end` must pair in a flowchart (only there: a
sequence diagram closes `loop` and `alt` with `end` too). A code fence (of any kind) left open at
the end of the file is a finding, `unclosed-fence`, because everything after it reads as code.

An optional third column, `Ring`, says how settled each technology is, with the four rings of a
technology radar: `adopt`, `trial`, `assess` and `hold`. The linter does not require it or check its
values; a container with no row or no ring is not `adopt`.

## Decision records

A technology decision is one Markdown file in the MADR shape (context, options considered, outcome,
consequences) under `decisions/` beside the architecture document, that is
`<architecture.system_root>/decisions/`. It is named `YYYY-MM-DD-<slug>.md`: a real calendar date and a
lowercase slug of letters and digits joined by single hyphens. The file name without `.md` is the
record's id. `README.md` and dot files in that folder are not records; every other entry is.

Each record opens with flat frontmatter:

```markdown
---
status: proposed
statement: Asynchronous work goes through Kafka.
must_not: Do not add a second broker.
applies_to: kafka
revisit_when: One partition can no longer hold the order stream.
---
```

| Field | Required | Meaning |
| --- | --- | --- |
| `status` | yes | `proposed`, `accepted`, `superseded` or `deprecated`. Quotes and letter case are ignored; any other value never binds. |
| `statement` | yes | The decision, on one line. |
| `applies_to` | yes | Where the record applies (below): one item, a comma list, `[a, b]`, or a block list of `- a` lines. |
| `must_not` | ADR no, PDR yes | What the decision rules out, on one line. |
| `revisit_when` | no | What would reopen the decision, on one line. |
| `supersedes` | no | The record id or ids (file name without `.md`) this one replaces, of the same kind: one item, a comma list, `[a, b]` or a block list. |

A field that is present may not be empty or a block scalar (`|`, `>`).

**Product decision records (PDRs).** The same file name, frontmatter and statuses, with `must_not`
required, under `product.decisions_dir` (default `docs/product/decisions/`; it may not be the ADR
folder). A PDR says how the product must behave and what a part must never be used for. An accepted
PDR without `must_not` still binds, and `decisions.py lint` reports it:

```sh
python3 skills/sigma-loop/scripts/decisions.py lint
```

One file name may not be an accepted record in both folders.

**`applies_to` items.** `everything`; `feature:<name>` (the goal's declared unit, or a local goal
file's `Feature:` line); `path:<glob>` (a file named in the dossier or plan, or changed in the diff at
`work.py pr`, a rename counting at both its old and new path; `*` also crosses `/`; a `**/` segment
may also match no directory, so `**/*.sql` covers `schema.sql`; a leading `./` or `/` is ignored; a
directory, with or without a trailing `/`, covers everything under it); `contract:<name>` (braces are
literal: `contract:/users/{id}`) and a bare component name (a whole word in the goal, dossier or
plan). A trailing ` # comment` on an item, on `applies_to` or on `status` is ignored. An empty or
unreadable list, an unknown prefix or an item that can never match (a bare name with a glob character,
a `contract:` with `*` or a backslash, a `path:` with braces, a backslash or a `..` segment, a `path:`
or `contract:` with a stray quote, a `feature:` that is not a unit name) applies everywhere, as does
anything that cannot be read (the goal text, or its feature). Both lints report an item that can never
match.

**The brief and the answers.** `decisions.py brief <goal>` prints the records that apply in full, one
title line for every other accepted record, and the answer format. It is printed by
`phase_report.py start` for research, plan, plan-review and review, and carried by the reviewer briefs,
only when a record applies. The dossier, the plan and the reviewer each answer under a
`## Governing decisions` heading, one bullet per id:

```markdown
## Governing decisions
- 2026-01-03-templates-in-studio: complies -- this goal only sends templates
- 2026-01-02-use-kafka: not relevant -- no message is published
- 2026-01-04-no-per-customer: conflicts -- "Do not create an authoring environment per customer." the goal asks for one
```

Code checks that every applicable id is answered, the verdict is one of the three, the reason is not
empty and a conflict quotes a sentence that is in the record; a model judges whether the answer is true.

| Point | What refuses |
| --- | --- |
| `phase_report.py end research` | a missing or wrong answer; a `conflicts` answer also parks the goal for its owner |
| `phase_report.py start plan` / `start implement` | a missing answer or a `conflicts` answer |
| `work.py record-plan-review` (approving) | the plan or the reviewer omits an id (`--review-output <file>` on subagent and inline routes), any conflict, unreadable records |
| `work.py pr` (links) | a record the branch adds or changes fails `graph.py check`; a supersession fault the merge base does not have; a branch touching a record folder that cannot be judged; the same for tracked goal decisions |
| `work.py pr` | an applicable id, diff paths included, answered in neither dossier nor plan; any conflict; with `gates.plan_review`, an id the recorded review did not answer; an unfetchable default branch |

`reuse.py check-plan` names the plan's missing ids earlier. `decisions.py check <goal> [--stage
research|plan]` judges the answers by hand: exit `0` clean, `1` findings, `2` cannot tell. A record
accepted after a plan was reviewed may be answered in the dossier; a fresh review of the unchanged plan
then covers it. A repository with no records passes and says `no decision records exist`; records that
cannot be read say `could not read decisions` and refuse. There is no off switch.

**Limits.** The local copy of the default branch is as fresh as the last fetch outside `work.py pr`.
With no remote nothing can bind. A default branch that is not fetched, with no record on any fetched
ref, passes with a note until `pr` fetches it; with no `gh` answer `pr` fetches nothing. `system_root`
and `decisions_dir` come from local, agent-editable config. On subagent and inline routes the maker
writes the `--review-output` file. A record that applies only through a diff path never needs a
reviewer answer. Merge and later pushes are not re-checked.

**Goal decisions.** The choices a person or an agent took about a goal (not ADR or PDR files) are
compared by the [goal check](parallelism.md#goal-check): undoing a person's one parks the goal, undoing
an agent's one is allowed with a reason that plan review judges.

**Only the default branch binds.** A record counts only as the copy on the remote default branch with
status `accepted`, as of the last fetch. A goal branch, a feature branch and an uncommitted edit change
nothing. To list what binds, run it from the root of the repository:

```sh
python3 skills/sigma-loop/scripts/decisions.py binding
```

It exits `2`, and says it cannot tell, when the default branch cannot be read.

**Which config is read.** Without `--sdlc`, `decisions.py` and `infra_scan.py` start at the current directory (or
`--repo-root`). In an ordinary checkout they read the nearest `.sdlc/config.json` from there up to the top level. In a
linked worktree they look in turn at: the same subdirectory of the main checkout; a folder above the worktree that
holds a config and shares its git common dir; the main checkout if it holds a config; the worktree's own nearest
config; the main checkout's `.sdlc` (the defaults). The main checkout is only known when the common dir is named
`.git`. If none of these names an owner (for example a worktree outside a `--separate-git-dir` project),
`decisions.py` and `infra_scan.py check` exit `2` and ask for `--sdlc <project>/.sdlc`; `risk-detect.sh` says so on
stderr and uses the built-in list.

**A config only in a nested project.** When a read would find no record, there is no `config.json` at the owning
`.sdlc` or at the top level, and a subdirectory holds `.sdlc/config.json` (tracked, or untracked and not ignored;
`.sdlc/` and `worktrees/` folders are skipped), it exits `2` and names that directory.

**A project below the repository top level.** Record folders (`architecture.system_root`, `product.decisions_dir`) are
relative to the repository top level. If `<project>/<folder>` holds a record, the read refuses and asks for the
top-level path, for example `proj/docs/architecture`. Two limits remain:

- A **git-ignored** nested config (for example `.sdlc/` in `.gitignore`) stays undetected: run from the repository
  top level (or from outside `proj/` in a worktree), the read takes the defaults and can still report no records.
  Run from inside `proj/`, or pass `--sdlc proj/.sdlc`.
- Only the record reads above check this. A diff with no built-in hit still reports `new-infra: none` from the top
  level, because the nested `new_infra` override is not read.
- `architecture_doc.py lint` run for the project reads `system_root` relative to the project, so it disagrees with a
  top-level value such as `proj/docs/architecture`. No one value satisfies both today.

**Who accepts.** This holds for both kinds. A goal may draft a `proposed` record. Accepting one, and superseding, deprecating,
editing, renaming or deleting an accepted one, is a pull request a person opens outside `work.py pr` and merges
themselves: `work.py pr` and `work.py merge` both refuse such a branch. To supersede, add the new record with
`supersedes: <old id>`, set the old one's status to `superseded` and keep the old file.

`merge` checks the head it would merge, whatever `auto_merge` says. It fetches the PR base first (and the default
branch when a record is touched), retries a failed fetch once after a second, and refuses when it cannot tell. So it
parks a goal when the fetch fails, even in a repository with no records. Fix the cause, then `/sigma-unpark` the goal
or re-run `work.py merge` by hand. `pr` judges the refs as of the last fetch.

Not checked:

- An auto-merge already armed (`--auto` or the cloud route) stays armed through a later push, and that head is not
  checked again. A record park does not disarm it. What GitHub does here is unmeasured. Only branch protection or CI
  stops it.
- `feature/<unit>` landing (feature landing, `/sigma-rebase`, Slack `--unsafe-merge`) and any merge by a person or
  the host.
- `merge_design` accepts only the goal's two design files, but a record renamed onto one of them would pass.
- A PR retargeted on GitHub is judged against the base on the goal's work record. A base or default branch that moves
  between the fetch and GitHub's merge is not seen.
- A repository-URL `system_root` skips ADRs (PDRs are still checked).
- A fetch that asks for credentials has no timeout.
- A shallow clone with no merge base refuses. A stale tracking ref that blocks the fetch is cleared by
  `git remote prune <remote>`.

**Links.** `graph.py check` ([clauses](knowledge-graph.md#decision-records-in-the-graph)) says which records point
at nothing. Renaming a governed file makes a `path:` item dead: `work.py pr` warns and pushes, and a person updates
the record. A record the branch adds or changes must pass the check.

The same holds for the [goal decisions](knowledge-graph.md#goal-decisions-in-the-graph) in the tracked store
(`.sdlc/<store_dir>/`): one the branch adds or changes with a fault refuses the PR. A fault in a changed
`archive-<year>.json` refuses only if the merge base does not already have it, since archiving moves old records. To
repair one, correct the field the message names (usually `issue`). The git-ignored local log never blocks a PR.

**Where a record lives.** A decision about one service is recorded in that service repository. A
decision that crosses services is recorded centrally, in the system repository.

**Which choices can be detected.** A new dependency, image, service or datastore shows up in a manifest,
Dockerfile, Compose file or Helm chart or values file, so a check can see a listed one there (Kubernetes
manifests are not read). A pattern choice, such as synchronous or asynchronous
calls between two services, leaves no such trace: record it, and rely on review.

## New infrastructure

A change that adds a broker, datastore, cache, queue, identity provider or observability backend needs an
accepted decision record. The list is `skills/sigma-loop/scripts/infra-components.json`. It applies even to a
component the inventory already rings `adopt`.

- **Design.** `decisions.py check-design <artifact> --component <name>` (repeat `--component`) exits `1` for each
  component that is not `adopt`, is in no accepted record's `applies_to` and is not named under the artifact's
  `## Blockers`; `2` when it cannot tell.
- **Review.** `risk-detect.sh` reports the category `new-infra` with file and line. `infra_scan.py check --base
  <remote>/<base> --body <file>` exits `0` when every hit is covered, `1` when one is not, and `2` when it cannot
  tell (an empty diff and a malformed `new_infra` override included). Covered means one accepted record that lists the component in `applies_to`
  (`everything` does not name it) and whose id is in the body, the PR description. Without GitHub's default branch
  `check` reads `refs/remotes/<remote>/HEAD`; `binding` and `check-design` do not.
- **Gate.** A PR review recorded as `approve` or `unblock` is written as `block` while a hit is uncovered, or
  when anything needed to judge it cannot be read. It is on by default. `.sdlc/config.json`
  `architecture.new_infra: {"extend": [...], "exclude": [...]}` adjusts the list; that file is local and
  agent-editable, so the gate is as strong as it.

Limits:

- Only listed names are seen. An unlisted client or image, or a service created by a script, passes.
- Only these files are read. Manifests: `*requirements*.txt`, `*requirements*.in`, any `.txt` or `.in` directly in a
  `requirements/` folder, `constraints*.txt`, `constraints*.in`, `pyproject.toml`, `setup.py`, `setup.cfg`, `Pipfile`,
  `package.json`, `go.mod`, `Cargo.toml`, `pom.xml`, `*.gradle*`, `*.versions.toml`, `Gemfile`, `*.csproj`,
  `Directory.Packages.props`. Image files: `Dockerfile*`, `*.Dockerfile`, `*.dockerfile`, `Containerfile*`,
  `*.Containerfile`, `*.containerfile`, `docker-compose*.yml`/`.yaml`, `compose*.yml`/`.yaml`, Helm `Chart.yaml` and
  `values*.yaml`/`.yml`. UTF-16 files and a byte-order mark are read. Lockfiles, `docs/**` and `.sdlc/**` are not
  scanned.
- A version alias in a versions TOML, such as `redis = "5"`, is a hit.
- Kubernetes manifests and Helm `templates/` are not read, nor are other deployment files such as Terraform: an
  image or service added only there passes.
- A name removed and added in the same file is a version change. A dependency moved to another file is reported.
- Matching is line by line: a commented-out block in XML, or a listed word in a manifest's free text, can hit, and
  a maintainer in `Chart.yaml` whose name is a listed one is a false hit. A compose value behind a variable is not seen.
- A repository-URL `architecture.system_root` has no local records: the gate says so and does not judge.
- Picking the components in a design, and drafting records at plan review and retro, are the model's judgment,
  and unmeasured.

## Where the document lives

The system document lives at `architecture.system_root` (default
docs/architecture/architecture.md). In a monorepo that is one folder; in a multi-repo system it
is the system repository, and each service keeps its own document in `docs/architecture/` in its
own repository (or `services/<name>/docs/` in a monorepo).

This standard describes service documents but scaffolds and lints only the system document: there
is no second skeleton per service. `lint <dir>` accepts any directory that holds an
`architecture.md`, so a service document can be linted the same way.

`architecture.system_root` is one key in `.sdlc/config.json` (see the
[configuration reference](configuration.md)). It is either a repository-relative folder (no
absolute path, no `..` segment, and its real location must stay inside the repository) or a
repository URL starting `https://`, `ssh://` or `git@`. A folder may not hold a control character
(a newline, say). A URL is shape-checked only (at most 2,048 characters, no whitespace or control
character, a host of letters, digits, `.` and `-` with an optional `:port`, and a repository path
after it): the linter prints `existence not checked (no network)` and never reads the network.

## Rules live in the north-star

The numbered architecture rules belong to the product north-star, not to this document. Rules
live in the north-star: keep the numbered architecture rules in the north-star, link this document
in one line, copy neither; nothing can detect copying, so this is a convention.

## The scaffold gesture

```sh
python3 skills/sigma-init/scripts/sdlc_init.py . --architecture-doc
```

Opt-in, run by the operator (`/sigma-vision` and `/sigma-init --architecture-doc` run the same
scaffold); the loop never runs it. It writes the skeleton above, the system document only (no
second skeleton per service), to `<architecture.system_root>/architecture.md` with the repository
name as the title. The outcomes:

- **Created**: it prints `+ <path>`, and two commands for you to run, not Sigma:
  `git add <path>`, then commit it through your normal goal or branch flow (never commit directly
  on a feature branch), and `rm <path>` to undo. An untracked file can make `git pull` or
  `git checkout` refuse when the same path arrives from upstream or from the branch you switch to;
  adding it or removing it clears that.
- **Kept**: a file, a symlink (even a dangling one) or a directory already at the path is never
  overwritten; it prints `= <path> (exists, kept)`. The create is exclusive, so a file that appears
  between the check and the write is kept too.
- **Refused**, exit `2`, nothing written (not even a folder): a repository URL, any value holding
  `://`, `..`, an absolute path, a backslash, `.` (the repository root), or a folder inside `.git`
  or `.sdlc`, including through a symlink. A path component that is a file is refused the same way.
- A failed write removes the one file it created, so no partial file is left; an empty new folder
  may remain. Rerun to recover.

Fill the placeholders, then run the lint gesture below: a clean lint on the untouched skeleton
means the structure is right, not that the content is true. Not measured on Windows.

## The lint gesture

```sh
python3 skills/sigma-init/scripts/architecture_doc.py lint <dir>
```

It reads `<dir>/architecture.md` and exits `0` when clean, `1` with one finding per line, or `2`
for a usage error or a file it will not read (unreadable, larger than 1 MiB, not a regular file,
or a symlink that leaves the directory). A finding reads `<file>:<line>: [<code>] <message>`; line
`0` means the whole file. Pass the folder, not the file: `lint path/to/architecture.md` is a
`missing-file` finding that says the target is not a directory. The codes are `missing-file`, `missing-heading`, `duplicate-heading`,
`missing-diagram`, `unsupported-keyword`, `no-keyword`, `unbalanced-bracket`,
`unbalanced-subgraph`, `node-no-technology`, `container-no-inventory`, `line-too-long`,
`unclosed-fence`, `system-root`, `adr-name` and `adr-frontmatter`.

It also checks every [decision record](#decision-records) under `<dir>/decisions/`, even when
`architecture.md` is missing: a wrong name or a non-regular entry is `adr-name`, bad frontmatter is
`adr-frontmatter`. A `decisions` entry that is not a directory, cannot be listed or leaves `<dir>`,
or an unreadable or oversize record, is exit `2`.

Without `<dir>` it lints the folder `architecture.system_root` resolves to; when that value is a
repository URL there is no local folder to read, so `lint` with no `<dir>` exits `2` and asks you
to run it inside that repository or pass a directory. Two more verbs:
`resolve` prints the resolved root and its form, `folder`, `url` or `invalid` (exit `0`, or `1`
for `invalid`, with the error on the next line; a value holding a control character, or one that
is not a string, is printed as JSON), and `headings` prints the eleven headings. The optional flags are `--repo-root` (default: the current directory) and
`--sdlc` (default: `<repo-root>/.sdlc`). The config flag is spelled `--sdlc`, as in
`preflight.py`; do not lengthen it, because the longer spelling is a retired placeholder that the
private-name guard rejects.

## Honest limits

- This is a structural check, not a Mermaid renderer. A diagram that lints clean can still fail
  to render in some host.
- A repository URL in `architecture.system_root`: existence not checked (no network).
- Windows paths are not supported: a drive-letter (`C:`) or UNC (`\\host\share`) value is refused
  with the absolute-path message, and the linter is not measured on Windows.
- An unreadable or missing `.sdlc/config.json` falls back to the default `docs/architecture` and
  says so in one stderr line; with an explicit `<dir>` that line ends
  `architecture.system_root not checked`, so a clean exit is never read as a clean bill for the key.
  The line appears every time you lint from a directory without a Sigma config.
- Folder existence is checked only for a value you set explicitly. A value equal to the default
  `docs/architecture` counts as unset, so a repository that has not created the document yet does
  not fail `lint <dir>` on the key, while `lint` with no directory still exits 1 naming the missing
  docs/architecture/architecture.md.
- The label reader is line-oriented: a label that spans lines, or a node syntax not listed above,
  can hide a container. In particular Mermaid 11's shape syntax, `db@{ shape: cyl, label: "Orders
  DB [PostgreSQL]" }`, is not read: such a node is silently not checked, so use `db[("...")]`.
  Edge text written as `A -- text(x) --> B` can be misread as a node; use the `-->|text|` form.
- A space between the id and its bracket, `q ["Queue [Kafka]"]`, is not read as a node, so that
  container is silently not checked; write `q["Queue [Kafka]"]`.
- The asymmetric shape `q>"Queue [Kafka]"]` is reported as `unbalanced-bracket`, because its `>`
  opens what only a `]` closes; use another shape.
- Only the six keywords above are supported: `stateDiagram` (version 1), `flowchart-elk`, `pie`,
  `gantt` and every other diagram type are reported as `no-keyword`. Use `stateDiagram-v2` and
  `flowchart`.
- Headings are read line by line, so a `## Constraints` line inside a multi-line HTML comment
  (`<!--` ... `-->`) still counts as the heading (and as a duplicate if the real one follows).
- The balance rule applies to sequence-diagram message text too, so `A->>B: retry (up to 3`
  is a finding although Mermaid renders it; close the bracket.
- An unreadable `.sdlc/config.json` includes one that is not a regular file (a named pipe, say),
  which is never opened, so it cannot hang the lint, and one larger than 1 MiB, which is not
  parsed.
- A line longer than 4,096 characters is a finding and is not otherwise checked.
- Only a table whose rows start with `|` is read as the inventory. A table written without leading
  pipes (`Container | Technology`) is not read, so every container is reported as having no row;
  start each row with `|`.
- Only `##` headings are read. A Setext heading (the text on one line, `---` under it) is not, so
  `Constraints` underlined that way is reported as a missing heading; write `## Constraints`.
- Only a value starting with lowercase `https://`, `ssh://` or `git@` is a repository URL. Any other
  value, `http://...` or `HTTPS://...` included, is read as a folder, so it is reported as a folder
  that does not exist, with a reminder of the URL forms.

## Enforcing the rules

The north-star's `## Architecture` section holds your rules as a numbered list. A rule that only a
person remembers decays, so each rule can say what enforces it, as a suffix at the end of the rule (same
line, or its own continuation line):

```
1. Dependencies point inward; no sibling imports across modules. Enforced by: ci:tests/test_layers.py
2. No plaintext secrets in config. Enforced by: decide:INV-004
3. Public functions are documented. Enforced by: review
4. A pattern choice no manifest shows (synchronous or asynchronous calls, say) is a decision record. Enforced by: review
```

Grammar: `Enforced by: <spec>[, <spec>...]` where a spec is `ci:<path>` (a file in the repository;
`ci:tests/test_x.py::test_name` is allowed and only the file part is checked), `decide:<id>` (an entry in
`.sdlc/decisions.json`) or the bare word `review`. The keyword is case-insensitive; paths and ids are not.
`Enforced by:` counts as a suffix only at the start of a line or right after a sentence end, a dash
(em, en, or spaced hyphen), a comma, a colon or an opening parenthesis, never after an ordinary word; if
a rule has several, the last one wins. A spec may be wrapped in one pair of backticks. A `ci:` path
cannot contain a comma, and a path ending in `/` is reported as a directory.

**Prefer a fitness function.** A tool that fails CI on the whole program beats a check that sees one
edit: import-linter (Python layering), dependency-cruiser (JavaScript), ArchUnit (JVM). Point `ci:` at the
file that runs it. `sigma-decide` is the in-editor seatbelt, not the main defence: it judges literal
assignments only and fails open. `review` is the honest label for "no machine checks this".

**What `/sigma-doctor` does with it** (local file reads only; no model, no network):

`python3 skills/sigma-doctor/scripts/doctor.py rules .sdlc`

- Rules with no suffix, or `review` only, are listed and never refused.
- A rule is **broken** when a named enforcement does not hold: the `ci:` path is missing, a directory,
  absolute, or outside the repository (including through a symlink); the `decide:` id is absent from, or
  not `active` in, the registry; the registry is missing or unreadable; or the spec is malformed. A good
  spec does not rescue a bad one on the same rule.
- `check` shows broken rules as one `[MISSING] architecture rule enforcement` row; `rules` exits 1 on
  them, and also when a present north-star could not be read (over a size limit derived from the
  machine's memory, not a regular file, not UTF-8).

**Limits.** "Exists" is not "runs": the doctor proves a named file is there, not that CI executes it or
that it tests the rule. An untracked or gitignored file satisfies `ci:`. Paths are not case-checked, so
on a case-insensitive filesystem (macOS) a differently-cased path may be accepted. A "rule" is a
heuristic over prose (a numbered line in the section plus its continuation lines), and it has not been
measured against a real model-drafted north-star.
