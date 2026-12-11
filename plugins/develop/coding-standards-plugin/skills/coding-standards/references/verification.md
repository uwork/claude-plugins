# Adversarial verification (light version)

Whoever implemented a change has trouble seeing its holes. Even when tests are green, they may not hit the holes.
Have one agent in a separate context try to break the change, and keep **only defects reproduced by running them**.

To keep the cost down, there is one adversary, one round, and it starts only when the conditions are met.
Style, naming and structure are not handled here (that is `standards-reviewer`'s area).

## Start conditions

After all tests are green, do this only when one of the following applies.

- A behavior-changing change whose diff is, as a guide, 100 lines or more, or 3 files or more
- It touches input validation, permissions, persistence, external calls or concurrency
- A bug fix (to check that the reproduction really hits the cause)

If none applies, do not do it. Typos, a single setting, documentation, and small refactors covered by existing tests are out of scope.
When you do not do it, write one line in the report: "No verification: <reason>".

## Steps

1. **Start**: start exactly one with the `Agent` tool, `subagent_type: coding-standards-plugin:change-breaker` (not in parallel; do not create a worktree).
   In the prompt, give the base branch, the intent of the change (1 or 2 sentences) and the test command. Do not write how the implementation went or how confident you are.
2. **Receive**: at most 3 findings, each with "title, command run, actual output, output the intent requires". Do not accept findings that were not run.
3. **Reproduce again**: run each finding's command yourself once. Keep it if the output shows a failure and that failure breaks the intent. Drop those that do not reproduce and those outside the intent.
4. **Fix**: for each finding kept, first add it as a failing test (Red in `tdd.md`), confirm it fails for the expected reason, then fix it.
5. **Close**: do not start the adversary again. Rerun all tests and the commands of the findings you kept yourself, and confirm they are green and resolved.

## What to write in the report

- Whether you started it or not (if not, why)
- How many findings you kept and how many you dropped (one line per reason for dropping)
- For reproduced findings you could not fix, write the command and output as they are. Do not drop them silently
- For a bug fix, run the same command that reproduced the bug before the fix again after the fix, and write both outputs as they are. Unit tests passing alone do not prove the bug is gone. If you could not write a reproduction, write the check you ran instead and why
- For checks you could not run, write "unverified" and the reason, not a pass
