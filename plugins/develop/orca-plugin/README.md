# orca-plugin

A plugin with practices for running Claude Code on Orca.

Orca has `~/.orca/` and `ORCA_*` environment variables, and opens agent panes on remote worktrees through a relay.
This plugin defines how a chief starts and directs workers (`orca-chief`).

## What it provides

### Skill: `orca-chief`

A skill for running the chief-directs-workers setup on Orca's standard `orca orchestration`.
Command syntax is defined by the `orchestration` skill that ships with Orca; this skill defines only the following.

- The chief does not implement. It sticks to deciding, splitting the work, the plan, starting workers, verification, reporting and merging (autonomous by default: it merges when the conditions are met, and asks for approval first when the user has stopped it). File changes, tests, commits and creating PRs go to workers, however small the change
- Before starting workers, it shows the user the plan, not as a table but as headings (will do, will not do, safety) and bullets (a notice; it waits for a reply only when an item needs a decision). What a human checks is only "what will and will not be done"; internal steps such as the procedure, where the work happens and who verifies stay in the worker's spec and completion report. The autonomy notice ("Will proceed on my own through the PR and the merge. Say so if you want me to stop.") and outward-facing operations and secrets stay as one line each under safety
- Instructions to workers are complete on their own, including the target, constraints, the area that may be edited and evidence in the form of results of what was run. The completion report (`worker_done`) ends with two lines: `PR: <url>` (`PR: none` if there is none) and `Unresolved: <count or one sentence>` (`Unresolved: none` if there is none)
- It does not poll. After starting workers, it ends the turn and lets Orca wake it
- Workers are reused per repository where possible (a new worker per request makes the agent read the repository's files again). Follow-up requests, fixes and verification requests go to the same worker with `send`, even when it has finished (Orca makes it a follow-up Task)
- Verification does not start a worker just for verifying. It goes to the worker that implemented the change with `send`, and a `change-breaker` subagent under that worker does it (verification output does not pile up in the chief's conversation). The worker reports the findings as they are, without picking and choosing. When the change is small, no verification is requested and the report says "No verification: <reason>". The chief directs the verification and confirms the returned findings by rerunning them
- Outward-facing operations such as `git push` and creating the PR are allowed in the spec by default, and workers do them (not allowed when the user has stopped it). The chief itself does only its own operations such as merging, and exceptions the user explicitly asks for
- The chief merges, autonomously by default. When all of these are met, it goes from the PR to the merge without new approval: the user has not stopped it (no words asking to hold, no unanswered question); verification is done (when needed, no reproduced `change-breaker` finding remains; when not needed, "No verification: <reason>"); CI passed (or the PR body says there is none); the repository's conventions allow it (if there are none, it announces "No conventions" and goes ahead); there are no conflicts and the PR targets the default branch (a merge queue it cannot rule out is out of scope); and nothing from the worker is unresolved (or what is left is not about safety or a decision). Verification findings, CI failures, conflicts and re-verification are fixed by the worker with no more than a normal push and a merge commit, then judged again (it stops after 3 rounds in total). Force push, history rewrite, deleting branches and worktrees (only with the user's explicit instruction or permission), changes to production or external services, changes involving secrets, anything unverified that relates to safety, changes outside the spec, and decisions the conventions or verification cannot settle are always confirmed, even when autonomous
- `reset`, `worker-stop` and similar are done only when the user explicitly asks
- Messages to humans are written to read on their own. Names that came up earlier ("Option B", dispatch, task and gate ids, PR and issue numbers, categories, branch names, abbreviations and so on) get a few words on what they are (for example "May I go ahead with Option B (cache the build in CI)?"), and questions say what happens with each choice. This applies to the questions and choices of gates and `AskUserQuestion` too. Gate choices are 30 characters or fewer, in words that say what they are

**By default, implementation goes to workers.** Subagents are used for reading, summarizing long output and verification, not for implementation. Verification, both after `worker_done` and for verification-only requests, goes to a subagent under the implementing worker (`change-breaker`; it may run commands but does not change the target files). For both the chief and workers, subagents are used only for reading, summarizing long output and verification. The chief may rerun check commands for verification.
There is one exception: when the user explicitly says "chief, do it yourself". Workers are used when you want to hand the work to another agent,
when you want work that touches the same files in its own worktree (the chief does not create the worktree; `worker-start` does),
and when the user wants to watch the conversation. When Orca is not reachable (EPERM from `orca status` and so on),
the chief first stops and tells the user, and does not take on the implementation itself (only when the user has explicitly said "chief, do it yourself" may it do so).

**The decision is made again for each request and stated in one line.** It decides again each time a request comes in, and always when research turns into
an outward-facing operation such as a change, a merge or a deletion. Before the work, it states the result as one of these three in one line.

- Decision: hand it to a worker (to implement, or to verify)
- Decision: subagent (reading and summarizing long output only)
- Decision: myself (the user explicitly asked)

Research with long output goes to a subagent, and only the conclusion comes back. When a restriction stops an operation, it does not route around it with a worker;
it tells the user what was stopped and the command it would run.

**Working with coding-standards-plugin.** It runs the flow implement → verify → PR → follow the latest main and CI → merge, without creating issues.
Workers follow the `coding-standards` rules. After `worker_done`, only when the change meets the start conditions for verification (`references/verification.md`),
it asks the implementing worker with `send` for a verification in a context separate from the implementer, and the worker starts exactly one `change-breaker` under it (no worker just for verification). The worker does not edit the target and reports the findings as they are, without picking and choosing.
The chief confirms the returned reproduced findings by rerunning them, and sends only what needs fixing to the implementing worker with `send`, to add a failing test first and fix it. There is one verification round.
If coding-standards-plugin is not installed, it tells the user before going on.

**Progress is recorded only when needed.** Orca (`~/.orca/orchestration.db`) holds the state, so by default no issue is created.
Only when the user wants a record, the work spans several sessions or days, someone who does not use Orca will review it,
or you want it linked to a PR, the chief writes the milestones (starting a worker, `worker_done`, verification, decisions,
failures, completion) to one GitHub issue per Run. Workers do not write to it. Creating the issue and commenting at milestones are written in the plan, and the chief waits for the reply on that line.
The format and commands are in `skills/orca-chief/references/progress-issue.md`.

## Hooks

### Rule for messages to humans (`UserPromptSubmit`)

Each time a human sends a message, it adds the "messages to humans" rule above, in two sentences, to `additionalContext`.
A skill's rules fade as the conversation gets long, so it is a reminder on every prompt.

- The content is fixed JSON in `hooks/self_contained_messages.json`, returned with `cat` (timeout 5 seconds)
- If the file cannot be read, `cat` exits 1, not 2, so the human's prompt is not blocked
- It works on the prompts of every session that has orca-plugin installed (including sessions that are not the chief, and wake-ups from Orca)
- Test: `python3 plugins/develop/orca-plugin/hooks/test_self_contained_messages.py`

## Installation

```
/plugin marketplace add uwork/dev-plugins
/plugin install orca-plugin@dev-plugins
```

## Usage

```
Hand it to Codex, then verify the results and report (direct the work as the chief)
```
