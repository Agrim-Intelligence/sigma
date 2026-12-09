# Plan: #2346 judge parametrize cases passed as `argvalues=`

Inputs: issue #2346, `.sdlc/research/2346.md` (BR-1..BR-4, TD-1), `.sdlc/acceptance/2346.md`. Lane: small.

## Files
- `skills/sigma-loop/scripts/red_green.py` (modify): in `_unchanged_old`, read the parametrize values from both the positional slot and the `argvalues=` keyword, through one small helper; a call carrying `*args` or `**kwargs` hides its values and reads as not literal.
- `tests/test_gate_review_fixes.py` (modify, an existing file): add tests beside `test_parametrize_values_that_are_not_one_literal_stay_unknown`.
- `CHANGELOG.md` (modify): one line under `## Unreleased`.

## Behaviour
1. `@pytest.mark.parametrize('v', argvalues=[1, 2])` in an unchanged file: node judged old (literal values, as for the positional form).
2. `@pytest.mark.parametrize('v', argvalues=make())` or `argvalues=CASES` bound to a call or import: judged unknown, so it owes a red.
3. `@pytest.mark.parametrize(argnames='v', argvalues=load())`: unknown.
4. A call with `**opts` or `*args`: unknown.
5. Positional behaviour is unchanged.

## Tasks
1. Write the failing tests in `tests/test_gate_review_fixes.py`; run them and watch the keyword-call cases fail (they read `old`).
2. Add `_parametrize_values(dec)` in `red_green.py` and use it in `_unchanged_old`; run the tests green.
3. Changelog line.

## Definition of done
- `python -m pytest tests/test_gate_review_fixes.py tests/test_red_gates_2333.py tests/test_red_new_vs_existing_2313.py tests/test_red_green.py -q` is green.
- Reverting the red_green.py change turns the new keyword tests red, and only them.

## Tests
- `tests/test_gate_review_fixes.py::test_a_keyword_argvalues_that_is_not_one_literal_stays_unknown`
- `tests/test_gate_review_fixes.py::test_a_literal_keyword_argvalues_is_judged_like_the_positional_form`
- `tests/test_gate_review_fixes.py::test_a_starred_parametrize_call_stays_unknown`

## Test map
- AC-1: `tests/test_gate_review_fixes.py::test_a_literal_keyword_argvalues_is_judged_like_the_positional_form`
- AC-2: `tests/test_gate_review_fixes.py::test_a_keyword_argvalues_that_is_not_one_literal_stays_unknown`
- AC-3: `tests/test_gate_review_fixes.py::test_a_starred_parametrize_call_stays_unknown`

## Reuse
- RU-1: reuse the `judge` / `SAME` helpers of `tests/test_gate_review_fixes.py:16,250`.

## Risks
- A decorator like `parametrize(*a)` was already unknown (Starred fails `literal_eval`); the helper keeps that.
- The tests are added to an existing file: the judge must call the three added test names new (names unbound on the base) while every existing test in the file stays held to green.
