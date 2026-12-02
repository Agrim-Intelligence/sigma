# Design principles: sources

The works behind [design-principles](design-principles.md). Kept out of the canon so the phase
agent's reading stays short; nothing here is an instruction.

## Block 1 — SOLID, coupling and cohesion, DRY/KISS/YAGNI, deep modules

- Robert C. Martin — *Agile Software Development: Principles, Patterns, and Practices* (SOLID);
  *Clean Architecture* (SRP as "one actor", the dependency rule) — P1–P5
- Barbara Liskov and Jeannette Wing — "A Behavioral Notion of Subtyping" (1994) — P3
- Karl Lieberherr et al. — the Law of Demeter (Northeastern University, 1987); Martin Fowler —
  "TellDontAsk" — P8
- Erich Gamma, Richard Helm, Ralph Johnson, John Vlissides — *Design Patterns* ("favour object
  composition over class inheritance") — P9
- Andrew Hunt and David Thomas — *The Pragmatic Programmer* (DRY as knowledge, not text) — P10
- Sandi Metz — "The Wrong Abstraction" (2016); the Rule of Three (Don Roberts, via Fowler's
  *Refactoring*) — P10
- Ron Jeffries / Extreme Programming — YAGNI — P10
- John Ousterhout — *A Philosophy of Software Design* (deep versus shallow modules, pulling complexity
  downwards) — P11
- Larry Constantine and Ed Yourdon — *Structured Design* (coupling and cohesion) — P6, P7

A later block appends its own `## Block N` heading and list here.
