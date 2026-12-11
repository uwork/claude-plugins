---
name: coding-standards
description: |
  A skill that standardizes how coding agents behave. Applies to any work that writes code, fixes code or adds tests.
  It provides five rules: (1) do not over-comment (reasons for a change go in the commit log; judged by prompt day to day, with a final hook check just before `gh pr create`),
  (2) keep CLAUDE.md light (split it, move things to rules, do not write what can be enforced mechanically),
  (3) write tests following the TDD method of t-wada (Takuto Wada), (4) keep commits to one intent per commit (same as above, final hook check just before `gh pr create`),
  (5) do not add needless options and fallbacks (prompt only, no mechanical detection).
  Trigger words: implement, adversarial verification, try to break, add a feature, fix a bug, refactor, write tests, TDD, comments, CLAUDE.md, slim down, commit, split commits, option, flag, fallback, environment variable, coding standards, feature flag
  Japanese trigger words: 実装して, 敵対的検証, 壊しにかかって, 機能追加, バグ修正, リファクタ, テストを書いて, コメント, 軽量化, コミット, コミット分割, オプション, フラグ, フォールバック, 環境変数
---

# coding-standards

Apply the following five rules to work that changes code. The full text is in `references/`; read the file just before entering the situation it covers.

| Reference | When to read |
| --- | --- |
| `references/tdd.md` | Just before writing a test / just before writing the implementation |
| `references/comments.md` | Just before submitting finished code / when a hook reports a finding |
| `references/escape-hatches.md` | Just before writing settings, options or exception handling |
| `references/commits.md` | Just before committing / when a hook reports a finding |
| `references/verification.md` | Right after all tests turn green (only when the start conditions apply; adversarial verification) |
| `references/claude-md.md` | When adding to or changing CLAUDE.md, documentation or conventions |

## The five rules (summary)

1. **Comments** — Say in code what names, types, constants and tests can say, and leave only the Why in comments. What changed and why goes in the commit log and the PR body.
2. **CLAUDE.md** — Its full text is loaded into context every session, so its line count is a cost. Do not write what lint / formatter / type checks / CI / hooks can enforce; turn it into a mechanism instead. Move details to `docs/` or `.claude/rules/` and leave only a "when to read" pointer. Aim for 100 lines / 2,000 tokens or less.
3. **TDD** — Implementation that comes with tests follows the TDD method of t-wada (Takuto Wada). Write the test first, actually run the test command at each stage, and show its output.
4. **Commit granularity** — Put only one intent in a commit. Tests and product code, behavior changes and refactoring, feature changes and dependency updates go in separate commits.
5. **Options and fallbacks** — Before adding choices, decide the one correct behavior, and fail when it should fail. If you keep one, write three things: the reason, the removal condition and how it is observed.

For comments and commit granularity, a bundled PreToolUse hook checks the whole PR (diff and all commits) at once just before `gh pr create` (it does not fire on `git push`). CLAUDE.md and options/fallbacks have no mechanical detection; your own judgment is all there is.

## How to proceed

- Implement with TDD (`references/tdd.md`).
- Each time you finish writing, run every comment you added through the decision flow in `references/comments.md`, and every option, exception handler and default you added through the one in `references/escape-hatches.md`. Do not wait for the hook to detect them.
- When all tests are green, check the start conditions in `references/verification.md`, and only when they apply, start one `change-breaker`. Keep only findings reproduced by running them, and fix each by first adding a failing test. When they do not apply, do not start it, and write "No verification: <reason>" in the report.
- When you want an independent look at rule compliance and out-of-scope changes, you may start `standards-reviewer` after the implementation is done (optional). It does not rewrite code, so apply its findings yourself.
- Split commits according to `references/commits.md`. Read `references/claude-md.md` only when documentation needs to be added, and use its sorting table to decide where it goes.
- In the completion report, include the command that ran the whole test suite and its output. If you started adversarial verification, also include how many findings you kept, how many you dropped, and any findings you could not fix (command and output). Write "unverified" for checks you could not run.
- If the hook stops `gh pr create`, choose either (a) fix it, or (b) write the reason in your reply to the user, then run the same command again without changing the commits (a second run on the same commits is not blocked). Tell the user which you chose and why.

## Related skills

Responding to review comments is handled by `pr-review-triage`. Follow it for classifying comments, approval and replies, and apply this skill's rules as they are to the code written in response.

## When not to apply this skill

Fixing a typo, changing a single setting, small documentation fixes, and investigation that changes no code.
These may be done on their own, but the comment rule always applies.
