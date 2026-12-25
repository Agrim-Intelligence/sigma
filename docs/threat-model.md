# Threat model

Sigma runs hooks and scripts on developer machines, can read and write GitHub
state, and can start optional background workers. This model states what it
protects, where untrusted data enters, and the mitigation actually present at
the cited source location. It is a security inventory, not a claim that every
risk has been eliminated.

## Assets

1. The user's source code and git history.
2. GitHub state: issues, PRs, branches, board, labels.
3. Credentials: the `gh` token, `SIGMA_SLACK_BOT_TOKEN`, `SIGMA_SMTP_PASS`, and
   the host's model credentials.
4. The developer machine: processes and files.
5. The user's model spend.

## Trust boundaries

| boundary | crossing and entry points |
| --- | --- |
| T1 | Issue, PR, and comment prose enters goal prompts and parsers: `skills/sigma-loop/scripts/blocker_scan.py:139`, `skills/sigma-loop/scripts/comment_watch.py:88`, `skills/sigma-loop/scripts/features.py:356`, `skills/sigma-loop/scripts/review_context.py:50`, and `skills/sigma-loop/scripts/slack_commands_listen.py:524`. |
| T2 | Repository content enters commands through configured checks: `skills/sigma-loop/scripts/pipeline.py:68`, `skills/sigma-loop/scripts/backlog_check.py:810`, `skills/sigma-loop/scripts/loop.py:5222`, `skills/sigma-rebase/scripts/verify_merge.py:122`, and `skills/sigma-loop/scripts/reviewer.py:243`. |
| T3 | Host hooks execute at prompts and tool calls: `hooks/hooks.json:3`, repo adoption is checked by `hooks/sigma_gate.sh:20`, and session-start's watcher/doctor diagnostic layer begins at `hooks/session_start.sh:173`. |
| T4 | Network destinations are GitHub, Slack, a configured webhook, SMTP, and the host's model process, enumerated in `docs/privacy.md:7-15`. |
| T5 | Background boundaries include detached watcher startup `skills/sigma-loop/scripts/loop.py:85`, the watcher loop `skills/sigma-loop/scripts/watch_daemon.py:906`, Slack listener lifecycle `skills/sigma-loop/scripts/slack_commands_listen.py:757`, and model subprocesses `skills/sigma-loop/scripts/autowatch.py:923`. |
| T6 | Local policy comes from managed settings `skills/sigma-loop/scripts/managed_settings.py:237` and the direct-edit sentinel is described in `docs/enforcement.md:59`. |
| T7 | Model-spawned sessions include `skills/sigma-loop/scripts/feature_judge.py:155`, `skills/sigma-loop/scripts/autowatch.py:923`, and `skills/sigma-loop/scripts/supervise_daemon.py:1`. |

## Threats and current mitigations

`none` means no current technical mitigation at this crossing. Medium and high
`none` rows point to an open GitHub issue; those issues are implementation work,
not evidence that the risk is already fixed. STRIDE letters are S (spoofing), T
(tampering), R (repudiation), I (information disclosure), D (denial of service),
and E (elevation of privilege).

