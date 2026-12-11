---
name: pr-review-triage
description: |
  A skill that sets the criteria for triaging PR review comments. It classifies the comments received
  and lays down the steps from getting the user's approval of how to respond, through to fixing and replying.
  It also includes criteria for choosing badges when you are the one giving the review.
  Trigger words: review comments, review feedback, address review comments, respond to review, triage,
  PR review, reply to review, must, imo, ask, nits, address review
  Japanese trigger words: レビュー指摘, レビューコメント, 指摘対応, 指摘の対応, レビュー対応, トリアージ, PRレビュー, レビュー返信
---

# pr-review-triage

Respond to review comments in this order: classify → approval → fix → approval of the draft reply → post. Do not start fixing before the classification is approved. Do not reply before the draft reply is approved.

A PreToolUse hook (`hooks/check_pr_comment.py`) routes posting comments and reviews to a confirmation prompt. Reading (`gh pr view --comments` etc.) is not stopped. The hook does not decide, so getting approval is the agent's responsibility.

This skill covers the criteria for classifying comments and deciding how to respond; it does not cover the PR workflow itself.

## Badge vocabulary

| Badge | Meaning |
| --- | --- |
| `must` | Must be fixed |
| `imo` | Suggestion, optional |
| `ask` | Question (does not assume the premise) |
| `nits` | Trivial point |

## Triaging comments you receive

The badge (the severity the reviewer gave) and the action you take are separate axes.

### The four actions

| Action | Meaning | Reply |
| --- | --- | --- |
| `fix-now` | Fix it in this PR | What was done and the commit SHA |
| `answer` | Reply only. No code change | The answer |
| `defer` | The comment is right, but beyond this PR's scope. Split it out into an Issue | The Issue number and why this PR does not handle it |
| `decline` | Do not fix | The grounds |

### Default action per badge

| Badge | Default | When to choose otherwise |
| --- | --- | --- |
| `must` | `fix-now` | `defer` is not allowed. `decline` only when the premise is wrong, with grounds. `triage-judge` decides; human approval is obtained when posting the reply |
| `imo` | `fix-now` / `decline` depending on content | Fix it if the diff is small and within the PR's intent. `decline` if it is a different design direction |
| `ask` | `answer` | Raise to `fix-now` if answering shows a fix is needed |
| `nits` | `fix-now` (cheap, so fix it) | `defer` if out of scope, `decline` if it does not fit. Do not ignore it |
| No badge | Classify it and present it to the user | Do not let it slide as if it were `nits` |

### When to `defer`

Only after accepting that the comment is right, and only when one of the following applies. Create an Issue and give its number (a `defer` without a number is the same as ignoring it).

- It goes beyond this PR's intent (the same granularity as one intent per commit)
- It spreads to files or layers outside the review
- Fixing it needs a separate design decision
- Fixing it pushes the PR over the threshold (10 files / 400 lines), requiring a fresh review

### When to `decline`

Do not accept a reviewer's comment unconditionally. But a `decline` must give one of the following grounds. "A matter of taste" is not grounds; if you cannot give grounds, make it `fix-now`.

- The comment's premise is factually wrong (the code in question does not exist, it is already ensured elsewhere, etc.)
- It is an intentional design, and the reason is recorded in code, an ADR or the commit log
- The cost of fixing it far exceeds the benefit, and you can show that estimate

## Steps

### STEP 1. List every comment

Use `gh pr view <number> --comments` or similar to list every unaddressed comment without missing one. Read the follow-up comments in each thread too. Leave out resolved ones.

### STEP 2. Classify and present to the user

Present them in the following form, and do not start until approved. For comments you are unsure how to classify, say so explicitly; do not lean toward the lighter option.

```
① [must]  src/tax.py:42 — rounding is the opposite of the spec
   → fix-now: change to ROUND_FLOOR and add boundary tests
② [ask]   src/api.py:10 — is this early return intentional?
   → answer: intentional, because… (no code change)
③ [imo]   src/api.py:88 — would like this extracted into a Repository
   → defer: spreads to 3 files, so a separate PR. Create an Issue
④ [nits]  README.md:5 — inconsistent wording
   → fix-now
```

### STEP 2.5. Route open decisions

Items where the STEP 2 classification is split are routed by whether the decision can be undone. Do not make a human wait on decisions that can be undone.

| Group | Examples | Who decides |
| --- | --- | --- |
| **Cannot be undone** | Posting comments or reviews on a PR / Issue, merging or closing a PR, force push, rewriting the history of a public branch, creating tags or releases, notifying external services, deleting branches or Issues, applying to production, migrations | **A human**. Present the full action and get explicit approval |
| **Can be undone** | Local edits, unpushed commits, choosing how to fix, whether to accept or decline a comment, whether to add documentation, whether to widen the scope | **The `triage-judge` subagent**. The lead does not decide it itself |

Pass the items that can be undone to `triage-judge` and follow its decision. Its one policy is "choose the option that keeps the implementation and spec simpler".
The lead reports the decisions and reasons to the user. It does not ask for approval. A decision is overturned only when the user says so.
Do not pass items that cannot be undone to `triage-judge`. If one is mixed in with the items passed, `triage-judge` does not decide it and sends it back to a human.

### STEP 3. Fix

Fix according to the approved classification. The fixes themselves follow the `coding-standards` rules (`tdd.md`, `comments.md`, `commits.md` in `${CLAUDE_PLUGIN_ROOT}/skills/coding-standards/references/`).

- One commit per comment
- Do not slip unrelated improvements in while addressing comments

### STEP 4. Present the draft reply and get approval

Posting a reply cannot be undone, so do not pass it to `triage-judge`; get a human's approval.

Before posting, show the user the full text of the reply (not a summary, but the exact string to be posted). Add where it goes (PR number, thread) and why a reply is needed.

When you run the command to post, the hook shows Claude Code's confirmation prompt, and the post goes through only when the user allows it.
In runs that cannot show a confirmation prompt (such as `claude -p`), it is refused, so do not post; include the text and destination in the report.
Do not re-post a post refused at the confirmation prompt through another command or route.

### STEP 5. Report what remains

At the end, present the list of `defer` and `decline` items together. Do not leave comments that remain unaddressed out of the report.

## How to write replies

One reply per thread, containing only what the "Reply" column of the action table calls for. No restating the diff, no explaining things not asked, no stock thanks or apologies. For a `decline`, state the grounds without phrasing it as rejecting the reviewer.

## Resolving threads

- Resolve only threads that are addressed or agreed with the reviewer, and that you have replied to.
- Do not resolve a declined thread yourself. Leave the decision to the reviewer.

## Triage when you are the one giving the review

- Use `must` only when there are grounds to block the merge (bug, security, data corruption, spec mismatch, rule violation).
- `ask` does not assume the premise. If you can state it as fact, make it `must` or `imo`.
- A point that merely goes against a convention widely used across the project is lowered to `nits` or below, or not raised.
- Do not raise matters of taste. If you do, mark them `nits` explicitly.
- Mention good points in 1 or 2 lines. Not as praise, but so the decision keeps being made.
- One point per comment. If there are several, raise them separately.
