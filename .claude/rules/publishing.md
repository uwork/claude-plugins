# Publishing rules

This repository is public. What is published cannot be taken back (even after deletion, someone may have a copy).

## Adding a plugin

- To move a plugin developed in a private repository, use the move script kept in that repository. Do not copy by hand
  - Move only the current files. Do not bring the git history
  - The script checks the files against a list of private names (internal repository and project names) before writing them out. That list is not kept here, since it is itself a set of private names
- Translate the plugin into English as part of the move (see `CLAUDE.md`)
  - Japanese stays only where it is data: patterns and test inputs that read Japanese text people or tools write, Japanese trigger words in skill descriptions, the Japanese display strings of a plugin that shows Japanese to Japanese users (with the tests that check them), and Japanese values such a plugin keeps as internal codes or in storage for compatibility (translated when shown)
- Make up examples and test data. Do not take them from real conversations, PRs or projects
- For a plugin based on someone else's work, add an "Attribution" section to its README and put the original copyright notice in NOTICE
- Before every push, and before writing or editing a PR's title, body or comments, check the commit messages, commit authors, the diff, every tracked file and the PR text for private repository names, confidential information, real people's names, email addresses outside example domains, home directory paths and secrets. Use the list of private names kept in the private repository together with gitleaks, and report the result to the user each time
- Before opening a PR, run Claude's review locally (`standards-reviewer` and `change-breaker` from `coding-standards-plugin`). CI does not call Claude
  - Until `coding-standards-plugin` is moved here, use your locally installed copy

## What CI checks (`.github/workflows/check.yml`)

Only checks that can be decided mechanically.

| Check | What it covers |
| --- | --- |
| `scripts/check_public.py` | Things that must not be published, and mismatches in the marketplace layout. See the script and its test names for the list |
| gitleaks | Secrets, in every commit of the PR |
| `claude plugin validate` | The format of the marketplace and of each plugin |
| `claude plugin test` | The tests of each plugin that has `*.test.ts` or `*.test.tsx` files (mods) |
| `plugins/**/test_*.py` | Each plugin's tests |

## Merging

- A PR that publishes a plugin **for the first time** is merged only after the user approves it
- Other PRs are squash-merged once CI passes and the local review is done
- Ask the user each time before a force push, a history rewrite or a branch deletion
