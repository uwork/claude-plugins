# Where plugins go

Every plugin lives in `plugins/<category>/<plugin-name>/`. The `source` in `.claude-plugin/marketplace.json` includes the category (for example `./plugins/develop/coding-standards-plugin`).

| Category | For |
| --- | --- |
| `develop` | Plugins that support development: coding standards, the Git/PR flow, running agents |

If no category fits, propose an English, kebab-case noun and confirm it with the user before creating it (not `misc` or `other`).
