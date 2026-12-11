# Rule: commit granularity

Put only one intent in a commit. A commit is not a break in the work; it is the unit of review and revert.

## What to separate

| Do not mix | Why |
| --- | --- |
| Tests and product code | Red and Green go in separate commits. The history keeps evidence that the test was written first |
| Behavior changes and refactoring | You want to revert only one of them. Mixed, they cannot be separated |
| Feature changes and formatting/renames | The diff fills with noise and review becomes effectively impossible |
| Feature changes and dependency updates (lockfile) | Commit dependency updates on their own. They roll back as a different unit |
| Feature changes and config/CI changes | When something breaks, you cannot tell which caused it |
| Changes across several modules or layers | Make only the change to the shared interface a commit of its own, first |

## Size of one commit

- One intent (one TODO item, one bug, one refactor), and reverting only that commit does not roll back any other intent
- A reviewer can read the diff in one go (guide: 10 files / 400 lines or less)
- Tests pass at every commit (a Red commit is the intended exception)

## Messages

- The first line is `<type>: <what was done>`. The type is one of `feat` / `fix` / `refactor` / `test` / `docs` / `chore` / `perf` / `build` / `ci`, and only one per commit.
- A subject with joining words such as "and" (the hook detects "and" and the Japanese equivalents), several types in a row, or a growing bullet list are each a signal to split the commit.
- In the body, write why it was changed. Reasons for a change that you felt like writing in a code comment go here too (→ `comments.md`).

## How to split

Commit per intent as you go. A commit that has grown with mixed intents is redone per intent (`git add -p` when they are mixed within one file).
Do not rewrite commits that others have already pulled just to tidy the history.

## Automatic detection (PreToolUse hook, the final safety net just before `gh pr create`)

Just before `gh pr create`, `hooks/check_pr_diff.py` checks each commit in the PR (`origin/main..HEAD`; `origin/master` if `origin/main` does not exist; merge commits excluded) one by one. It does not fire on `git commit` or `git push`.
The hook only detects; it does not decide. The agent decides whether to split or leave as is.

| Rule | Threshold |
| --- | --- |
| Number of files | More than 10 |
| Changed lines (added + deleted) | More than 400 |
| Mixed kinds (production/test/docs/config/CI) | 3 kinds or more |
| Tests and product code in the same commit | Always detected |
| Number of modules spanned | 3 or more |
| Several types in the message / joining words in the subject / too many bullets | Pattern match / 4 items or more |

Generated files (lockfiles, `dist/`, snapshots, etc.) are excluded from the counts. The source of truth for thresholds is the constants at the top of `hooks/check_pr_diff.py`; there is no way to loosen them with settings or environment variables (→ `escape-hatches.md`).

### What the agent does when something is detected

`gh pr create` is stopped with `permissionDecision: deny`, and the reason is returned to the agent. Choose one of the following.

- **(a) Fix it** — redo the commit per intent. The default
- **(b) Leave it** — only when there is a legitimate reason it cannot be split. Write the reason in your reply to the user, then run the same `gh pr create` again without changing the commits (a second run on the same commits is not blocked).
  Examples of legitimate reasons: a mechanical bulk rename, a bulk update of generated output, an initial import, one intent that inherently spans many files (such as a shared interface change). Effort is not a reason

Include which you chose and why in your reply to the user. Do not rerun without stating a reason.
