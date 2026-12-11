---
name: versioning
description: |
  A skill that sets how to number versions. It lays down: do not stamp a number on anything unreleased,
  one release = one version, major / minor / patch is decided by changes to the public interface,
  and the source of truth lives in one place. Differences per distribution form are split into references/.
  Trigger words: version, bump the version, update the version, semver,
  semantic versioning, release, breaking change, bump, tag, changelog,
  plugin.json, package.json, Cargo.toml, pyproject.toml
  Japanese trigger words: バージョン, バージョンを上げる, バージョン更新, セマンティックバージョニング, リリース, 破壊的変更, タグ
---

# versioning

A version is the unit of distribution. Do not stamp a number on anything that has not been distributed to anyone.

The specifics per distribution form (where the source of truth is, what counts as a release, automatic checks) are in `references/`. Read the file for the relevant form just before changing the number.

| When to read | Reference |
| --- | --- |
| When working on a Claude Code plugin | `references/claude-plugin.md` |

## What a release is

| Distribution form | When it counts as released |
| --- | --- |
| Claude Code plugin | Merge into the distribution branch (main) |
| Library / package | Publishing to the registry (not when the tag is pushed) |
| App / service | Deploying to production |
| Internal templates / shared documents | Publishing to where they are shared |

Do not move the version until it is released. Even if something unreleased is completely rewritten in review, the first number it ships with does not change.

## Decision flow

Go from the top and decide at the first match. Amount of work and number of changed lines are not criteria.

- [ ] Is it already released? No → do not bump. Stop here
- [ ] Does the public interface change? No → do not bump (patch if it fixes behavior)
- [ ] Will existing users be unable to use it without changes on their side? Yes → major
- [ ] Is it only additions, with existing usage still working? Yes → minor
- [ ] Is it fixing a mistake? Yes → patch

## What the public interface is

The surface you promised users they may depend on. When it changes, the number moves.

| Kind | Examples of public interface |
| --- | --- |
| Library | Public functions, types, kinds of exceptions, default argument values, shape of return values |
| CLI | Subcommands, arguments, flags, exit codes, stdout format |
| HTTP API | Paths, required parameters, response shape, status codes |
| Configuration | Key names, defaults, environment variable names, config file location |
| Data | DB schema, file formats, event names, message formats |
| Agent assets | Skill names, trigger words, subagent names, hook matchers |

Internal implementation, tests, comments, log wording and documentation typos are not included. Changing them does not move the version.

## 0.x and pre-releases

- `0.y.z` declares "no promises yet". Breaking changes bump `y`
- The promise of backward compatibility starts when `1.0.0` is released. Do not release `1.0.0` while you cannot promise it
- Decide the stable version number first, then attach `-rc.1` / `-beta.1`. You may skip pre-releases and go straight to stable

## One release = one version

- When one release contains several changes, take the heaviest decision
- However many changes go in before the release, the number moves only once
- Do not skip numbers. Do not go back. Do not cover a forgotten bump later with a separate number-only release

## Where the source of truth lives, and how to move it

Keep the source of truth for the version in one place (one of: manifest, tag, a single constant). Do not copy the number into the README or documentation.

There are two ways to move the number; pick one per repository and do not mix them.

| Way | Suits | Version-only commits |
| --- | --- | --- |
| Update the manifest together with the change | Forms where the manifest itself is what is distributed (Claude plugins etc.) | Do not make them. Include it in the same commit as the change that required it (a number-only commit does not show in the history what the number is for) |
| Settle it all at release time | Publishing to a registry, projects that run tags and a CHANGELOG | Allowed. The release commit is the right shape (moving it per change mass-produces numbers that were never published) |
