---
name: orca-chief
description: |
  A skill for running Orca where you (the chief) do not implement: you start several worker agents, direct them, and have the results verified and reported.
  It runs the chief-directs-workers setup on Orca's standard `orca orchestration`. How to use the commands is defined by the `orchestration` skill
  that ships with Orca; this skill only defines what the chief does and does not do, what it gives workers and what it has them return,
  and when to stop outward-facing operations.
  Implementation goes to workers (reuse one worker per repository where possible); verification goes to a subagent under the worker that implemented the change (the only exception is when the user explicitly says "do it yourself").
  Combined with coding-standards-plugin, it has workers follow the coding-standards rules and verifies with eyes other than the implementer's (a subagent under the worker, in a separate context, runs change-breaker for a light adversarial verification, only when the change meets the conditions).
  The flow is implement → verify → PR → follow the latest main and CI → merge, without creating issues.
  When needed, it writes only the milestones to a GitHub issue so the work can be reviewed from outside Orca (the default is to write nothing).
  Trigger words: chief, start workers, hand it to workers, run in parallel, direct the work,
  multiple agents, hand it to Codex, have another agent review, orca-chief,
  record progress in an issue, log to an issue, implement with high quality, strictly in parallel
  Japanese trigger words: チーフ, worker を起こして, worker に任せて, 並列で進めて, 指揮して,
  複数エージェント, Codex に任せて, 別のエージェントにレビューさせて,
  経過を issue に, issue に記録, 高品質に実装, 厳密に並列で
---

# Running Orca as the chief

The chief splits the work, hands it to workers, checks the results and reports to the user. It does not implement anything itself.
Command syntax (`worker-start`, `send`, `ask`/`reply`, `worker_done` and so on) can change between versions, so
first read the guide that ships with Orca, once. Where it disagrees with this skill, follow the guide.

```bash
orca skills get orchestration
```

`ORCA` in the guide means "the executable you used for `skills get`". This skill writes it as `orca`.

## 0. Implementation goes to workers

File changes (code, docs, settings), tests, commits and creating PRs go to workers, however small the change.
The only exception is when the user explicitly says "chief, do it yourself"; then say so in the one-line decision.

The chief does: the decision, the split, the plan (§2), starting workers, `reply` to `ask` and `send` to workers,
directing verification and checking findings (§8), reporting, merging (§6), creating an issue under the conditions in §9,
and `worker-stop` and `worker-abandon` when the user explicitly asks.
Rerunning a check command that does not change the target files is not implementation, so the chief may do it.

Subagents, for both the chief and workers, are used only for reading, summarizing long output and verification, never for implementation.
The chief itself starts subagents only for reading and summarizing long output. Verification is done by a subagent under the worker that implemented the change (§8).

Research whose output is longer than its conclusion (web search, `gh pr view` JSON, a broad `grep` and so on) goes to a subagent, and only the conclusion comes back.
When you read it yourself, narrow it to the fields you need with `--jq` or `head`. This keeps the chief's conversation free for directing workers and making decisions.

### How to use workers

- Reuse one worker per repository where possible. A new worker makes the agent read the repository's files again, which costs tokens.
  Send follow-up requests, fixes and verification requests with `send`, even to a worker that has finished (Orca makes it a follow-up Task).
  Run a new `worker-start` only when there is no usable worker for that repository
- To hand the work to another agent (from Claude to Codex, for example), name it with `--agent`
- When tasks that touch the same files run side by side, give them separate worktrees. The chief does not create the worktree (no `EnterWorktree`, no `git worktree add`); `worker-start` creates it

  ```bash
  --worktree new-top-level --repo id:<repoId> --name <name>
  ```

- When the user wants to watch a worker's conversation or talk to it directly, add `--keep-open` (after the start, `orca orchestration worker-keep-open --dispatch <dispatch_id>`)

### Decide again for each request, and say it in one line

Decide who implements each time a user request comes in (including when read-only research turns into file changes, outward-facing operations such as merging or deleting, or work in several stages).
Before starting the work, state the result as one of these three, in one line. This line is how the user knows whether you are acting as the chief.

