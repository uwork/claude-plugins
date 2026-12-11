#!/usr/bin/env python3
"""PreToolUse hook: before a comment or review is posted on a PR, ask the user for permission in the confirmation prompt.

Posting is an outward action that cannot be undone. Reads are not stopped; only writes go to confirmation.
The user gives permission in the confirmation prompt. The agent's own claim does not let it through.

Known limits: detection uses the program name at the start of a segment, so posts made through
`bash -c "..."`, `env gh ...` or `xargs` are not detected. Neither are variable expansion or aliases.
These cannot be closed in principle, so they are not chased. This guard reminds a forgetful but honest
agent of the procedure; it does not expect anyone trying to get around it.
Covers GitHub and Bitbucket only.
"""

import json
import os
import re
import sys
import traceback

sys.dont_write_bytecode = True  # do not create __pycache__ in the plugin directory
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _gitcmd import parse_segments, subcommand_index  # noqa: E402

WRITE_METHODS = {"POST", "PATCH", "PUT", "DELETE"}
CURL_BODY_FLAGS = {"-d", "--data", "--data-raw", "--data-binary", "--data-urlencode", "--json"}
GH_FIELD_FLAGS = {"-f", "--field", "-F", "--raw-field", "--input"}

COMMENT_PATH = re.compile(r"/(comments|reviews|review_comments|replies)(/|$|\?)")
BITBUCKET_COMMENT = re.compile(r"/pullrequests/\d+/comments")
GRAPHQL_COMMENT = re.compile(
    r"\b(addComment|addPullRequestReview|addPullRequestReviewComment|"
    r"addPullRequestReviewThread|addPullRequestReviewThreadReply|submitPullRequestReview)\b"
)
REVIEW_HOSTS = re.compile(r"(api\.github\.com|api\.bitbucket\.org|bitbucket\.org)")


def method_of(args):
    """Return the HTTP method given by -X / --method / --request, or None."""
    for index, arg in enumerate(args):
        if arg in ("-X", "--method", "--request") and index + 1 < len(args):
            return args[index + 1].upper()
        for flag in ("-X", "--method=", "--request="):
            if arg.startswith(flag) and len(arg) > len(flag):
                return arg[len(flag):].lstrip("=").upper()
    return None


def has_any(args, flags):
    return any(a in flags or a.split("=")[0] in flags for a in args)


def has_curl_body(args):
    """Whether curl is given a request body. Also catches the attached form, as in `-d{...}`."""
    return has_any(args, CURL_BODY_FLAGS) or any(
        a.startswith("-d") and len(a) > 2 for a in args
    )


def find_findings(segments):
    findings = []
    for seg in segments:
        if not seg:
            continue
        program = os.path.basename(seg[0])
        if program == "gh":
            findings.extend(check_gh(seg))
        elif program == "curl":
            findings.extend(check_curl(seg[1:]))
    return findings


def check_gh(seg):
    """Check `gh <sub> ...`. seg is the whole segment, program name included.

    Global options can come first, as in `gh --repo owner/x pr comment`, so the subcommand
    is not at a fixed position; look for it as the first non-option argument.
    """
    index = subcommand_index(seg)
    if index is None:
        return []
    sub = seg[index]
    rest = seg[index + 1:]

    if sub == "pr" and rest and rest[0] == "comment":
        return ["`gh pr comment` posts a comment"]
    if sub == "pr" and rest and rest[0] == "review":
        return ["`gh pr review` posts a review (approve, request changes or comment alike)"]
    if sub == "api":
        return check_gh_api(rest)
    return []


def check_gh_api(args):
    joined = " ".join(args)
    if GRAPHQL_COMMENT.search(joined):
        return ["a `gh api graphql` mutation posts a comment or review"]

    endpoints = [a for a in args if not a.startswith("-")]
    target = next((e for e in endpoints if COMMENT_PATH.search(e) or BITBUCKET_COMMENT.search(e)), None)
    if not target:
        return []

    method = method_of(args)
    writes = method in WRITE_METHODS or (method is None and has_any(args, GH_FIELD_FLAGS))
    if writes:
        return [f"`gh api` writes to a comment endpoint: {target}"]
    return []


def check_curl(args):
    """curl URL candidates may or may not have a scheme; curl accepts URLs without one."""
    joined = " ".join(args)
    candidates = [a for a in args if not a.startswith("-")]
    hosts = [c for c in candidates if REVIEW_HOSTS.search(c)]
    target = next(
        (u for u in hosts if COMMENT_PATH.search(u) or BITBUCKET_COMMENT.search(u)),
        None,
    )
    if not target and not (GRAPHQL_COMMENT.search(joined) and hosts):
        return []

    method = method_of(args)
    writes = method in WRITE_METHODS or (method is None and has_curl_body(args))
    if writes:
        return [f"`curl` writes to a comment endpoint: {target or hosts[0]}"]
    return []


def build_reason(findings):
    body = "\n".join(f"- {f}" for f in findings)
    return (
        "[coding-standards] About to post a comment or review on a PR. A post cannot be undone.\n"
        f"{body}\n\n"
        "Check the destination and the body, and allow it if it may be posted.\n"
        "(If this is denied in a run with no one to confirm, the agent does not post, and includes the body and destination in its report to the user)"
    )


def main():
    payload = json.load(sys.stdin)
    command = (payload.get("tool_input") or {}).get("command") or ""
    if not command:
        return

    segments = parse_segments(command)
    if segments is None:
        return

    findings = find_findings(segments)
    if not findings:
        return

    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": build_reason(findings),
        }
    }, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # A hook failure must not block the command (permanent, since this is a process boundary).
        # The caught exception goes to stderr. With exit 0, stderr is not passed to Claude
        # but stays in the debug log, so the failure is not silent.
        traceback.print_exc(file=sys.stderr)
