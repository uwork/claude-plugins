# claude-plugins

A plugin marketplace for Claude Code.

## Add the marketplace

```
/plugin marketplace add uwork/claude-plugins
```

## Install a plugin

```
/plugin install <plugin-name>@dev-plugins
```

## Plugins

| Plugin | What it does |
| --- | --- |
| [coding-standards-plugin](./plugins/develop/coding-standards-plugin) | Rules for coding agents (comments, CLAUDE.md, TDD, commit granularity, no needless fallbacks), PR review triage, versioning, and adversarial verification, with hooks that check PR diffs, PR comment posts and plugin versions |

A plugin with hooks runs them in every repository once installed. Each plugin's README has a hooks section that says what they block.

## Repository layout

```
.claude-plugin/marketplace.json   # the published plugins
plugins/<category>/<plugin-name>/
  .claude-plugin/plugin.json      # name, description, version
  skills/<skill-name>/SKILL.md
scripts/check_public.py           # checks that the content is safe to publish (also runs in CI)
```

## License

[MIT](./LICENSE). A plugin based on someone else's work has an "Attribution" section in its README and keeps the original copyright notice in its NOTICE file.