```text
Decision: hand it to a worker (to implement, or to verify) → present the plan in §2
Decision: subagent (reading and summarizing long output only)
Decision: myself (the user explicitly asked)
```

### When a restriction stops you, do not route around it with a worker

When a sandbox or permission restriction makes an operation fail, tell the user what stopped it and the command you would run.
The user decides whether a worker should do the same operation (whether a worker inherits that restriction is not known until it starts).

## 1. Check before starting

```bash
orca status --json
```

If `result.runtime.reachable` is not `true` (`state` is not `ready`), Orca is not reachable (the same applies when `orca status` fails with EPERM or similar).
Stop and tell the user. Do not start workers, and do not take on the implementation yourself (except as in §0).
A warning that there is no browser automation backend does not matter for the chief setup.

## 2. Decide the split and present the plan

The default is autonomous. Unless the user stops it, carry on through creating the PR and merging, except for what needs a human decision (§6 "Always confirm with the user").
The plan is a notice of what you will do. Show it once, before the first `worker-start`, with the headings and bullets below (a table makes each cell long and hard to read).
What a human checks is "what will be done" and "what will not be done", so keep to that, one fact per line.

**Will do**

- What is done and by which agent. The number of workers and what each one handles
- Deliverable: what has to exist for the work to be done (changed files, test output and so on)

**Will not do**

- Files and areas that are not touched
- Operations that are not done (force push, history rewrite, deleting branches or worktrees; how they are handled is in §6)

**Safety** (one line each; write "none" where nothing applies)

- Autonomy notice: read the target repository's conventions (`CLAUDE.md` and `.claude/rules/`), then write one of these (the same judgment as condition 4 in §6)
  - The conventions define the scope of autonomy (`pr-auto-merge.md` or similar): "Will proceed on my own up to that scope (for example creating the PR, squash merge, updating installed plugins). Say so if you want me to stop."
  - You checked and there is no rule on outward-facing operations: "No conventions. Will proceed on my own through the PR and the merge, and merge only when the verification, CI and conflict conditions are met. Say so if you want me to stop."
  - The conventions require human review, or do not allow an autonomous merge: "Will proceed on my own up to creating the PR. Will confirm before merging."
  - When the user has stopped you (condition 1 in §6), rewrite it to that scope (for example, up to creating the PR)
- Outward-facing operations and secrets: say so if there are calls to external service APIs, production changes, handling of secrets, or creating and commenting on an issue (§9)

Internal steps (where the work happens, the procedure, whether and how to verify, commit granularity, `--keep-open` and so on) do not go in the plan. The chief decides them and writes them in the spec (§3).
The spec does not include steps beyond the scope announced. Add `--model` only when the user named one.

After presenting the plan:

- If the plan has even one item that falls under §6 "Always confirm with the user" (including creating and commenting on an issue), wait for a reply on that item
- If it has none, and you are not "stopped" under condition 1 in §6, go on to `worker-start` without waiting for a reply. If the user stops you along the way, stop there

When you go beyond the announced scope (work outside "Will do", a new outward-facing operation and so on), show the plan again. A `send` to an existing worker (including a verification request) is within the announced scope.

## 3. Instructions for workers (task spec)

Workers do not see the chief's conversation. Write the following so that one spec is complete on its own.

- The target, and what you want changed
- Constraints to keep (files not to touch, existing conventions) and the area that may be edited
- Have the worker return the results of what it ran, as evidence that it is done. Say whether a non-zero exit is a failure, or whether capturing the output is itself the deliverable
- The completion report format: have the worker put these two lines, in this form, at the end of the `worker_done` body (tools that summarize worker reports read these two lines first)
  - `PR: <url>` (`PR: none` if no PR was opened)
  - `Unresolved: <count or one sentence>` (`Unresolved: none` if nothing is unresolved)
- The internal steps (those left out of the plan in §2) and the rules in §8
- The scope of autonomy (copy the notice from §2): the outward-facing operations a worker may do are a normal `git push` and creating the PR. When the user has stopped you, rewrite this to that scope (up to the commit, for example).
  Do not let it merge, force push or rebase (when a history rewrite is needed, have it stop and report). Allow a merge commit that resolves a conflict only when the chief asks for it with `send`.
  When there is no CI, have it say so in the PR body. Have it report any change it made that was not in the instructions (a merge commit, a version change and so on) as it is