| id | boundary | threat (STRIDE letter) | example | existing mitigation (file:line) or `none` | residual risk low/med/high | issue |
| --- | --- | --- | --- | --- | --- | --- |
| TM-01 | T1 | Prompt injection (E) | An issue asks a phase agent to execute a command or edit labels. | none | high | #362 |
| TM-02 | T1 | Phantom blocker write (T) | A confident `_BLOCK_RE` match writes a blocker edge to a third issue. | none | high | #362 |
| TM-03 | T1 | Parser confusion (T) | A hostile `Feature:` marker or Slack argument changes routing. | none | med | #362 |
| TM-04 | T2 | Repository-supplied value reaches a process or a file (E) | Any repository-supplied value that reaches a process or a file: a configured shell string or executable (`verify.command`, `review.command`, `knowledge_graph.builder`, `autowatch.drive_cmd`, `.sdlc/risk-detect.conf`), a git remote or branch that becomes an option (`work.remote`, `work.base`, `ledger.remote`, `ledger.branch`), an SMTP host or password variable (`notify.email`), and a committed symlink under `.sdlc/` that a write follows (#708). | `shell_policy.py` refuses repository-configured commands until an operator sets the Git-local opt-in at every sink above. For the verify path only (`loop.py verify` and `loop.py red`), it also accepts an operator-owned environment value bound to the repository and the exact command (#2066), refused when a tracked host environment-config file names it (Sigma cannot tell an operator's export from an agent's); a leading `-` in a git remote or branch is refused; `state.safe_state_open` refuses symlinks under `.sdlc/`; repo SMTP needs `SIGMA_ALLOW_REPO_SMTP=1`. A `tests.runners` template (#2084) takes plan text, so it runs only under the git-local grant (never the environment approval), `{file}`/`{name}` are `shlex`-quoted into an allowlisted template, and the red row binds the rendered command's hash | med | #422, #707, #708, #710 |
| TM-05 | T3 | Hook-triggered command execution (E) | A host invokes a configured hook on a prompt or tool call. | `hooks/sigma_gate.sh:20` | med | — |
| TM-06 | T4 | Credential exposure in logs (I) | A token-shaped value reaches a command or comment diagnostic. Coverage of every `gh` comment site is unverified. | `skills/sigma-loop/scripts/scrub.py:150` | med | — |
| TM-07 | T4 | Remote webhook egress (I) | `channel_webhook_url` names an Internet host instead of the documented local adapter. | none | high | #358 |
| TM-08 | T5 | Stale watcher appears idle (D) | A dead watcher reports no errors and is mistaken for an idle one. | `hooks/session_start.sh:173` | med | — |
| TM-09 | T5 | Listener cleanup omission (D) | SIGTERM or SIGHUP leaves Slack pid, heartbeat, and lock markers, preventing restart. | `skills/sigma-loop/scripts/slack_commands_listen.py:806` | low | — |
| TM-10 | T5 | Orphaned model descendant (D) | A timed-out, signalled, or SIGKILLed autowatch tick leaves a model descendant running. Residual: a descendant that calls `setsid` itself escapes the group, and a SIGKILL of the lifeline sentinel removes the backstop for a later SIGKILL of the tick. | `skills/sigma-loop/scripts/autowatch.py:773` terminates the driven session's whole process group (SIGTERM, grace, SIGKILL), a lifeline sentinel repeats that if the tick dies, and hosts without process groups refuse | low | #425 |
| TM-11 | T6 | Managed-policy deletion (T) | Removing the file makes an enrolled checkout read as unadopted. | `skills/sigma-loop/scripts/managed_settings.py:237` refuses an enrolled checkout whose file is gone, via markers outside the file. Residual: a checkout writer who also deletes the markers or runs `unenroll` is not bound (README, Managed settings) | med | — |
| TM-12 | T6 | Direct-edit bypass (T) | A local sentinel bypasses a hard plan gate when the key is not organization-locked. | `docs/enforcement.md:59` | med | — |
| TM-13 | T7 | Unbounded model spend (D) | A spawned model process spends beyond a sensible per-invocation budget. | `skills/sigma-loop/scripts/feature_judge.py:167` | low | — |
| TM-14 | T7 | Unsafe Slack merge (E) | `--unsafe-merge` removes interactive confirmation from a merge request. With unit upkeep off, a non-bot message in the authorized channel lands the unit with no approval; with it on, chat landing goes through the landing engine and needs the same local single-use unit approval, bound to the verified head, and the requester id is recorded. Residual: authority is channel membership alone, and an approval made locally cannot be tied to the person who then types the command. | `skills/sigma-loop/scripts/slack_commands_listen.py:1564` | med | — |
| TM-15 | T3 | Risky agent host configuration (E) | A host config grants every command, pipes a download into a shell, starts an unpinned MCP package, holds a literal credential in an `env` block, grants a wildcard on an interpreter, a package runner, git or gh, or turns the sandbox and approvals off. | `skills/sigma-doctor/scripts/host_config_scan.py:1` reads the project, user and installed-plugin configs of Claude Code, Codex and Cursor read-only and reports by file, rule and fixed fix text, never a value. Limits: report only, it does not block; prompt and skill prose are not scanned; the rule set is provisional; the wildcard-grant rule misses many forms, listed in [host config](../skills/sigma-doctor/references/host-config.md#not-detected). | med | — |
| TM-16 | T6 | Monitor removal under advisory ownership (T) | A goal diff deletes a hook, a CI workflow step, the watcher, the doctor or a ratchet baseline. With branch protection off, a CODEOWNERS file is advisory and nothing stops the merge. Residual: the finding is a warning, not a block, and a monitor weakened without removing lines is not seen. | `skills/sigma-loop/scripts/tamper_scan.py:175` flags deleted files and net-removed lines, and `skills/sigma-loop/scripts/work.py:7272` records a `monitor_touch` warn gate event; the review brief carries it. | med | #1999 |

## Operational reading

The mitigations above are deliberately narrow. For example, `scrub.py` redacts
known patterns but does not prove that every GitHub comment call is scrubbed;
watcher restart and stale detection reduce a liveness gap but do not make a
stopped process healthy. The linked follow-ups retain the owning acceptance
criteria and must be independently verified before this document can describe
their mitigation as present.

## Repository-configured shell commands

Pipeline checks, backlog embedders, and verification commands are repository
input. Sigma refuses them by default, including in a freshly cloned or adopted
checkout. After inspecting a project an operator may enable the trusted-project
compatibility path with:

```sh
git -C <trusted-project> config --local sigma.allowRepositoryShellCommands true
```

The setting is Git-local rather than `.sdlc/config.json`, so it is neither
committed nor supplied by a clone. It intentionally restores shell semantics
for every linked worktree of that trusted project; do not set it for a checkout
whose repository configuration you have not reviewed.

`/sigma-init`'s explicit `verify_detect.py confirm` and `set` gestures record
the same Git-local setting only after the operator confirms or supplies the
command. They refuse to enable a command outside a Git worktree. `decline` and
initial scaffolding never grant it.

For an environment where every session starts from a fresh clone, an operator
can instead approve the verify command once per environment (#2066):
`SIGMA_TRUSTED_VERIFY_SHA256` set to the value
`doctor.py verify-approval` prints, which is a hash of the repository's `origin`
`owner/name` and the exact command. It grants `loop.py verify`, `loop.py red` and the before run (`before_run.py`)
only, while every command they are about to run matches; no other sink above
reads it.

Its ceiling is the operator-versus-agent line:
- Sigma cannot tell whether a person or an agent exported the value, or
  rewrote `origin`. The doctor, which an agent may run, prints the value. Skill
  prose never names it, and every verify records which source granted it, but
  that is friction, not a control.
- A repository can fill the process environment from committed host
  configuration. A tracked file at a declarative host env-config path that names
  the variable refuses the approval (`repository-sourced`).
  - That is a tripwire, not a boundary. A committed env block can already run
    code (it can set `PATH` or `BASH_ENV`).
  - The files are read when Sigma checks, not when the host launched.
  - Not seen: code that builds the name at run time (hooks, setup scripts, CI
    workflows), and directories between the repository top and the launch
    directory.
- The identity is the URL's last two path segments, whatever the host: the same
  `owner/name` on another host or a mirror reads the same.
- Sigma's git reads for it drop every `GIT_*` variable and ignore global config,
  and a git location variable refuses.
- The approval binds the command text, not the files it runs.

**The affected-only command (#2535).** A second environment value approves one command template, ending in its
single `{files}` slot, under its own hash domain; it never substitutes for the verify approval, and neither
substitutes for it. The selected paths are appended to that template, so each one must be a plain
`tests/**/test_*.py` path outside the directories pytest skips by default, and the approved `verify.command` must
not name paths around it or exclude it on its command line (`--ignore`, `--ignore-glob`, `--deselect`). An option
that could take the first path as its value (`--cov`) needs `--` before `{files}`. Comparing against a before run
re-runs the recorded file list, under the same file checks, without deciding it again. Residuals:
- Repository content (the plan's Test map, `tools/test_deps.json`, the group files) picks which tests run, so a
  green subset is weaker evidence than a full green.
- An appended test file runs code the branch wrote, as the full run would; the claim that a subset adds no new
  code is not made.
- Exclusions written as `testpaths`, `addopts` or `norecursedirs` in pytest's ini files, or `collect_ignore` in a
  `conftest.py`, are NOT seen.
- Marker or keyword filters (`-m`, `-k`) of `verify.command` are not compared with a template you write yourself.
- An option that takes a separate value and is not on Sigma's list has that value read as a path, which only
  forces the full run.
- Nothing forces the full run before someone merges the feature branch into the base by hand. `feature_land.py`
  runs it, and only under the git-local grant.

Setup, refusals and residuals:
[cloud sessions](cloud-sessions.md#cloud-environment-setup).

## The conflict resolver session

The upkeep conflict resolver (`conflicts.resolve: agent`) is a deliberate, capped, opt-in headless model session, launched
by `skills/sigma-loop/scripts/feature_upkeep_launcher.py`. It is off by default and the library is imported by nothing
while the gate is closed. Its confinement: the environment is built from nothing (no repository-location variables, no
inherited credential; a credential is passed only when the operator names one, and only to the realpath-verified binary);
the prompt goes on stdin with untrusted text in nonce-delimited blocks; the directory must not sit under an ancestor holding
an instruction file and must be outside the real home and the repository; the process group is killed at a wall-clock cap;
every file in the directory is hashed before and after, and any change outside the conflicted set discards the result and
still charges it. A killed or unmetered run is charged the full per-run cap. Only flags in the launcher's confirmed-flag
table are passed; every other design flag is UNVERIFIED and refused. The team spend ceiling is eventually consistent (N
clones can overshoot by up to N - 1 times the per-run cap). Nothing here was run against the real command line: the
transcript location and format are UNVERIFIED, and an unreadable transcript is charged the cap.

## Credential-shaped lines at `work.py commit`

`work.py commit` stages the goal worktree with `git add -A` and refuses on two axes before anything
reaches a branch. This section is the operator's reference for both. The loop agent's rule is shorter
and is printed by the refusal itself: remove the literal or park the goal, never write an allowlist
entry.

**Secret-shaped names (#1555).** The name refusal covers `.env` and its variants,
`*.pem`/`*.key`/`*.p12`/`*.pfx`/`*.jks`/`*.keystore`, `id_rsa` and its siblings, `credentials.json`
and service-account JSON. The public half of a keypair and a staged deletion are never refused. A
repo that already ignores its `.env` never sees this refusal, because `git add -A` honours
`.gitignore`; `/sigma-doctor` reports the still-unignored ones before the loop's first commit.
`work.allow_secret_paths` clears an exact NAME, never content.

**Added content.** Every added staged line is matched against the commit shapes in `scrub.py`. Every rule
but one refuses on its own pattern. `credential-assignment` (a secret-like name, a separator, a value)
judges the VALUE (#2495); the name only says where to look. A name counts by how it ends, whatever comes
before it, so `EXAMPLE_TOKEN`, `dbPassword` and `cfg["password"]` count and `max_tokens` does not. The
separators are `=`, `:`, `:=`, `=>` and TypeScript's `?:` and `!:`.

| The value | Product code | Config, shell, any other file | Tests, scripts, docs |
| --- | --- | --- | --- |
| A quoted value that looks real | refused | refused | refused |
| An unquoted value, or any word of one, that is strongly random | refused | refused | refused |
| A literal later in the same value (a call argument, a default, a fallback) that is strongly random, or is one word of 8 or more characters that looks real | refused | refused | refused |
| Any other quoted literal of 8 or more characters | refused | refused | warned |
| An unquoted value that looks real but could be a name (`token2`) | passes | refused | code passes, a document warns, any other file is refused |
| Any other unquoted value of 8 or more characters that is the whole value | passes | refused | code and documents pass, any other file warns |

- **Looks real** is `scrub.looks_real`, the one test `tools/leak_scan.py` uses too: a digit and a letter, and
  not a placeholder, a template, a URL path or query, or a dotted or dashed name. **Strongly random** adds a
  known provider prefix, 3 or more letter/digit changes, or 24 or more characters with 4 or more digits.
- **Templates and Sigma's own redaction markers** (`${...}`, `$(...)`, `{{...}}`, `{name}`, `$NAME`, `%s`,
  `<a placeholder>`, `[REDACTED:<rule>]`) are taken out first and the rest is judged. One whose own text is strongly
  random stays in, and so does a shell default's text (`${NAME:-<text>}`), which is a literal.
- **A code file** is one whose basename has a stem and whose last suffix, compared case-sensitively, is in
  `scrub.COMMIT_CODE_SUFFIXES`. There an unquoted value is a name; in every other file it is a literal.
- **Tests, scripts and docs** are told by path (`scrub.commit_relaxed_path`): a `test`, `tests`, `__tests__`,
  `e2e` or `testdata` directory at any depth; a code file in a `spec` or `specs` directory or named `test_*`,
  `conftest.py`, `*_test.*`, `*.test.*` or `*.spec.*`; a TOP-LEVEL `scripts`, `docs` or `doc`; and
  `.md`, `.mdx`, `.markdown`, `.rst` and `.adoc` files. A deeper `scripts` directory is product code, unless the
  operator lists it in `work.weak_secret_paths` (below).
- **A warning** is one stderr line per file from `work.py commit`: rule, file, line and column, never the
  value. The commit lands. `work.py checkpoint` applies the same refusals and prints no warnings.
- **A value that goes on** (an open bracket or quote, or a trailing `\`, `=`, `??`, `||`, `&&`, `+`, `?:`, `or`,
  `and`, `if`, `else`, `do`) is read on into the next adjacent added rows, 20 at most, and a literal there is refused
  where it stands. The key line of a wrapped call passes. A `,` or `;`, or a closing bracket, ends the value,
  and so does a `{` directly after the separator: a mapping's fields have names of their own.

**What this catches less often than the gate before #2495.** Measured on 2,000 made-up values per shape with a
fixed seed, before and after. The earlier gate refused each shape below unless a figure says otherwise.

- A weak quoted literal in a test, a script or a document only warns. That includes a random value that
  holds no digit or no letter, or starts with `/`: at 8, 14, 20 and 24 random letters and digits 74.7%, 90.8%,
  97.2% and 98.8% are refused there (100% before), and the rest warn. A passphrase of words warns.
- A quoted value of 4 to 7 characters that does not look real passes everywhere (6 random letters and digits:
  65% refused, 100% before). So does an unquoted one in config.
- An unquoted value in a code file passes unless it is strongly random, a number included. An unquoted
  phrase of several words in config passes (86.7% before), and so does an unquoted weak value in a document.
- A random default of 6 or 7 characters in a call: 15.3% refused at 6, 63.4% before. A 24-character one: 98.8%,
  100% before.
- A `$` followed by a word, at the start of a password or after a symbol, reads as a variable, so `"$<word><2 digits>"`
  passes. A weak `<word>` or `{word}` reads as a placeholder.
- A weak literal given to another argument (`<key> = f(name="<word>")`), any literal after a `,` that ends the
  value, a mapping's own fields, and a value more than 20 rows below its key.
- A weak word in a YAML flow list (`<key>: [<word>]`), and an unquoted value in config with a quote in its middle
  when neither side of it is random or long enough on its own.
- A random value after a secret-like name in a comment of a code file, unquoted: judged as a name, so only a strongly
  random one is refused (83.3% at 20 letters and digits).
- In code and documents, a run of 7 to 12 lower-case hex characters that is not the first word of an unquoted value reads as an abbreviated
  commit hash.
- A weak `name=value` inside a string of a code file, such as a connection string, under 8 characters or
  with no digit.

**What neither gate catches.** A passphrase or a value with no digit as a call argument, a default or a fallback
(0% before and after; #978); a literal compared with `==`; a next row that starts with the operator (`or
"<value>"`) under a key line that looks complete; a heredoc or a YAML block scalar; UTF-16 text; and a value
assembled at run time from pieces that do not look real.

**What it catches now.** An environment-style name with an unquoted random value was never matched. In a
`.env` or YAML file 100% are refused from 8 characters up (0% before).

Provider rules (`aws-key`, `gh-token`, `stripe-key` and the rest) are unchanged, still fire on their own
shapes and have no allowlist: a synthetic value that matches one parks the goal.

**The allowlist, `work.allow_secret_content`.** A line that is still refused and holds no credential
is cleared only by an entry in the MAIN checkout's `.sdlc/config.json`, and an entry is an OPERATOR
ruling: a loop agent never writes one itself, attended or not. The agent removes the literal, reads
the value from the environment, or parks the goal with `record parked "<why>"`, in the order the
refusal prints. Where `.sdlc/config.json` is tracked, the operator's edit leaves the main checkout
dirty, so #954's dirty-root check refuses the next `work.py start` (with `work.base` set and the main
checkout on it) until the edit is committed. Two entry forms, narrowest first:

- `{"rule": "credential-assignment", "line_sha256": "<hash>", "reason": "<why>"}` clears that one
  line, in any file, until the line changes. The refusal prints the command that hashes the goal
  worktree's copy without showing the line, shaped like
  `python3 <sigma>/skills/sigma-loop/scripts/work.py line-hash <worktree>/<path> <line>`. The hash
  is the sha256 of the stripped line; a CRLF line hashes as its LF twin, and bytes that are not
  UTF-8 decode to U+FFFD on both sides. An entry on the line where a value
  starts also clears the rows it goes on to, so an entry written before #2495 still works; an entry on one of
  those rows clears that row only.
- `{"rule": "credential-assignment", "path": "<exact repo-relative path>", "reason": "<why>"}` is
  WIDE: it clears every current and future `credential-assignment` hit in that file, a real literal
  added there later included, so it is for a file of fixtures only.

An entry counts only when its `rule` is exactly `credential-assignment` (no wildcard, no provider
rule), its `reason` is a non-empty string, and it carries exactly one of `path`, compared exactly
with git's raw repo-relative path (a leading `./` or another letter case never matches), or
`line_sha256`, 64 lowercase hex. Anything else is ignored, never a crash and never a bypass, and the
refusal says how many entries it ignored. The refusal never prints a line hash.

**Directories where a weak value only warns, `work.weak_secret_paths`.** A list, empty by default, of exact
repo-relative directories such as `pkg/scripts`, for test tooling that lives inside a package. Under one, the two
weak rows of the table (a quoted literal, or an unquoted whole value, of 8 or more characters) warn as they do in a
test. A value that looks random, a provider key, a secret-shaped name and every other rule still refuse there. The
cost: under a listed directory a real but weak password is only warned about, and so is a quoted random value that does
not look real: 25% of values of 8 random letters and digits, 6% at 16, and 32% of 16-character values with symbols
(measured, 5,000 each). So list test tooling, never product code. `/sigma-doctor` flags an entry that is no directory. An entry is an OPERATOR ruling, as above: an agent never writes one itself. It matches whole path
parts, case-sensitively, so `pkg/scripts` covers neither `pkg/scripts2` nor `other/pkg/scripts`; one trailing slash
is allowed. A glob character, an empty string or part, `.`, `..`, an absolute or `~` path, a backslash, outer white
space or anything but a string is ignored and counted in the refusal and by `/sigma-doctor`, and opens nothing.

**What this does not guarantee.** `work.py commit` reads the MAIN checkout's `.sdlc/config.json`, not
the goal branch's, so an entry is visible in review only where that file is committed; a repository
that ignores `.sdlc/` reviews no entry at all. The operator-only rule is prose: nothing in code can
tell an operator's edit of that file from an agent's. The stored hash is an unsalted sha256 of a line
that is being committed anyway.

## The ruleset bypass at `work.py merge` (#2092)

`work.merge_bypass: "ruleset"` (off unless that exact string) lets an unattended run merge a pull request that GitHub
reports BLOCKED, using the merging account's own ruleset bypass. It is the one place Sigma merges past a rule GitHub
reports, so the list of what it trusts is short and explicit.

**It trusts:**
- the person who set it: the setting is an operator's statement that an unattended run may use this account's bypass.
  Nothing in code can tell an operator's edit of `.sdlc/config.json` from an agent's, and `/sigma-init`, the config
  template and `tools/cloud/setup.sh` never write it;
- GitHub's reads: `rules/branches/<base>` lists the active rules, `rulesets/<id>` and `orgs/<org>/rulesets/<id>`
  carry `current_user_can_bypass`, and `branches/<base>/protection` answers `Branch not protected` only when there is
  no classic protection. An `evaluate`-mode ruleset is not listed (UNMEASURED) and so is neither read nor bypassed;
- the review gate it is gated on: under `approval`, a `sigma:approve` comment from a trusted author, which is
  self-authored (#1195) and, where the invocation adapter is off, can be posted by anyone who comments as a
  collaborator. The bypass makes that weaker control stand in for a ruleset's required approving review, which is
  why it refuses when a ruleset requires reviews and `work.require_review` is `off`.

**It does not trust, and refuses:** classic branch protection (any, even one requiring nothing, or one it could not
read); a required check without a passing run on the exact head, or any failing or pending check; a rule from a
ruleset whose `current_user_can_bypass` is anything but `always` (`pull_requests_only` included); a merge-queue rule;
a rules reply that is empty, not a list, malformed, or a full 100-rule page; more than 10 rulesets; a conflict, an
unreadable PR, a stale head, a branch behind where a strict check rule needs it. Each parks and names its condition.

**Residual risks, stated:**
- The bypass is the account's, so anything that can run a goal as that account and set the key can merge past the
  rulesets. The merge carries the vetted head sha, so a push after the checks cannot ride along (GitHub refuses a
  moved head), but a diff that passed its own required checks and a self-approval merges unattended.
- A rule type the rules list does not describe, or a ruleset that changes between the reads and the merge, is not
  seen. The reads are a few seconds apart and are not atomic.
- Whether GitHub's REST merge honours the bypass at all, for any token and for the cloud proxy's in particular, is
  UNMEASURED (#2092 AC-5). A refused merge parks as any refused merge does.
- Evidence is local and on the PR: the merge line, the ledger and journal `why` where those are on, and one PR
  comment after the merge. The comment can fail without undoing the merge; the line then says so.

Tests: `tests/test_work_merge_bypass.py` (fakes only).

## Pull requests that change agent or CI configuration

`.github/workflows/sensitive-paths.yml` runs `tools/sensitive_paths.py` for every pull request. When the pull
request's file list has a listed path, it posts one comment naming the files, and edits that comment on later runs.
**It blocks nothing:** the job stays green on a hit, and a person still has to read the comment.

**Flagged**, ignoring letter case:
- a file named `AGENTS.md`, `CLAUDE.md`, `GEMINI.md` or `.mcp.json`, in any directory;
- anything under, or named, `.claude`, `.cursor`, `.cursor-plugin`, `.codex`, `.gemini`, `.vscode` or `hooks`;
- `.github/workflows/` at the repository root.

Added, changed, renamed (old and new name) and removed files all count. Removing a hook or a workflow matters as
much as adding one.

**How it is kept safe.** It uses `pull_request_target`, so it holds a token that can write comments. It checks out
only the default branch and reads file names over the API; nothing from the pull request's head is checked out or
run. File names are escaped before they reach the comment or the log. If the list cannot be read in full (an API
error, or more than the 3000 files the API returns) the job fails instead of reporting no hit.

**What it does not stop:**
- a direct push, which has no pull request;
- a merge by someone, or something, that ignores the comment;
- instructions or code outside these paths: files that `CLAUDE.md` imports with `@` (such as
  `docs/output-contract.md`), `skills/`, `.claude-plugin/`, `.codex-plugin/`, `.agents/`, symlink targets,
  scripts that hooks or workflows call, and `.github/actions/`;
- look-alike names that only some filesystems treat as a listed name;
- suppression by the pull request itself: a branch in the same repository can add a workflow with
  `pull-requests: write` that edits or deletes the comment;
- imitation: another comment or check can be made to look like this one;
- a file added and then removed within one pull request: the list is the net diff, so it is not shown although
  the history may keep it.

**The comment has a size limit.** A name too long for its line is cut in the middle (`[...]`), keeping both ends,
so a listed directory deep inside a very long path may not appear in the line. When the lines do not all fit, the
shortest path for each listed name and for each listed directory is shown first and the comment counts the rest as not
shown. Long names cannot push out every hit of another listed entry, but they can push out other hits under the
same entry. Read the pull request's file list when the comment says names are not shown.

Runs can overlap. An older run that finishes last overwrites a newer comment with its older list, until another
pull request event or a re-run repairs it. Two runs can also rarely post two comments; later runs edit the oldest.
This workflow has
not been run on GitHub yet: what is tested is the script against a fake `gh`, and the workflow file's text
(`tests/test_sensitive_paths.py`).
