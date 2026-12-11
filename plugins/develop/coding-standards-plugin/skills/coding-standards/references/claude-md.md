# Rule: keep CLAUDE.md light

The full text of CLAUDE.md is loaded into context every session. Each added line permanently grows the input of every task and dilutes the instructions. Its line count is a cost, not an asset.
Keep in CLAUDE.md itself only what cannot be inferred by reading the repository and is needed every time.

## Targets

| Measure | Target | When exceeded |
| --- | --- | --- |
| Lines in CLAUDE.md itself | 100 or fewer | Move content to another file |
| Tokens in CLAUDE.md itself | 2,000 or fewer | Same |
| Lines in one section | 15 or fewer | Turn it into a pointer |
| Total of always-loaded `@import` targets | 1,000 tokens or fewer | Change to conditional references |

When a target is exceeded, move content out right away. Only CLAUDE.md itself is always loaded; limit `@import` to what is needed every time. Everything else becomes a conditional pointer giving the path and "when to read".

## Sorting table

| Kind of content | Where it goes |
| --- | --- |
| Naming, formatting, import order | lint / formatter config |
| Type strictness, null safety | tsconfig / mypy config |
| Tests passing, coverage, successful build | CI job + branch protection |
| Formatting and secret scanning before commit | pre-commit hook |
| Enforced procedures such as "always do X before editing" | Claude Code hooks (PreToolUse / PostToolUse) |
| Banning specific commands (`rm -rf`, connecting to production) | deny in hooks + 1 line in CLAUDE.md |
| Routine workflows (release, PR creation steps) | skill / subagent definition |
| Architecture details, design philosophy | `docs/architecture.md` |
| Domain knowledge, business terms | `docs/domain.md` |
| Detailed rules read only in certain cases | `.claude/rules/` |
| API specs, schemas | The original (OpenAPI / schema definitions) |
| Full directory listings, dependency lists | Do not write (readable from the code) |
| History of past bug fixes | Do not write (git history) |
| General coding practice | Do not write (the model already knows it) |
| One-off work notes, debugging records | Do not write (instructions within the session, or an Issue) |
| Non-obvious constraints, agreements with external systems, options not taken and why | CLAUDE.md itself |
| Guards on dangerous operations, frequently used real commands (test, start, deploy) | CLAUDE.md itself |
| "When to read" for detail files | CLAUDE.md itself (1-line pointer) |

What can be enforced mechanically should become a mechanism, not a prose request. If Claude keeps making the same mistake, what is missing is enforcement, not instructions: do not add prose; put it in hooks or lint.

The shape of lines kept in CLAUDE.md itself (illustrative). One item per line, stated as fact, with when to read it and why.

```md
## Design
- Layer structure and directory responsibilities: before implementing across layers, @docs/architecture.md
- Only when touching payments: `docs/payments.md` (breaking consistency with the payment provider causes refunds)
- `src/domain/` does not import `src/infra/`. Violations are caught by `pnpm lint:deps`
```

## When adding

Before adding a line, check whether it can go in lint / hooks / another file, and add it only when it cannot go anywhere else. At the same time, delete existing lines that have gone stale.

## Auditing an existing CLAUDE.md

Do this about once a quarter. Measure `wc -l CLAUDE.md` and an approximate token count (for Japanese text, roughly characters ÷ 1.5), and sort the items one by one (breaking mixed paragraphs apart) into the following four groups. When in doubt, choose anything other than "keep".

| Group | Action |
| --- | --- |
| Can be mechanized | Implement the config and rules first, confirm they work, then delete the lines. Do not delete first |
| Move to another file | Move to `docs/` or `.claude/rules/` and leave a 1-line pointer |
| Readable from the code | Delete |
| Keep | Rewrite as one item per line |

When done, measure again to confirm the targets are met, then run 2 or 3 real tasks and watch for failures caused by what was removed. If a failure appears, before putting it back into CLAUDE.md, consider whether hooks / lint / a skill can handle it.
