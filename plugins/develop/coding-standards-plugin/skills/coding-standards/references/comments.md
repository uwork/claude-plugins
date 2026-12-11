# Rule: comments

Write only the Why in comments. Reasons for a change, its history and explanations of the diff go in the commit log and the PR body (written in code, they become lies at the next change).
Match the comment density and style of the surrounding code; when in doubt, do not write.

## Before writing, try saying it in code

| What you want to say | How to say it in code |
| --- | --- |
| What it does | Function and variable names, splitting functions |
| Meaning, unit or source of a value | Constant names, types (types with units, enums) |
| Possible states, constraints to keep | Types, data structures that represent states, validation and its error messages |
| Expected behavior, boundary conditions | Test names, tests |
| Why it was changed | Commit log, PR body |

Only what none of these can say becomes a comment.

## Decision flow

Run each comment you added through the following.

- Deleting it loses no information, or it just restates the code → delete it
- Names, types, constants, splitting functions or tests can say it → fix the code
- History of the change, explanation of the diff → move it to the commit log / PR body
- It becomes a lie when the code changes → do not write it, or rewrite it at a level of abstraction less likely to become a lie
- What remains is a Why (reason, constraint, trade-off), and you can say in one sentence why the code cannot say it → write it

A boundary example (illustrative). For a comment in the same place, delete the history, and keep the basis that someone reading only the current code could not know.

```python
# Bad: Added 2024-05-01: changed the fee calculation to the new method (old: flat 300 yen)
# Good: Below 10,000 yen the payment provider's minimum fee of 300 yen is the floor, so return a flat fee.
#       See: payment provider API spec v3 §4.2
if amount < 10_000:
    return 300
```

Docstrings are the same: do not restate the signature; write only the contract that cannot be read from it.

```python
def retry_with_backoff(func: Callable[[], T], max_attempts: int = 3) -> T:
    """Retry with exponential backoff. Meant for retrying on 429 responses; waits grow 1s, 2s, 4s. Do not use for non-idempotent operations."""
```

## Comments to keep, and their format

| Kind | How to write it |
| --- | --- |
| Why this implementation was chosen, why a natural-looking alternative was not | Write the reason |
| Docstring of a public API | Write the contract (preconditions, side effects, unintended uses), not a restatement of argument types |
| Source of a non-obvious algorithm | Name the paper, book or URL |
| Performance compromise | Add a measurement or a reason, like "the straightforward implementation is O(n^2) for N items" |
| Workaround | Start with `WORKAROUND:` and give the cause, scope of impact, tracking Issue URL and the condition for removing it, together |
| TODO | Use the form `TODO(owner): reason and condition`. Do not write a TODO without an owner and a reason |
| Constraints or magic numbers from external systems, laws or specs | Give the reference, such as the article number or the spec's section number |

```ts
// WORKAROUND: Safari 17 ignores IntersectionObserver's rootMargin.
// Fixed in Safari 18; remove once the supported browsers are raised.
// https://github.com/example/repo/issues/1234
const fallbackMargin = isSafari17() ? 0 : rootMargin;

// TODO(alice): Remove references to the old table once the batch migration is done. Migration is planned to finish in 2026Q1.
```

## Existing comments

- Do not delete comments in existing code unless you are actually changing that line. If you find a comment that has clearly become a lie, ask the user whether to delete or fix it.
- Among comments added on this branch, before deleting one that states a rule of a dependency, platform or protocol, check the basis in documentation or the source. If you cannot confirm it, keep it and report it as "needs checking".

## Automatic detection (PreToolUse hook, the final safety net just before `gh pr create`)

Just before `gh pr create`, `hooks/check_pr_diff.py` checks the added lines of the whole diff going into the PR (`origin/main...HEAD`; `origin/master` if `origin/main` does not exist). It does not fire on `git push`.
The hook only detects; it does not decide. The agent decides whether to delete or keep. The hook staying silent does not prove the comments are appropriate.

### Detection rules

| Rule | What it checks | Threshold |
| --- | --- | --- |
| Density | Added comment lines ÷ (comment lines + code lines) | 3 lines or more and over 20% |
| Run | How many full-line comments in a row | 4 lines or more |
| Trailing | Number of trailing comments | 3 or more |
| Docstring | Lines in one docstring | More than 8 |
| Change-history comment | "changed here", "old code", "added 2024-05-01" and the like | Pattern match |
| Commented-out code | The comment body looks like code | Pattern match |
| Divider banner | A line that is only 8 or more `=` `-` `*` and the like | Pattern match |
| TODO without owner | `TODO:` `FIXME:` `XXX` `HACK` etc. (`TODO(owner):` is not flagged) | Pattern match |

The source of truth for each rule is the constants and regular expressions at the top of `hooks/check_pr_diff.py`; the list above is representative. There is no way to loosen the thresholds with settings or environment variables (→ `escape-hatches.md`).

### Not detected

- Lint and type-checker control comments such as `eslint-disable` / `noqa` / `type:` / `@ts-`, and the lines that follow them
- Lines in the formats from the table above, such as `WORKAROUND:` / `TODO(owner):` / `NOTE(owner)`
- The header block at the top of a file (shebang, license, usage) — excluded from density and run
- Paths such as `node_modules` / `dist` / `vendor` / `generated`, and non-code extensions

Files that contain real examples of anti-patterns, such as test fixtures or sample code explaining a rule, are caught by detection. Do not add a path exclusion or delete the examples; keep them under (b), stating that they are "real examples of an anti-pattern".

### What the agent does when something is detected

`gh pr create` is stopped with `deny`. Run each finding through the decision flow and choose one of the following.

- **(a) Fix it** — delete it, or rewrite it as a Why. The default
- **(b) Leave it** — when it is a false positive, or matches a kind in "Comments to keep, and their format". Write the kind or the reason in your reply to the user, then run the same `gh pr create` again without changing the commits. The hook records the commit it stopped inside `.git`, and does not block a second run on the same commits

Include which you chose and why in your reply to the user. Do not rerun without stating a reason. Detection is mechanical and has false positives; in that case, give the reason under (b).