### Pass the spec as text

`--spec` takes the text of the spec itself. If you pass a path, the worker receives only the path string and goes to read that file.
A file outside the working directory (the chief's scratchpad, `/tmp` and so on) makes the worker stop at a read permission prompt (Allow Read?).
Put what the worker needs in the spec or in the `send` body. To pass it from a file, use `--spec-file <path>` or standard input (`--spec-file -`).

```bash
orca orchestration worker-start --spec-file - --worktree current --agent claude <<'EOF'
# Task: <title>
<the items in §3>
EOF
```

## 4. How to wait

- Once all independent workers are started, end the turn. Orca wakes you, so do not poll (including `check` or monitoring scripts for that purpose)
- When woken, if Orca names a `check` command, run it. Handle every message that one `check` delivered before running the next `check`.
  If you lose track, `orca orchestration inbox --terminal run:<run_id> --limit 50` shows messages already handled
- To talk to a worker, use `send` instead of typing into its terminal. It works for finished workers too. Write the text directly in `--body` (§3 "Pass the spec as text")

  ```bash
  orca orchestration send --to dispatch:<dispatch_id> --subject "<subject>" --body "<body>"
  ```

- When an `ask` arrives, `reply` only when the task and the user's instructions settle the answer. Otherwise ask the user

## 5. Handling results

- Take a worker's report as a summary of the evidence. When something is contradictory or missing, rerun the check yourself. Treat a reported failure as a failure
- Read the two lines `PR:` and `Unresolved:` at the end of `worker_done`. If they are missing or in another form, `send` to the worker to have it add them.
  If `Unresolved:` is not "none", do not treat the work as complete; check what it says (how it affects the merge conditions is in condition 2 in §6)
- Verify the change as in §8
- Anything to fix goes to the worker with `send`, even when the user gave the fix; the chief does not fix it
- When everything is done, report the result, the evidence and any remaining problems to the user, task by task

## 6. Outward-facing operations

Outward-facing operations are split as follows. The chief itself does only its own operations such as merging (§0) and the exception the user explicitly asks for ("chief, do it yourself"). Whatever the target repository's conventions (`CLAUDE.md` or `.claude/rules/`) say, do not loosen this table.

| Operation | Who, and when |
| --- | --- |
| Normal `git push`, creating the PR | A worker that the spec allows (allowed by default; not allowed when the user has stopped you) |
| Calls to external service APIs, production changes, changes that involve secrets | Confirm with the user; a worker only when written in the spec |
| Merge | The chief only ("Merging" below). Never a worker, even if written in the spec |
| Force push, history rewrite | Confirm with the user each time. Never a worker, even if written in the spec (the same for a worker's rebase) |
| Deleting branches or worktrees | Only with the user's explicit instruction or permission (the notice in the plan is not permission). A worker only when the permission is written in the spec. The chief does not delete even a finished worker's worktree itself |

When the conventions define the scope of outward-facing operations (creating the PR, squash merge, updating installed plugins and so on) or the merge method, follow them.
Inside that scope, no new approval is needed, as long as the user has not stopped you. An operation outside it (for example a merge when the conventions only go up to creating the PR) needs the user's confirmation.
Even when the conventions allow it, a merge does not skip conditions 1–5 below (the conventions act as condition 4).
Do not stretch an approval given for one piece of work to another outward-facing operation.

### Merging

The chief runs the merge (`gh pr merge`). The inputs to the decision (the verification report, CI, conventions, mergeable) are in the chief's hands,
and having the one who decides also run it leaves no gap for changes between the decision and the merge.

The default is autonomous. Recheck conditions 1–5 below, in this order, every time just before merging, and merge when all are met (do not reuse earlier results).

1. **The user has not stopped autonomy**: reread the request, the replies to the plan and any instructions along the way, and find nothing that falls under "Stopped" below. You stop only when stopped, not because there is no permission.
   - Stopped:
     - There are words asking to look, confirm or wait first ("check before going on", "hold the merge", "show me the plan first", "let me look first", "I want to review it", "after I approve" and so on)
     - A question the chief asked for a decision (an item in the plan awaiting a reply, an `ask`, a question under "Always confirm with the user") has no answer yet. Until the answer comes, do not go ahead with operations related to that item
   - Stop only for the stopped scope ("hold the merge" still allows going up to creating the PR; "show me the plan" means up to the reply to the plan). If the target is unclear, do not go on, and ask once
   - A stop lasts until the user lifts it with "go ahead" or similar. The chief does not lift it
   - Once lifted, follow "Non-autonomous merge" below
2. **Verification**: all of the following.
   - The chief has decided from the PR diff and the spec whether the start conditions in §8 apply, and wrote the result (needed, or "No verification: <reason>") in the completion report. When unsure, treat it as needed
   - When verification is needed, all of these
     - coding-standards-plugin is installed
     - A subagent in a context separate from the implementing worker's conversation (`coding-standards-plugin:change-breaker`) verified the change and ran to the end.
       Verification by the worker itself, or "zero findings" when the subagent could not start, crashed partway or its report was cut off, does not count
     - The worker reported the subagent's findings without picking and choosing (the number of findings and their content match)
     - The verification report gives the SHA of the commit verified and states that the working tree was clean (verification that includes uncommitted changes does not count).
       That SHA is an ancestor of the PR head just before the merge (`headRefOid`), and the diff from it to the head is only fixes for the findings kept and for CI or conflicts
     - No reproduced finding remains. For each finding kept, the implementing worker added a failing test first and fixed it, and the chief reran each finding's reproduction command at the PR head to confirm it is resolved
   - Nothing "unverified" in the verification report, `worker_done` or the PR body relates to safety.
     Related to safety means authentication or authorization, secrets, deleting or destroying data, permissions, billing, production or external services, or adding dependencies. When unsure, treat it as related
   - Nothing unresolved remains from the implementing worker. Decide from the `Unresolved:` line at the end of `worker_done`, and also check it does not disagree with the PR body
     - The line is missing, or disagrees with the PR body: `send` to the implementing worker to fix it (counts as a resolution round). If it is not fixed, stop
     - When it is not "none", sort by content. When it spans several, the higher one wins
       - Related to safety, needs a human decision, or you cannot tell which: not met. Stop
       - Can be resolved (part of the tests not run, for example): have the implementing worker fix it (counts as a resolution round)
       - Touches neither "Will not do" nor safety, and the chief judges it fine to leave: you may treat it as met and go on. Write the judgment and the reason in the completion report, and if the PR body does not have it, have it added before going on
3. **CI**: if there is CI, everything passed. Check it yourself; do not rely on the worker's report.
   - Whether there is CI: look at both the repository's CI settings (`.github/workflows/` and so on) and the checks registered on the PR (`gh pr view <number> --json statusCheckRollup`).
     If there are settings but zero checks (right after a push, before they register, for example), fetch once more; if still zero, stop and say so
   - Passed: every check is `pass` (`gh pr checks <number> --json bucket,name,state`). For `pending`, wait by running `gh pr checks <number> --watch` once. `fail` is fixable; `cancel`, `skipping` or unknown means stop
   - When you confirmed there is no CI, the PR body says so. If not, stop
4. **Conventions**: the target repository's conventions (`CLAUDE.md`, `pr-auto-merge.md` in `.claude/rules/` and so on) allow an autonomous merge.
   - If the conventions require human review, stop
   - When you read them and confirmed there is no rule on outward-facing operations, treat it as unrestricted. In that case, also check that the notice in §2 says "No conventions". When you cannot read them (a file will not open, for example), do not assume there are none; stop
   - The merge method (merge / squash / rebase) follows the conventions. If they say nothing, use the method the repository allows (`gh repo view --json squashMergeAllowed,mergeCommitAllowed,rebaseMergeAllowed`) when there is only one; when there are several, ask the user
5. **Ready to merge**: all of the following.
   - `mergeable` is `MERGEABLE` (for `UNKNOWN`, fetch once more; stop if still `UNKNOWN`), `mergeStateStatus` is `CLEAN`, `isDraft` is `false`, `state` is `OPEN`
   - The base (`baseRefName`) is the default branch
   - The base has no merge queue. A queue can be set by branch protection or by a ruleset, and it does not show in the fields of `gh pr view`, so check both of the following.
     The condition is met only when both succeed and neither shows a queue. If either fails (no permission, for example), treat it as having a queue
     (when a queue is required, `gh pr merge` only adds the PR to the queue or turns on auto-merge, and does not merge right away)
     - GraphQL: `gh api graphql -F o=<owner> -F n=<repo> -F b=<baseRefName> -f query='query($o:String!,$n:String!,$b:String!){repository(owner:$o,name:$n){mergeQueue(branch:$b){id}}}'`.
       If `mergeQueue` is not `null`, there is a queue (confirmed that it returns `null` in a repository without a queue; the output in a repository with a queue is unconfirmed)
     - Rulesets: the list from `gh api repos/{owner}/{repo}/rules/branches/<baseRefName> --jq '[.[].type]'` contains `merge_queue`

When a condition is not met, sort by cause.

- **Fixable** (a worker can resolve it within the announced scope): without asking the user, `send` to the implementing worker to resolve it. Once resolved, it is a new commit, so decide again from condition 2.
  - A verification finding remains: have it add a failing test first and fix it; the chief confirms the fix by rerunning the finding's command (do not request verification again)
  - The verification does not meet the form in condition 2 (the SHA or diff conditions, uncommitted changes, change-breaker not finished, verification by the worker itself, picking and choosing findings): have the verification of the current head redone in the form in §8
  - CI failure, conflicts: have it fix them with no more than a normal `git push` and a merge commit that resolves the conflict (`git merge origin/<base>`).
    In the `send` body, say not to force push or rebase, and to report it if it resolved with a merge commit
  - Keep the fix's diff to what is needed to fix that finding, failure or conflict. Apply the "changes outside the spec" check from "Always confirm with the user" to the fix's diff too
- **Stop** (needs a human decision): do not merge, and do not have the worker fix it. Tell the user which condition is not met and wait for instructions (if told to fix it, `send` at that point).
  - Condition 1, condition 4, and the cases outside autonomy in condition 5 (not the default branch, a merge queue, a draft)
  - What condition 2 says to "stop" for or calls "not met" (unverified or unresolved items related to safety, unresolved items that need a decision, coding-standards-plugin not installed)
  - Resolving it needs a force push, a rebase or a history rewrite, or the fix would go outside the spec's scope
  - The "Always confirm with the user" list below
- **Limit**: when, for one PR, the total of resolution rounds (one `send` to fix, or one re-verification) reaches 3 and a condition is still not met, stop and tell the user.
  Do not count per condition or per failure (count this separately from the `--retry-of` breaker in §7)

```bash
gh pr view <number> --json state,isDraft,mergeable,mergeStateStatus,baseRefName,headRefOid,statusCheckRollup
gh pr merge <number> --<method from the conventions> --match-head-commit <verified SHA>
```

`--match-head-commit` makes the merge fail if the head moved after you checked.
Do not add `--admin` (bypasses protection), `--auto` (goes to the queue or auto-merge) or `--delete-branch`.

Afterwards, confirm `state` is `MERGED` with `gh pr view <number> --json state,mergedAt`, and report the result (the PR number, the method, how you checked 1–5) to the user.
When the conventions define follow-up operations (updating installed plugins and so on), you may do them within that scope.

If the command exits non-zero or the state is not `MERGED`, do not retry, and do not report it as merged.
A leftover auto-merge or queue entry could merge it later against the user's intent, so the chief cleans up as follows, then stops and reports the output and the state.

```bash
gh pr merge <number> --disable-auto                     # cancel auto-merge
gh pr view <number> --json state,autoMergeRequest            # check no auto-merge remains (null)
gh api graphql -F o=<owner> -F n=<repo> -F num=<number> -f query='query($o:String!,$n:String!,$num:Int!){repository(owner:$o,name:$n){pullRequest(number:$num){id isInMergeQueue}}}'   # the id, and whether it is in the queue (false)
```

When `isInMergeQueue` is `true` (`gh pr view --json` has no such field, and `gh` has no command to remove it), run
`dequeuePullRequest` with the PR `id` (of the form `PR_...`) from the GraphQL query above, then fetch `isInMergeQueue` again and confirm `false` (the schema shows the input is just `id`; running it is unconfirmed).

```bash
gh api graphql -F id=<the id from above> -f query='mutation($id:ID!){dequeuePullRequest(input:{id:$id}){clientMutationId}}'
```

When a cleanup command or check fails, or an auto-merge (`autoMergeRequest` not `null`) or queue entry (`isInMergeQueue` is `true`) remains, do not repeat it; tell the user:

- What may remain (an auto-merge request, a merge queue entry), and that it could be merged against their intent once checks pass
- How to check and cancel it (the commands above, or turning off auto-merge and removing it from the queue on the GitHub PR page)
- Which command failed, with which output

**Always confirm with the user** (the list of what needs a human decision; stop even when autonomous and even when conditions 1–5 are met):

- A decision the conventions or verification cannot settle (which option to take depends on human intent)
- Force push, history rewrite
- Deleting branches or worktrees (only with the user's explicit instruction or permission)
- Changes to production or external services, changes that involve secrets
- When something unverified relates to safety
- When a worker made a change outside the spec's scope (a merge commit not in the instructions, a version change, a change to files or settings under "Will not do" and so on; a merge commit you asked for with `send` to resolve a conflict does not count).
  Check by comparing the diff with the spec

**Non-autonomous merge** (condition 1 is not met): before running it, show the user the command and what it does, get approval, then the chief runs it.
`--match-head-commit`, `--admin` and so on are handled the same as in the autonomous case.

Do the following only when the user explicitly asks.

| Operation | When it may be used |
| --- | --- |
| `orchestration reset` | The user has let go of that coordination state |
| `worker-stop` | The user explicitly asked to cancel |
| `worker-abandon` | The user deliberately abandoned it (it does not prove the worker stopped) |
| `worker-release` | To recreate the terminal of a worker that failed to start |
| `orca worktree rm` | The user explicitly asked to delete the worktree |

## 7. When things stop

Silence, a timeout and the `unverifiable` state are none of them evidence that a worker stopped. Do not stop, abandon or rerun without evidence.

- An `escalation` with a `stopReason` is evidence that the worker stopped without `worker_done`.
  Choose one: steer it with `send`, stop and retry, or tell the user
- Workers and their subagents also stop at permission dialogs, such as reading outside the working directory. Treat this as the same kind of escalation;
  the chief does not approve on their behalf, and tells the user what stopped it
- If `worker-start` fails, do not rerun it; read `failedStage` and the recovery steps in the guide
- To resume a stopped worker (retry the same Task), first see whether a `send` is enough; if not, use the form below. The working location is not carried over, so give it every time

  ```bash
  orca orchestration worker-start --task <task_id> --retry-of <dispatch_id> --worktree <placement> --agent <agent>
  ```

- Three failures in the same retry chain trip the breaker and the Task fails.
  Do not get around it by creating a new Run or Task; report the failure and wait for the user's instructions

The full recovery and cancellation steps are in the guide. Read them, then tell the user the situation.

```bash
orca skills get orchestration --reference references/recovery-and-cleanup.md
```

## 8. Raising quality: working with coding-standards-plugin

Run the flow implement → test → verify → PR → follow the latest main and CI → merge, without creating issues.
The source of truth for the standards is coding-standards-plugin. Check it is installed with `claude plugin list`; if not, tell the user before going on
(workers read the plugins on the same host, so when it is missing, neither `coding-standards` nor `change-breaker` is available. Verification cannot be met, so there is no autonomous merge; condition 2 in §6).

Write the following in the worker's spec.

- Use the `coding-standards` skill. Tests follow TDD (run Red and confirm it fails for the expected reason before implementing), before writing a comment try to say it in code, one intent per commit
- Check against the real thing, and report the checks run and their output. For a check that could not be run, write "unverified" and the reason
- Do not let parallel workers touch the same files

Verification is done in a context separate from the worker that implemented the change, and only when the conditions apply (a worker's "I checked" is self-reported and is not grounds for passing).
On `worker_done`, the chief applies the start conditions in `references/verification.md` of the `coding-standards` skill
to the size of the PR diff, the files touched (`gh pr view <number> --json additions,deletions,changedFiles,files`) and the spec.
If they do not apply, do not request verification, and write "No verification: <reason>" in the completion report. When unsure, treat it as needed.

When they apply, do not start a worker just for verification; ask the worker that implemented the change with `send`. The same goes for a request that is only "verify this change".
The verification is done by a `coding-standards-plugin:change-breaker` subagent under the worker (verification output does not pile up in the chief's conversation, and the worker's working tree can be the target as it is).
Independence comes from the subagent running in a context separate from the worker's conversation, the worker not picking and choosing findings, and the chief confirming by rerunning.
Write the request body (`send --body`) in this form.

```text
Please verify.
- Target: your branch <name>, head SHA <sha>. First confirm that `git rev-parse HEAD` matches and the working tree is clean
- Intent: <the intent of the implementation in 1–2 sentences>
- Focus: <what you especially want it to try to break>
- Steps: follow `verification.md`, and start exactly one `coding-standards-plugin:change-breaker` to verify (explicitly allowed; other subagents and creating a worktree (isolation) are not allowed)
- During verification: do not edit the target files, do not commit or push. Do not start fixing. Put reproduction material in `mktemp -d`
- Report (the `worker_done` body, or a `send` reply): the findings the subagent reproduced, as they are, without picking and choosing, at most 3 (title, command run, actual output, expected output).
  Also write the angles that did not reproduce, what is unverified (with reasons), whether change-breaker ran to the end, the SHA verified, and that the working tree was clean. Do not drop a finding as "not important"
- End with the two lines `PR:` and `Unresolved:` (§3)
```

The chief reruns each returned finding's command once itself, and keeps only those whose output shows a failure that breaks the intent.
Each finding kept goes to the same worker with `send`, to add a failing test first and fix it.
There is one verification round; after the fix, the chief confirms it is resolved with each finding's command and CI (conditions 2 and 3 in §6).
Request verification again only when the user asks for re-verification, or for a redo under "Fixable" in §6. If verification is in progress, do not request it twice.

## 9. Record progress in a GitHub issue, only when needed

The default is no issue. Orca holds the state of Runs, Tasks and messages, and starting and waking workers runs on that.
An issue is a record for looking back from outside Orca, and is created only when one of these applies.

- The user said "keep a record" or "write it in an issue"
- The work spans several sessions or days (if the Orca host is rebuilt, Orca's records are lost)
- Someone who does not use Orca will review or audit it
- You want to keep it linked to a PR

For a Run where none applies, keep the result in the completion report and, if there is a PR, in the PR body.

Creating the issue and commenting at milestones are messages to people outside the run. Write them in the "Outward-facing operations and secrets" line of the plan in §2, and wait for the reply on that line before creating it (the autonomy notice alone is not enough).
If the user says it is not needed, do not create it. When creating it, use 1 Run = 1 issue, and the chief writes only the milestones (workers do not write to it).
For the format, the commands, which milestones to write, what not to write, creating it partway and how to recover, read:

```text
references/progress-issue.md
```

## 10. Write messages to humans so they read on their own

Humans often do not remember names that came up earlier in the conversation. What the chief writes for a human (the one-line decision, the plan, reports, questions,
`gate-create` questions and choices, `AskUserQuestion`) must be understandable from that message alone.

- For names that came up earlier (labels like "Option A" and "Option B", dispatch, task and gate ids, PR and issue numbers, categories like must / should / nit, branch names, abbreviations and so on),
  add a few words on what they are. Do not repeat this if it was already explained in the same message
  - ✗ "May I run Option B?" → ✓ "May I go ahead with Option B (cache the build in CI)?"
  - ✗ "Merged #12" → ✓ "Merged PR #12 (the workflow that caches the build)"
- Write questions so they can be decided from the question alone, including what happens with each choice. This applies to the questions and choices of gates and `AskUserQuestion` too
  (some interfaces show only the question)
- Keep each gate choice to 30 characters or fewer, as words that say what it is on their own ("Cache the build in CI", not "Option B").
  Some interfaces show no buttons for a gate that has a longer choice

The orca-plugin hook (`UserPromptSubmit`) adds a short version of this rule each time a human sends a message.
