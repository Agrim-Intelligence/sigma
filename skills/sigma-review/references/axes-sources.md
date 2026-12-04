# Review axes: sources merged

The frames merged and de-duplicated into the axes of [axes](axes.md). Kept out of `axes.md` so the
reviewer's own reading stays short; nothing here is an instruction.

- [Google eng-practices — What to look for in a code review](https://google.github.io/eng-practices/review/reviewer/looking-for.html) — 12 dimensions
- [Fowler / Beck code smells](https://refactoring.guru/refactoring/smells) — 22 smells in 5 families
- Clean Code ch. 17 — ~60 heuristics (C1–C5, F1–F4, G1–G36, N1–N7, T1–T9)
- [Production-hardening checklist](https://www.sachith.co.uk/code-review-checklists-that-work-production-hardening-practical-guide-jun-9-2026/) — 7 runtime axes
- [OWASP Top 10:2021](https://owasp.org/Top10/2021/A00_2021_Introduction/) — A01–A10

## What each axis absorbs

- Correctness & Intent — Google *Functionality*; Clean Code G2, G3, G4
- Concurrency & State — Clean Code G31
- Structure & Maintainability — Google *Design + Complexity + Consistency*
- Intelligibility — Google *Naming + Comments + Documentation*; Clean Code N1–N7, C1–C5, G16, G19, G20, G25
- Test Adequacy — Google *Tests*; Clean Code T1–T9
