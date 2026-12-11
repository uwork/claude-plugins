# coding-standards-plugin

A plugin that standardizes how coding agents behave: five rules for changing code, criteria for triaging PR review comments, versioning rules, and hooks that check some of these rules mechanically.

## What it provides

### Skill: `coding-standards`

Applies to any work that changes code. It has five rules (comments / keeping CLAUDE.md light / t-wada style TDD / one intent per commit / no escape hatches).
The main text is `skills/coding-standards/SKILL.md`; the details are split into `references/`, each with a "when to read" pointer.

### Skill: `pr-review-triage`

Criteria for triaging PR review comments (`must`/`imo`/`ask`/`nits` → `fix-now`/`answer`/`defer`/`decline`).
It enforces the order **classify → user approval → fix → approval of the draft reply → post**. Details in `skills/pr-review-triage/SKILL.md`.

### Skill: `versioning`

How to number versions. Do not stamp a number on anything unreleased, one release = one version, keep the source of truth in one place.
The rules specific to Claude Code plugins are in `skills/versioning/references/claude-plugin.md` (checked mechanically by a hook before `git push`).

### Hooks

The hooks do not leave the rules as prose requests: they detect deviations mechanically and ask the agent to decide. **None of them makes the decision.**
Whether to remove or keep, split or not, is decided by the agent each time, and the reason is shown to the user.
Once the plugin is installed:

- `check_pr_diff.py` stops `gh pr create` when the PR's diff or commits look like they break the comment rule or commit granularity.
- `check_pr_comment.py` stops posting PR comments and reviews until the user approves the post in Claude Code's confirmation prompt.
- `check_plugin_version.py` stops `git push` when a plugin's version breaks the versioning rules.

`check_pr_diff.py` and `check_plugin_version.py` let a second run on the same commit through.
`check_pr_comment.py` does not block outright: it shows Claude Code's confirmation prompt and lets the post through only when the user allows it.

| Script | Event | Details |
| --- | --- | --- |
| `check_pr_diff.py` | PreToolUse (Bash: `gh pr create` only; does not fire on `git push`) | `references/comments.md`, `references/commits.md` (a final safety net that checks the whole PR diff and all commits at once) |
| `check_pr_comment.py` | PreToolUse (Bash: posting PR comments/reviews) | `skills/pr-review-triage/SKILL.md` |
| `check_plugin_version.py` | PreToolUse (Bash: git push) | `skills/versioning/references/claude-plugin.md` |

The rules other than comments and commit granularity (keeping CLAUDE.md light, avoiding options and fallbacks)
have no mechanical detection and work through the prompts (`references/`) only.

The **source of truth for thresholds, detection rules and exclusions is the code and the references above**. The README does not copy them.
The only dependency is `python3`. There are no settings and no off switch.
Regression tests: `for t in plugins/develop/coding-standards-plugin/hooks/test_*.py; do python3 "$t"; done` (all must PASS).

### Subagents

| Name | Role |
| --- | --- |
| `standards-reviewer` | Review only (optional). Checks compliance with the rules and changes outside the scope. Does not rewrite code |
| `change-breaker` | Adversarial verification (started when conditions are met). Tries to break the change and reports at most 3 defects it reproduced by running them. Conditions and steps in `references/verification.md`. Does not rewrite code |
| `triage-judge` | Decides open questions that can be undone. Its one policy: "choose the option that keeps the implementation and spec simpler" |

## Evals

`evals/` holds a suite that uses `claude plugin eval` to compare how well the rules are met with and without the plugin.
See `evals/README.md` for the cases and what the graders count as full marks.

## Install

```
/plugin marketplace add uwork/claude-plugins
/plugin install coding-standards-plugin@dev-plugins
```

## Usage

It applies automatically when you ask for work that changes code. To call it explicitly:

```
/coding-standards
```
