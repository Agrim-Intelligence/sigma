# System graph fragments

A system graph fragment is one JSON file that says what a repository's services, endpoints, topics,
owners, decisions, goals, files, requirements and quality scenarios are, and how they connect. Every edge carries evidence: where the claim came from, and how sure
the extractor was. This page is the contract; `skills/sigma-kg/scripts/sysgraph.py` enforces it. It does
not build, merge or query a graph, and it makes no network or model call. `graph.py build` produces a fragment from
one checkout ([the local graph](knowledge-graph.md#the-local-graph-graphpy)); merging and querying are later goals.

The vocabulary lives in `skills/sigma-kg/schema/sysgraph.v1.json`. That file is Sigma's own
vocabulary-and-rules document, read by hand-written code. It is not JSON Schema (not Draft-07); no
external validator reads it. The script reads every list below from that file, and a test holds this page to it.

## Shape

```
{ "sysgraph_version": "1.2", "repo": "<id>",
  "nodes": [ { "id": "Service:billing", "type": "Service", "name": "billing" } ],
  "edges": [ { "type": "calls", "from": "Service:billing", "to": "Endpoint:users:POST /v1/auth/token",
               "evidence": [ { "source": "static", "file": "src/billing/client.py", "line": 42,
                               "commit": "<40 or 64 lowercase hex>", "extracted_at": "2026-10-17T09:30:00Z",
                               "confidence": "resolved" } ] } ] }
```

Required top-level keys: `sysgraph_version`, `repo` (a non-empty string), `nodes` and `edges` (lists).
Other top-level keys are ignored. Nodes carry no evidence; each needs `id`, `type` and `name`, plus the
attributes its type requires (below).

## Node types

`Service`, `Repo`, `Team`, `Endpoint`, `Topic`, `Schema`, `Datastore`, `Function`, `Feature`, `BusinessRule`, `ADR`,
`PDR`, `GoalDecision`, `Goal`, `File`, `Requirement`, `QualityAttribute`, `QualityScenario`.

A node id is `Type:` followed by 1 to 500 characters with no control characters; `Type` is one of the
node types and must equal the node's `type`. Ids are unique within a fragment.

Id conventions for the 1.1 and 1.2 types. They are conventions for producers: validation does not check them,
except the `QualityAttribute` slug below.

- `ADR:<repo>/<YYYY-MM-DD-slug>`
- `PDR:<repo>/<YYYY-MM-DD-slug>`
- `GoalDecision:<repo>/<store id>`
- `Goal:<repo>#<issue or local goal id>`
- `File:<repo>/<path>`
- `Repo:<repo>`
- `Feature:<repo>#<unit name>`
- `<ADR|PDR>:<repo>/file/<file name>` for a file in a record folder that is not named as a record
- `GoalDecision:<repo>/file/<hash>` for a goal decision file that is not named as a record (the name is not shown),
  `GoalDecision:<repo>/archive-<year>.json` for an archive that cannot be read, and
  `GoalDecision:<repo>/archive-<year>.json/file/<index>` for an entry in one that has no record id
- `Requirement:<repo>#<issue>/FR-<n>`
- `QualityScenario:<repo>#<issue>/<slug>`
- `QualityAttribute:<slug>`

The `<slug>` of a `QualityAttribute` id must be one of `performance_efficiency`, `compatibility`,
`interaction_capability`, `reliability`, `security`, `maintainability`, `flexibility`, `safety`,
`observability`, `data_retention_privacy` and `cost`. It is checked on `QualityAttribute` nodes, and on a
`refines` target that is not among the fragment's nodes. The ends of other edge types are not judged by this rule.

`graph.py` marks a decision node with `unplaced` (badly linked), `unread` (the file was not read), `incomplete`
(a required attribute is missing; the validator then does not demand it, and still checks every attribute present)
and `no_successor` (the record says `superseded` and nothing supersedes it, so `status` is left out). It never fills
`choice`, `reason` or `status` on a `GoalDecision` ([what it reads](knowledge-graph.md#goal-decisions-in-the-graph)).

## Node attributes

Attributes are keys on the node itself. A required attribute must be present; a present one, `null`
included, must follow its rule. A text is a string of 1 to 2,000 characters. A date is `YYYY-MM-DD` by
shape only, with no calendar check. Other keys are ignored, `File` has no attributes, and a file's path is
its `name`. `QualityAttribute` has no attributes. A measure is a text that holds a digit (`0` to `9`) anywhere,
or starts with a `test:<name>` pointer; it is checked for form, not truth.

| node type | attribute | rule | required |
| --- | --- | --- | --- |
| `ADR` | `status` | one of `proposed`, `accepted`, `superseded`, `deprecated` | no |
| `ADR` | `date` | date | no |
| `ADR` | `statement` | text | no |
| `ADR` | `must_not` | text | no |
| `ADR` | `revisit_when` | text | no |
| `ADR` | `rejected_options` | list of 0 to 20 texts | no |
| `PDR` | `status` | one of `proposed`, `accepted`, `superseded`, `deprecated` | yes |
| `PDR` | `date` | date | no |
| `PDR` | `statement` | text | yes |
| `PDR` | `must_not` | text | yes |
| `PDR` | `revisit_when` | text | no |
| `PDR` | `rejected_options` | list of 0 to 20 texts | no |
| `GoalDecision` | `how` | one of `autonomous`, `human`, `imported` | yes |
| `GoalDecision` | `status` | one of `proposed`, `accepted`, `superseded`, `deprecated` | no |
| `GoalDecision` | `date` | date | no |
| `GoalDecision` | `choice` | text | no |
| `GoalDecision` | `reason` | text | no |
| `Goal` | `state` | one of `open`, `closed` | no |
| `Requirement` | `statement` | text | yes |
| `QualityScenario` | `source` | text | no |
| `QualityScenario` | `stimulus` | text | no |
| `QualityScenario` | `environment` | text | no |
| `QualityScenario` | `response` | text | no |
| `QualityScenario` | `response_measure` | measure | yes |

## Edge types

`exposes`, `calls`, `publishes`, `consumes`, `implemented_by`, `reads`, `writes`, `realised_by`, `enforced_in`, `governs`, `owned_by`,
`supersedes`, `decided_in`, `planned`, `changed`, `reused`, `part_of`, `blocked_by`, `imports`, `contains`, `tested_by`, `addresses`, `constrains`,
`refines`.

### Endpoint sets

Each of the thirteen edge types added after 1.0 may join only the node types below; the finding
names the edge and both types. The types are read from the id prefixes, so an end outside the fragment is checked too. The 1.0
edge types are not checked: `calls Datastore -> Team` is not refused.

| edge type | from | to |
| --- | --- | --- |
| `supersedes` | `ADR`, `PDR`, `GoalDecision` | `ADR`, `PDR`, `GoalDecision`, the same type as `from` |
| `decided_in` | `GoalDecision` | `Goal` |
| `planned` | `Goal` | `File` |
| `changed` | `Goal` | `File` |
| `reused` | `Goal` | `Function`, `File` |
| `part_of` | `Goal` | `Goal`, `Feature` |
| `blocked_by` | `Goal` | `Goal`, `Feature` |
| `imports` | `File`, `Function` | `File`, `Function` |
| `contains` | `File`, `Function` | `Function` |
| `tested_by` | `File`, `Function` | `File`, `Function` |
| `addresses` | `ADR` | `QualityScenario`, `Requirement` |
| `constrains` | `QualityScenario` | `Service`, `Endpoint`, `Datastore`, `Topic` |
| `refines` | `QualityScenario` | `QualityAttribute` |

Intended uses of the unchecked 1.0 edge types with the 1.2 nodes: `realised_by` joins a `Requirement` to the
`Feature`, `Endpoint` or `Function` that realises it, `enforced_in` joins a `QualityScenario` to the `Function`
that enforces it, and `governs` from a decision has no endpoint check:
it points from the decision to the thing it decides.

### Superseded decisions

For `ADR`, `PDR` and `GoalDecision` nodes, status and edges must agree. A node whose `status` is
`superseded` needs a `supersedes` edge pointing to it, and a node that such an edge points to needs `status`
`superseded` (no status fails). Only nodes in the fragment are judged: a target outside it is unchecked.
An edge with wrong endpoint types still counts as pointing at its target, but demands nothing of it. Cycles
and self-loops are not checked.

## Evidence

Each edge needs an `evidence` list of 1 to 8 entries. A missing, null, empty or non-list value is a finding
naming the edge. Fields:

- `source`: one of `contract`, `static`, `trace`, `human`, `doc`, `model`.
- `file`: repository-relative path (no leading `/`, no drive letter, no `..` segment, at most 1,024 characters).
- `line`: integer of at least 1.
- `commit`: 40 or 64 lowercase hex characters (SHA-1 or SHA-256 repositories).
- `blob`: the git blob id of the cited `file`, 40 or 64 lowercase hex characters. It requires `file`, and a
  malformed one is a finding even beside a good `commit`.
- `url`: `http` or `https`, at most 2,048 characters, no userinfo and no query string or fragment.
- `version`: the version of the document the `url` describes.
- `extracted_at`: UTC, `YYYY-MM-DDTHH:MM:SSZ`.
- `confidence`: one of `exact`, `resolved`, `inferred`.

Every entry requires `source`, `extracted_at`, `confidence` and an anchor: a `commit`, a `blob`, or both
`url` and `version`. A `url` alone or a `version` alone is a finding. `contract`, `static` and `doc` entries
also require `file` and `line`. A `doc` entry cites a written record in the repository, so its anchor is a
`commit` or a `blob`; `url` with `version` does not anchor it.

## Trust rule

`premise_eligible(edge)` in `sysgraph.py` says whether an edge may be used as a premise. A `model` entry must
have `confidence` `inferred` and never counts. A `doc` entry counts only on an intent edge: the intent edges
are `governs`, `supersedes`, `decided_in`, `planned`, `addresses`, `constrains` and `refines`. On any other edge type `doc` says what was meant,
not what the code does. An entry from `contract`, `static`, `trace` or `human` counts on every edge type.
Consumers must call the function; nothing here can force them.

## Versions

`sysgraph_version` is the string `MAJOR.MINOR`. A reader refuses a major it has no rules for, naming the
version it saw and the majors it supports, and stops after that one finding. A malformed version (`1`,
`01.0`, empty, a number, a missing key) is refused the same way. A higher minor of a known major is accepted
with a warning on stderr and unknown fields are ignored. A minor may add node types, edge types, evidence
sources, anchors and rules on the names it introduces; it is not limited to optional fields. A reader refuses
types and sources added after its own minor, even under a newer declared one: the warning is advisory. So a
1.0 reader refuses the 1.1 node and edge types, the `doc` source and an entry anchored by `blob` alone.

The 1.1 checks apply whatever minor a fragment declares. A fragment that passed a 1.0 reader is newly refused
by 1.1 in these cases only:

- an `ADR` node has a `status`, `date`, `statement`, `must_not`, `revisit_when` or `rejected_options` key that
  breaks its rule (for example `status` `Accepted`);
- an `ADR` node has `status` `superseded` and no `supersedes` edge, which 1.0 does not have, points to it;
- an evidence entry has an extra `blob` key that is malformed or has no `file` beside it.

The 1.2 checks apply only to the node and edge types 1.2 introduces, so no fragment that is valid under 1.1 is
newly refused. A 1.2 fragment given to a 1.1 reader gets the newer-minor warning, and a 1.1 reader refuses the
`Requirement`, `QualityAttribute` and `QualityScenario` nodes, the `addresses`, `constrains` and `refines` edges, and any other edge that ends at one of the new nodes.

## Validate

```
python3 skills/sigma-kg/scripts/sysgraph.py validate <file>
```

Exit 0: valid (prints `valid: N nodes, M edges, K dangling endpoints`). Exit 1: findings, one per line,
at most 100 printed then `… and R more`, and a final `findings: N` with the true total. Exit 2: usage
error, or a file that is missing, a directory, not UTF-8, not JSON, too deeply nested, or over the size
limit, or a missing schema file. `--max-bytes N` overrides the size limit in either direction. `version`
prints the supported majors. `validate` is read-only and stdlib only; it runs on the system python3.

## Query the graph of a checkout

```
python3 skills/sigma-kg/scripts/sysgraph.py query --seeds <term>
```

`query` is not part of validation: it builds the local graph of the checkout it runs in and prints a bounded,
cited subgraph around each term. It can write that build's cache and a knowledge gap. Gestures, flags, exit
codes and limits are in [knowledge-graph.md](knowledge-graph.md#asking-it-a-narrow-question).

## What validation does not claim

Validation is structural, not truthful. It does not check that a cited file or line exists, nor that it
says what the edge claims. A dangling edge (an endpoint that is not among the fragment's own nodes) is
structurally valid but unresolved; the count is printed, and merging resolves it later. Timestamps are not
compared to the clock. Findings echo field names and at most 80 characters of an offending value.

Ceilings: the file is read whole and parsed in memory, so the size limit is physical memory divided by 32,
a heuristic that the measurements below check. A larger fragment is refused with its size; there is no
streaming mode. Output is bounded at 100 lines whatever the input. The end-to-end run from an installed
plugin in a real host is unmeasured.

## Measurements

The table is for the 1.0 script and 1.0 fragments. Measured on a Mac16,8 with 24 GiB of memory (25,769,803,776 bytes), 2026-10-17, the macOS system python3 (a 3.9-series interpreter),
`/usr/bin/time -l python3 skills/sigma-kg/scripts/sysgraph.py validate <file>`, three runs per size, on
generated valid fragments (a quarter as many nodes as edges, one or two evidence entries per edge):

| edges | file size | wall time (3 runs) | peak resident memory | memory / file size |
|---|---|---|---|---|
| 10,000 | 3.4 MB | 0.15 to 0.18 s | 37 MB | 10.8 (interpreter baseline included) |
| 100,000 | 34.6 MB | 1.22 to 1.27 s | 258 MB | 7.5 |
| 1,000,000 | 349 MB | 15.2 to 16.6 s | 1.89 to 1.96 GB | 5.6 |

Time grows linearly with edges. Measured memory is at most 7.5 times the file size once the interpreter
baseline is amortised, well under the factor of 32 behind the size limit; on this machine the limit is
805,306,368 bytes, so the 1,000,000-edge file is accepted, and a file at the limit would be expected to
peak near 4.5 to 6 GB (an extrapolation, not a measurement). Nothing else was measured: other machines,
other Python versions, hostile or deeply nested input beyond the refusal test, and an agent invoking the
gesture from an installed plugin in a real host.

2026-12-22, with the 1.1 checks, on a 4-core Linux container with 15 GiB of memory and Python 3.13.18, three
runs each: 100,000 edges took 1.4 to 2.0 s and 228 MB (1.0 script on the same files: 1.4 to 1.6 s, 228 MB),
10,000 edges 0.20 to 0.26 s and 36 MB, and a decision-heavy fragment (100,000 `supersedes` edges over 200,000
`ADR` nodes, 53.5 MB) 3.4 to 3.7 s and 326 MB. 1,000,000 edges was not re-measured.

The 1.2 checks have not been measured, and nothing produces the 1.2 node and edge types yet, so their shapes
are untested on real data.
