# CLAUDE.md

Reply to the user in Japanese.

This repository is **public**. Anything written here (files, commit messages, PR titles, bodies and comments) can be read by anyone.

- Write everything that goes into the repository in English: README, SKILL.md and other skill files, code comments, commit messages, PR titles and bodies. When moving a plugin written in Japanese, translate it as part of the move
- Do not write names that identify a company, a person or a private repository, and do not take examples from real work. Make examples up
- Publishing steps and checks: `.claude/rules/publishing.md`. Versions: `.claude/rules/plugin-versioning.md`. Where plugins go: `.claude/rules/plugin-categories.md`
- After a change, run `python3 scripts/check_public.py` and the tests of the plugins you touched (`plugins/**/test_*.py`)
