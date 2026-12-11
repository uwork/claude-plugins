# Versioning Claude Code plugins

Arrangements specific to this distribution form, on top of the general rules in `versioning`.

## What counts as a release

A merge into the distribution branch (main) is a release. The marketplace distributes main,
so a plugin that is not on main has not been distributed to anyone.

```bash
git fetch origin main
git cat-file -e origin/main:plugins/<category>/<plugin-name>/.claude-plugin/plugin.json 2>/dev/null \
  && echo "released -> bump" || echo "unreleased -> do not bump"
```

A PR that adds a new plugin stays at `1.0.0`, however many times it is rewritten in response to review comments.

## Where the source of truth lives

Only `version` in `plugins/<category>/<plugin-name>/.claude-plugin/plugin.json`.

The root `.claude-plugin/marketplace.json` holds only `name` / `source` / `description`.
Do not touch it for the version (update it only when the description changes).

## How to move it

Update the manifest together with the change. Do not make version-only commits.
For a change split over several commits, take the heaviest decision and include it in the last commit.

## Concrete major / minor / patch

### major — existing usage breaks

- Changing or removing a skill's `name`
- Removing trigger words from `description` (it can no longer be called)
- Changing or removing a subagent's `name`
- Removing a hook, narrowing a `matcher`
- Removing a published setting (environment variable, argument, approval marker, command syntax)
- Changes that require users to fix their own config files or data

### minor — backward-compatible additions

- Adding a skill, subagent or hook
- Adding a rule or detection rule
- Adding trigger words
- Stricter detection (what used to pass is now stopped). Compatibility does not break, but it affects users' work,
  so state the change in the PR body

### patch — fixing mistakes

- Fixing false positives and missed detections
- Fixing mistakes in documentation
- Threshold changes that correct a wrong value (those that change the policy are minor)

## Automatic check (`hooks/check_plugin_version.py`)

Just before a command containing `git push`, it checks this branch's own changes (from the merge-base of
`origin/main` (or `origin/master` if absent) and HEAD, up to HEAD). Even if main is merged in,
the changes of other PRs brought in are not in range. When the target ref is missing and the merge-base
cannot be determined, it stops instead of skipping the check (and suggests `git fetch origin main`).

| Detection | Basis |
| --- | --- |
| Unreleased but not `1.0.0` | `plugin.json` does not exist on `origin/main` |
| User-visible files changed but the version was left as is | Matches the version on `origin/main` (tests and README excluded) |
| The version changed more than once in one push | Two or more commits in range changed the version |
| A commit that changes only the version | That commit's change is only the version line in `plugin.json` |
| The version went down | Numeric comparison with the value on `origin/main` |
| Not in `MAJOR.MINOR.PATCH` form | Format check |
| `marketplace.json` has a version | A key not in the schema |

It has no off switch and no thresholds.

When something is detected, `git push` is stopped with `deny`. Run each finding through the decision flow and this document, and choose either (a) fix it (set the version to the right value, fold version-only commits in; the default) or (b) leave it.

"User-visible files changed but the version was left as is" is an approximation, and changes that do not change behavior also land here ("does this change behavior?" cannot be decided mechanically).
If you judge it a false positive, under (b) write the reason in your reply to the user, then run the same `git push` again without changing the commits.
The hook records the commit it stopped inside `.git`, and does not block a second run on the same commits. Do not rerun without stating a reason.

This check is only for Claude Code plugins (npm / cargo / pypi and others differ in where the source of truth is and what a release is).
