# Plugin versions

The rules live in `plugins/develop/coding-standards-plugin/skills/versioning/` (until that plugin is moved here, the same path in your locally installed coding-standards-plugin):
`SKILL.md` for the general rules, `references/claude-plugin.md` for plugins. They are not repeated here.

In short:

- A newly created plugin ships as `1.0.0`
- **A plugin moved from a private marketplace keeps its version.** The PR that moves it does not bump it
  - The pre-`git push` hook stops when a plugin that is not on main has a version other than `1.0.0`. For a moved plugin this is a false positive: state the reason and run the same command again
- One PR = one version. Change only `version` in `plugin.json`. Do not make a commit that only bumps the version
