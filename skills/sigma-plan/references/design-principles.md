# Design principles — the canon

One home for the design principles every phase applies. A phase carries a pointer and its own
checklist of principle IDs; the principle itself, its intent and its examples live **only here**
(restating one elsewhere would break P10 — it is one piece of knowledge). Sources:
[sources](design-principles-sources.md). Nothing here is an instruction to restructure code.

Block 1 holds P1–P11. Later blocks (GoF patterns, language internals, concurrency, refactoring /
PoEAA / DDD, review process, architecture) **append** — see *Appending a block* below.

---

## The principles

| ID | Principle | One line | Cheapest to get right | Checked where the author is blind |
|----|-----------|----------|-----------------------|-----------------------------------|
| P1 | Single Responsibility | One reason to change = one actor | Plan | Plan-Review, Review ax.6 |
| P2 | Open/Closed | Add behaviour with new code, not edits | Plan (when the 2nd variant is real) | Plan-Review, Retro |
| P3 | Liskov Substitution | A subtype never accepts less or promises less | Implement | Review ax.6 |
| P4 | Interface Segregation | Small, role-shaped interfaces | Plan | Plan-Review, Review ax.6 |
| P5 | Dependency Inversion | Business code owns the abstraction it depends on | Plan | Plan-Review, Review ax.6 |
| P6 | Low coupling | Talk through methods, never into another module's data | Implement | Research, Review ax.6 |
| P7 | High cohesion, "utils" | Pure functions may be static; I/O is injected | Implement | Review ax.6 |
| P8 | Demeter / tell-don't-ask | Depend on your neighbours, not their wiring | Plan (shape the method) | Review ax.2 + ax.6 |
| P9 | Composition over inheritance | Has-a and delegate, before is-a | Plan | Plan-Review, Review ax.6 |
| P10 | DRY, KISS, YAGNI | One home per piece of knowledge; fewest moving parts; no imagined needs | Goal (name the rule's home) | Research, Plan-Review, Review ax.6, Retro |
| P11 | Deep modules | Small interface, substantial hidden complexity | Plan | Plan-Review, Review ax.6 |

Why those columns: the author can self-check what is visible while writing (the *Implement* rows);
what needs a reader who did not write it, or the whole radius, is checked later (the same split as
`axes.md`'s "prevent at implement, verify at review").

## How findings from this canon are filed

- A finding names the principle ID **and the concrete harm**: a change that breaks, a test that
  cannot be written, a caller that crashes. Review's precision rules apply unchanged: a written
  failing case before it may block, otherwise it is an `sdlc:followup`.
- A "violation" with no concrete harm is a **nit**, never a blocker. A principle is a reason to look,
  not a verdict.
- **Legacy zones win.** Nothing here licenses restructuring a legacy file: the `zones.py`
  sprout-or-wrap rules apply, and a dropped improvement goes to retro's `Deferred roots`.

---

## P1. Single Responsibility (SRP)

- **Rule:** a module has one reason to change.
- **Intent:** a "reason" is one actor or source of requirements (finance, the DBA, compliance, an
  external API vendor), not "does one thing". Splitting along every function is the misreading (see P11).
- **Example 1:** a class that both formats an invoice and saves it to the database has two reasons to
  change: finance changes the format, the DBA changes the schema.
- **Violation (example 2):** `ChartCoder` fetches a chart from the EHR vendor, calls the LLM to assign
  codes, and writes an audit row to Postgres. Three reasons to change: the vendor's API, the
  prompt/model, the compliance audit format. Any one edit risks the other two, and the coding logic
  cannot be unit-tested without mocking the vendor and the database.
- **Fix:** `EhrClient` (only talks to the vendor), `CodingEngine` (only the LLM), `AuditRepository`
  (only Postgres), plus a thin `ChartCodingService` that calls them in order. A prompt change touches
  only `CodingEngine`, tested with fakes for the other two.
- **Nuance — SRP does not promise that one feature touches one class.** A feature that genuinely
  involves two concerns touches two classes, and that is correct.
  - Compliance wants every coded chart to record the model version: `CodingEngine` captures the
    version; `AuditRepository` gets a new column and an updated insert. One feature, two classes, fine.
  - A "discount code" on bookings: the discount rule goes only in the business-logic class; the column
    and query go only in the persistence class. Neither knows how the other did its part.
  - The point is the changes that touch only one side: a pricing rule with no schema change, or an
    index, migration or ORM upgrade with no business change. With SRP those cannot break each other,
    and the logic is testable without a database.
- **Review signals:** a class named `*Manager`/`*Handler` importing HTTP, ORM and LLM libraries
  together; a test needing five mocks; one class changed in a single PR for unrelated reasons.
- **Do not flag:** a feature diff touching both a logic class and a repository class. That is expected.

## P2. Open/Closed (OCP)

- **Rule:** open for extension, closed for modification. Add behaviour by writing new code, not by
  editing working, tested code.
- **Violation:** a coding engine with one function holding an if/else on specialty (cardiology,
  orthopaedics, radiology…). Every new specialty edits that function and risks the existing branches.
- **Fix:** a `SpecialtyRules` interface with `apply(chart)`; one class per specialty; the engine looks
  the class up in a map/registry and calls `apply` without knowing which one it got. Adding oncology is
  one new class plus registration; the engine is untouched.
- **Intent:** OCP is the goal; Strategy is the most common technique, but Decorator, Template Method
  and plug-in registries also achieve it. A central registry still needs one line per new variant;
  self-registration (a Python decorator, Spring auto-wiring) removes even that.
- **Tension with YAGNI (P10), resolved:** do not build the extension point speculatively. Add it when
  the second real variant arrives. This is the "four forces" rule in `sigma-plan-review` §3 and the
  "third case in a type conditional" rule in `sigma-review` axis 6 — link to them, never restate them.
- **Review signal:** a diff adding a third or later case to a type conditional (that rule's home is
  axis 6).

## P3. Liskov Substitution (LSP)

- **Rule:** code that works with a parent type keeps working with any subtype, with no surprises.
  Rule of thumb: a subtype may accept more and promise more; it may never accept less or promise less.
- **Example 1:** `Square extends Rectangle`, where `setWidth` also changes height. A caller sets width
  5 and height 4 and expects area 20, but gets 16. The fix is not to subclass at all: both implement a
  `Shape` interface with `area()`.
- **Example 2:** `LLMClient.complete()` promises text or a timeout error. `CachedLLMClient` returns
  `None` on a cache miss, and every existing caller crashes. Fix: keep the contract — on a miss, call
  the real model and still return text.
- **Review signals:** an override that raises `NotImplementedError` / "not supported", returns
  `None`/null where the parent never did, narrows accepted input, or adds a new exception type callers
  do not handle.

## P4. Interface Segregation (ISP)

- **Rule:** no client is forced to depend on methods it does not use; prefer several small,
  role-shaped interfaces over one fat one.
- **Violation:** one `EhrClient` interface with five methods (fetch chart, write back codes, list
  appointments, upload documents, fetch billing). A read-only EHR integration must implement all five,
  throwing "not supported" for four.
- **Fix:** `ChartReader`, `CodeWriter`, etc. The read-only EHR implements only `ChartReader`; a full
  integration implements several. Each caller depends only on the role it needs: the coding engine
  asks for a `ChartReader`.
- **Link:** those "not supported" stubs were also an LSP violation (P3). Fixing ISP often fixes LSP.
- **Misreading:** an interface shaped by the *provider* ("everything the vendor offers") instead of by
  the *caller* ("what this caller needs").
- **Review signal:** an implementation whose methods mostly raise "not supported"; a caller using one
  method of a five-method interface.

## P5. Dependency Inversion (DIP)

- **Rule:** high-level business logic does not depend on low-level details; both depend on an
  abstraction, and the business layer owns that abstraction.
- **Violation:** `ChartCodingService.__init__` does `self.repo = PostgresAuditRepository()` and
  `self.llm = OpenAIClient()`. Business logic is welded to Postgres and OpenAI; switching providers, or
  testing without a database, means editing the service.
- **Fix:** the service declares `AuditRepository` and `LLMClient` interfaces and receives
  implementations through its constructor. Production wiring (the composition root) passes the Postgres
  and Claude versions; tests pass fakes. Swapping providers is a one-line change in the wiring.
- **Trap — inversion is not injection.** Dependency Inversion (the principle: depend on abstractions
  owned by the business layer) is not Dependency Injection (the technique: pass dependencies in). You
  can inject and still violate inversion, e.g. by injecting the concrete `PostgresRepo` type rather than
  an interface.
- **Review signal:** business code calling a DB, HTTP or LLM client constructor; a constructor
  parameter annotated with a concrete infrastructure class.

## P6. Low coupling

- **Rule:** a module does not depend on another module's internals; you can change A without changing B.
  Intent: talk through methods; never reach into another module's data.
- **Example 1:** `CodingEngine` reads `chart.raw_json["sections"][2]["text"]` to get the physician
  note. That couples coding to the vendor's JSON layout; if the vendor reorders sections, coding breaks
  though nothing about coding changed. Fix: the EHR client exposes `get_physician_note()`, and only it
  knows the layout.
- **Example 2:** `BookingService` sets `payment.status = "CAPTURED"` directly instead of calling
  `payment.capture()`. If payment renames the field, or adds a fraud check before capture, booking
  breaks or silently skips the check.
- **Review signal:** subscripting into another module's raw structure; assigning to another object's
  field.

## P7. High cohesion, and the "utils" question

- **Rule:** everything inside a module serves the same purpose and works on the same data.
- **Violation:** a `Utils` class with `format_date`, `send_email`, `calculate_icd_risk_score`,
  `retry_http_call`. Nothing shared but the file; it is imported everywhere and nobody owns it.
- **Fix:** move each method to where it belongs: date helper, notification service, coding domain,
  HTTP client.
- **Nuance — reuse is not the problem; lumping is.**
  - Static utilities are fine only for pure functions: same input → same output, no side effects, no
    I/O (format a date, parse a string, round money).
  - Anything that does I/O, can fail, time out or need retries (sending email) is an injectable class,
    not a static method, so tests can substitute a fake and it can be configured. This ties back to P5.
  - Business intent ("email the vendor their final statement") belongs in a domain service (a vendor
    service) that uses the injected `EmailSender`, not in a utility.
- **SRP link:** SRP (P1) is essentially high cohesion applied to reasons for change.
- **Review signal:** a `Utils`/`Helpers`/`Common` module with unrelated imports; a static method that
  opens a socket or file.

## P8. Law of Demeter, and tell-don't-ask

- **Rule:** a method calls methods only on itself, its parameters, objects it creates, and its direct
  fields — not on objects those return.
- **Violation:** `booking.getCustomer().getWallet().getBalance()`. The caller depends on three classes
  and on how they are wired together. Move the wallet into an `Account` object and this caller breaks,
  though it never cared about that structure.
- **Not a violation (avoid false positives):** `factory.create().process()`, builders, fluent and stream
  chains. The returned object is handed to you by design, and you depend only on "the factory gives me
  X" and "X has `process()`". The test is not the number of dots; it is whether you depend on someone
  else's internal wiring.
- **Fix, in two grades:**
  - `booking.canAfford(amount)` moves the logic inside, but it is still "ask". Better than the chain,
    only halfway.
  - `booking.pay(amount)` is the real "tell": the wallet checks and debits in one step, or raises
    `InsufficientFunds`.
- **Correctness point:** ask-then-act creates a check-then-act race — the balance can change between
  `canAfford` and the debit. Doing both in one call closes it. This is a named pattern in review
  axis 2 (Concurrency & State).
- **Review signal:** a chain that walks through another object's structure (not a factory, builder or
  fluent chain); `if x.can_…(): x.do_…()` across an object boundary on shared state.

## P9. Composition over inheritance

- **Rule:** prefer "has-a" (hold an object and delegate) over "is-a" (subclass).
- **Why:** (1) every subclass must keep all of the parent's promises (P3), which is easy to get wrong;
  (2) the fragile base class problem: children depend on how the parent works internally, so a
  harmless-looking parent change (one method starting to call another) silently breaks a child that
  overrides one of them.
- **Example:** an LLM client needs optional caching, retries and logging. With inheritance:
  `CachedClient`, `RetryingClient`, `CachedRetryingClient`, `CachedLoggingClient`… 7 classes for 3
  features. With composition, each feature is a small wrapper implementing the same `LLMClient`
  interface that holds an inner client and adds one behaviour (`RetryingClient` calls the inner
  `complete` and retries on timeout). They stack at startup in any order — retry around cache around the
  real client — so 3 classes give any combination. This is the Decorator pattern.
- **When inheritance is fine:** a true is-a relationship, a shallow hierarchy, and a parent designed for
  extension (an abstract base with a template method).
- **Review signal:** a subclass created to reuse code rather than to model a real subtype; a hierarchy
  multiplying per feature combination.

## P10. DRY, KISS, YAGNI

- **Rule:** one authoritative home for every piece of knowledge (DRY); the fewest moving parts that
  solve today's problem (KISS); nothing built for an imagined need (YAGNI).

### DRY — Don't Repeat Yourself

The most misread principle, so both directions are encoded.

- **Real meaning:** every piece of **knowledge** (a business rule or fact) has exactly one
  authoritative home. It is about knowledge, not text.
- **Direction A — same knowledge, different-looking code → violation, merge it.** "A seat hold expires
  after 10 minutes" appears as `600` in Python, `10 * 60 * 1000` in JavaScript and
  `INTERVAL '10 minutes'` in SQL. No two lines are textually equal, yet it is one rule in three places;
  change it and you will miss one. Fix: one config value all three read.
- **Direction B — identical-looking code, different knowledge → NOT a violation, keep them apart.**
  - `is_valid_claim_amount(x): return 0 < x <= 50000` is a payer billing limit.
  - `is_valid_refund_amount(x): return 0 < x <= 50000` is a finance refund policy.
  - Merging them into `is_valid_amount()` looks like DRY but is wrong: two rules, two owners, equal by
    coincidence. When finance changes the refund cap to 20,000, the shared function either breaks claims
    or grows an `if is_refund` flag. This is accidental duplication; merging it is premature abstraction.
- **Decision test:** "If one copy changes, must the other change too?" Yes → same knowledge → one home.
  No → leave them apart.
- **Supporting heuristics:** Sandi Metz — "duplication is far cheaper than the wrong abstraction". The
  Rule of Three: do not extract a shared abstraction until the third real occurrence.
- **Review signal:** the same constant or rule re-typed in another file or language (A); a shared
  helper that has grown an `if is_<caller>` flag, or a merge of functions owned by different rules (B).
- **Do not flag:** equal-looking functions owned by different rules or teams — that is B, not Duplicate Code.
- **Phase consequences:** Research hunts Direction A (the "duplicated sources of truth" item). Plan and
  Review must also catch Direction B: a plan or diff that merges coincidentally-equal code owned by
  different rules or teams. Axis 6's "Duplicate Code" smell carries this caveat.

### KISS — Keep It Simple

Of two designs that both solve today's problem, pick the one with fewer moving parts; every layer is
more code to read, test and debug, and more ways to fail.

- **Example:** seat holds expire after 10 minutes. The complex way is a scheduler service tracking every
  hold with a release job. The simple way is a Redis key with a 10-minute TTL, which frees the seat
  automatically.

**Review signal (KISS):** a scheduler, queue or service where a TTL, a column or a function call would do.

### YAGNI — You Aren't Gonna Need It

Do not build for imagined needs.

- **Example:** integrating one EHR but building a generic plug-in framework for ten "just in case". You
  pay the complexity now, and when the second EHR arrives its needs usually differ from the guess.
- **YAGNI vs OCP (P2), resolved:** start simple, with a clean client behind a small interface. Add the
  plug-in/extension point when the second real case appears, because by then you know what the two have
  in common. `sigma-plan-review` §3's "four forces" rule encodes when an abstraction is justified —
  link it.
- **Review signal (YAGNI):** a framework, registry or interface with one user and no recorded second
  variant (the rule's home is `sigma-plan-review` §3; a single-implementation interface is not over-built
  when one of its four forces applies).

## P11. Deep modules (Ousterhout)

- **Rule:** a deep module has a small, simple interface hiding substantial complexity. A shallow
  module's interface is nearly as complex as what it does, so it saves callers little.
- **Classic deep example:** Unix file `open`/`read`/`close` — a few calls hiding disk blocks, caching
  and permissions.
- **Shallow (violation):** `ChartFetcherConfigBuilder` (one method that sets a URL) →
  `ChartFetcherFactory` (just calls the builder) → `ChartFetcher` (wraps one HTTP call). Three classes
  and three interfaces to learn, and together they do almost nothing. This is what SRP (P1) taken too
  far produces.
- **Deep (fix):** one `EhrClient.get_chart(patient_id)` that internally handles auth and token refresh,
  retries, pagination, and mapping messy vendor JSON to a clean `Chart`. Callers learn one method.
- **Rule of action:** pull complexity downwards. Deal with the hard part once inside the module rather
  than pushing it onto every caller.
- **Review signal:** pass-through classes or methods that only forward to one other call; a chain of
  thin classes that must all be understood together (overlaps the "Middle Man" and "Lazy Class" smells
  in axis 6 — cross-reference, do not duplicate).

---

## Phase wiring — which phase owns which principles

Each phase's `SKILL.md` links here and carries only its checklist of IDs; the table is the map.

| Phase (skill) | Owns | IDs |
|---------------|------|-----|
| Goal (`sigma-brainstorm`, `sigma-goal-design` §4) | the rule's owner and home; real variants | P10 A, P2, P10 YAGNI |
| Research (`sigma-research` §3) | name existing violations in the blast radius | P10 A/B, P6, P8, P7, P3, P4, P5 |
| Plan (`sigma-plan` §2) | design decisions for a new or reshaped module | P1, P5, P4, P9, P2, P10, P11, P8 |
| Plan-Review (`sigma-plan-review` §3) | adversarial checks on the plan | P1→P11, P10 A/B, P9, P3, P4, P5, P8 |
| Implement (`sigma-implement`) | write-time self-checks | P7, P5, P6, P8, P3, P10 |
| Review (`sigma-review` axes 2 and 6) | principle findings with concrete harm | P1, P3, P4, P5, P7, P9, P11, P8, P10 |
| Retro (`sigma-retro` §1) | hand-offs across goals | P2, P10 A/B, repeated findings |

The Goal phase is wired into the skills that *write* the goal and design (`sigma-brainstorm`,
`sigma-goal-design`), not into `sigma-goal`, which only sequences the phases.

## Appending a block

Later blocks add to this file; they do not restructure it.

1. Add rows to the table above with the next free ID (P12, P13, …); never renumber.
2. Add one `## P<n>. <name>` section per principle with the same fields: rule, intent, misreading/trap,
   violation, fix, review signal / do-not-flag.
3. Add each owning phase's IDs to the wiring table and, in that phase's `SKILL.md`, to its existing
   checklist line — no second link, no restated principle.
4. Extend the `tests/test_design_principles_canon.py` ID range so the new headings are pinned.
5. Stay inside the budgets: `evals/phase_context_budget.json` never rises to absorb growth, so a
   checklist addition is paid for by a cut in the same phase file.
