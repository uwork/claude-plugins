# Rule: TDD

Implementation that comes with tests follows the TDD method proposed and popularized by t-wada (Takuto Wada).

What it follows is TDD as presented in Kent Beck, *Test-Driven Development: By Example*, and the practice that t-wada, its Japanese translator, has consistently taught in talks, live coding and articles.
The method itself is not redefined here. When unsure how to proceed, go back to the ideas of the original. What follows are arrangements specific to this environment, not part of the method.

## Running and reporting

- At each phase, actually run the test command and show the user the command you ran and its actual output, without summarizing or rewriting it. Do not report results you did not run as "should pass" or "should fail".
- For Red, confirm from the output that it fails for the expected reason before moving on to the implementation. "Test not found", "syntax error" and "failing for another reason" do not count as Red.
- If a test is green from the start, deliberately break the assert to see red, confirm the test works, then restore it.

## Do not stray from the method

- Write the test first. Do not write the implementation first and add tests afterwards.
- Do not silence a failing test with skip / commenting out / `xfail`.
- When a test fails, do not make it pass by rewriting the test's expected value instead of the implementation. If you judge the spec to be wrong, ask the user.
- If fixes based on the same assumption fail the same test twice in a row, do not start a third fix. Write the assumption in one sentence, run a check whose result would differ if it were false, and only then move on to the next fix.
- If you deliberately depart from the method, state why and get the user's approval. Do not skip things silently.

## TODO list

- Show the user the TODO list before starting the implementation.
- You may add and remove items freely during the work, as the method allows, but report what was added or removed.

## Detecting the test framework

- Detect the run command, framework, directory layout, naming conventions and language of test names from the repository's existing conventions, and match them.
- If a new test framework needs to be introduced, present the candidates and reasons and get approval before introducing it.
- If you cannot identify the run command, do not guess and run something; ask the user.

## Commits

- Split commits by Red / Green / Refactor. At minimum, make each Green committable.
- Do not change tests and product code in the same commit. The PreToolUse hook just before `gh pr create` detects this and sends it back.
- Example commit messages: `test: add tests for tax-inclusive price calculation` / `feat: implement tax-inclusive price calculation` / `refactor: extract tax rate into a constant`
- For granularity details and the hook's detection rules, see `commits.md`.
