#!/usr/bin/env python3
"""Regression tests for the checks in check_pr_comment.py.

Run: python3 plugins/develop/coding-standards-plugin/hooks/test_check_pr_comment.py
"""

import json
import os
import subprocess
import sys

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "check_pr_comment.py")

ASKED = [
    ("gh pr comment", 'gh pr comment 29 --body "Done"'),
    ("gh pr comment -b", "gh pr comment 29 -b ok"),
    ("gh pr review --approve", "gh pr review 29 --approve"),
    ("gh pr review --comment", 'gh pr review 29 --comment --body "x"'),
    ("gh pr review --request-changes", 'gh pr review 29 -r -b "x"'),
    ("gh api POST /comments",
     'gh api -X POST repos/o/r/pulls/29/comments -f body=x'),
    ("gh api with fields only",
     'gh api repos/o/r/pulls/29/comments -f body=x'),
    ("gh api reply endpoint",
     'gh api --method POST repos/o/r/pulls/comments/1/replies -f body=x'),
    ("gh api review post",
     'gh api -X POST repos/o/r/pulls/29/reviews -f event=APPROVE'),
    ("gh api graphql mutation",
     "gh api graphql -f query='mutation { addComment(input: {}) { clientMutationId } }'"),
    ("curl Bitbucket comment POST",
     'curl -X POST https://api.bitbucket.org/2.0/repositories/w/r/pullrequests/1/comments -d @body.json'),
    ("curl with data (no method)",
     'curl https://api.github.com/repos/o/r/pulls/29/comments --json {}'),
    ("post after a pipe",
     'cat body.md | gh pr comment 29 --body-file -'),
    ("gh with a global option (--repo)",
     "gh --repo owner/x pr comment 29 -b x"),
    ("gh with a global option (short -R)",
     "gh -R owner/x pr review 29 --approve"),
    ("curl URL without a scheme",
     "curl -X POST api.github.com/repos/o/r/pulls/29/comments -d body=x"),
    ("curl with attached -d",
     'curl https://api.github.com/repos/o/r/pulls/29/comments -d{"body":"x"}'),
    ("post after a newline",
     'git push\ngh pr comment 29 -b "done"'),
    ("post joined by ; without spaces",
     "git push;gh pr comment 29 -b done"),
    ("post joined by && without spaces",
     "git push&&gh pr comment 29 -b done"),
    ("post inside command substitution",
     "echo $(gh pr comment 29 -b done)"),
    ("post joined by &&",
     'git push && gh pr comment 29 -b "pushed"'),
]

ALLOWED = [
    ("gh pr view --comments", "gh pr view 29 --comments"),
    ("gh pr diff", "gh pr diff 29"),
    ("gh api GET /comments", "gh api repos/o/r/pulls/29/comments"),
    ("gh api explicit GET", "gh api -X GET repos/o/r/pulls/29/comments"),
    ("curl GET", "curl https://api.bitbucket.org/2.0/repositories/w/r/pullrequests/1/comments"),
    ("gh pr list", "gh pr list --state open"),
    ("gh issue comment", 'gh issue comment 5 --body "x"'),
    ("gh pr create", 'gh pr create --title x --body y'),
    ("gh api unrelated to comments",
     'gh api -X POST repos/o/r/git/refs -f ref=refs/heads/x'),
    ("string that only contains comment", 'echo "do not run gh pr comment yet"'),
    ("git only", "git log --oneline"),
]


def call(command, env=None):
    payload = {
        "hook_event_name": "PreToolUse",
        "cwd": os.getcwd(),
        "tool_name": "Bash",
        "tool_input": {"command": command},
    }
    proc = subprocess.run(
        [sys.executable, HOOK],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        env={**os.environ, **(env or {})},
    )
    assert proc.returncode == 0, f"exit {proc.returncode}: {proc.stderr}"
    if not proc.stdout.strip():
        return None
    out = json.loads(proc.stdout)["hookSpecificOutput"]
    assert out["permissionDecision"] == "ask", out["permissionDecision"]
    return out["permissionDecisionReason"]


def main():
    failed = 0

    def check(name, ok):
        nonlocal failed
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name}")

    for name, command in ASKED:
        check(f"ask the user: {name}", call(command) is not None)

    for name, command in ALLOWED:
        check(f"allow: {name}", call(command) is None)

    check("ask the user even with # user-approved",
          call('gh pr comment 29 --body "Done" # user-approved') is not None)
    check("cannot be turned off by an environment variable",
          call('gh pr comment 29 -b x',
               env={"CODING_STANDARDS_PR_COMMENT_HOOK": "off"}) is not None)
    check("the reason does not explain the marker",
          "user-approved" not in call("gh pr comment 29 -b x"))

    proc = subprocess.run([sys.executable, HOOK], input="not json",
                          capture_output=True, text=True)
    check("exit 0 silently on invalid input",
          proc.returncode == 0 and not proc.stdout.strip())
    check("the caught exception stays in stderr", "Traceback" in proc.stderr)

    print(f"\n{'ALL PASS' if not failed else f'{failed} FAILED'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
