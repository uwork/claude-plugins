#!/usr/bin/env python3
"""PreToolUse hook: before git push, detect breaches of the plugin versioning rules.

Only what can be decided mechanically is checked. Whether a change alters behavior cannot be decided,
so that judgment is left to the agent (a rerun on the same commits that were denied is let through).
"""

import json
import os
import re
import sys
import traceback

sys.dont_write_bytecode = True  # do not create __pycache__ in the plugin directory
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _gitcmd import find_git_subcommand, git, parse_segments, retried_after_denial  # noqa: E402

SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
INITIAL = "1.0.0"

MARKETPLACE = ".claude-plugin/marketplace.json"

# Files not used to decide whether the version must go up.
# Changes that do not alter behavior (added tests, fixes to setup instructions) do not move the version.
NOT_USER_FACING = re.compile(r"/hooks/test_[^/]+\.py$|/README\.md$")


def remote_refs(root):
    out = git(["for-each-ref", "--format=%(refname:short)", "refs/remotes/origin"], root)
    return set((out or "").split())


def base_ref(root, release_ref):
    """Return the base of this branch's own changes (the merge-base with the target), or None if it cannot be found.

    Whether or not the branch was pushed, or main was merged into it,
    only the changes made after branching off the target are in range.
    """
    if not release_ref:
        return None
    out = git(["merge-base", release_ref, "HEAD"], root)
    return out.strip() if out else None


def released_ref(refs):
    """Return the ref used to decide whether a plugin is released, or None."""
    return next((ref for ref in ("origin/main", "origin/master") if ref in refs), None)


def exists_at(root, ref, path):
    """Whether path exists at ref. Not existing is a normal case, so no failure is logged."""
    out = git(["ls-tree", "--name-only", ref, "--", path], root)
    return bool((out or "").strip())


def changed_files(root, base):
    out = git(["diff", "--name-only", "-z", "--no-renames", f"{base}..HEAD"], root)
    return [path for path in (out or "").split("\0") if path]


def touched_plugin_dirs(files):
    """Collect plugins/<category>/<plugin-name> from the changed files."""
    dirs = []
    for path in files:
        parts = path.split("/")
        if len(parts) > 3 and parts[0] == "plugins":
            directory = "/".join(parts[:3])
            if directory not in dirs:
                dirs.append(directory)
    return sorted(dirs)


def read_version(root, rev, manifest):
    """Return the version at rev. Return None only when it cannot be read or is broken.

    Asking for a rev where the manifest does not exist is a normal case (checking for unreleased).
    Broken JSON leaves no version to judge, so the check is skipped here
    (JSON validity is another check's job; permanent, since this is a process boundary).
    Broken JSON is logged to stderr (the debug log).
    """
    body = git(["show", f"{rev}:{manifest}"], root)
    if not body:
        return None
    try:
        return json.loads(body).get("version")
    except json.JSONDecodeError as error:
        print(f"read_version: {rev}:{manifest} is not valid JSON: {error}",
              file=sys.stderr)
        return None


def version_commits(root, base, manifest):
    """Return the commits in range that change the version value."""
    out = git(["log", "--format=%h", "--reverse", f"{base}..HEAD", "--", manifest], root)
    result = []
    for commit in (out or "").split():
        diff = git(["show", "--format=", "-r", commit, "--", manifest], root) or ""
        before = [l for l in diff.splitlines() if l.startswith("-") and '"version"' in l]
        after = [l for l in diff.splitlines() if l.startswith("+") and '"version"' in l]
        if before or after:
            result.append(commit)
    return result


def manifest_only_commits(root, base, manifest):
    """Return the commits that change nothing but the version."""
    out = git(["log", "--format=%h", "--reverse", f"{base}..HEAD"], root)
    result = []
    for commit in (out or "").split():
        files = (git(["show", "--name-only", "--format=", "-r", commit], root) or "").split()
        if files != [manifest]:
            continue
        diff = git(["show", "--format=", "-r", commit], root) or ""
        changed = [l for l in diff.splitlines()
                   if l.startswith(("+", "-")) and not l.startswith(("+++", "---"))]
        if changed and all('"version"' in l for l in changed):
            result.append(commit)
    return result


def as_tuple(version):
    return tuple(int(part) for part in version.split("."))


def inspect_plugin(root, base, release_ref, directory, files):
    manifest = f"{directory}/.claude-plugin/plugin.json"
    name = directory.split("/")[-1]
    findings = []

    head = read_version(root, "HEAD", manifest)
    if head is None:
        return findings
    if not SEMVER.match(head):
        findings.append(f"{name}: version `{head}` is not in MAJOR.MINOR.PATCH form")
        return findings

    released = bool(release_ref) and exists_at(root, release_ref, manifest)
    bumps = version_commits(root, base, manifest)

    if not released:
        if head != INITIAL:
            findings.append(
                f"{name}: unreleased (not on {release_ref or 'main'}) but version is "
                f"`{head}`. Keep it at `{INITIAL}` until the first release"
            )
        return findings

    previous = read_version(root, release_ref, manifest)
    if previous and SEMVER.match(previous):
        if as_tuple(head) < as_tuple(previous):
            findings.append(f"{name}: version went down from `{previous}` to `{head}`")
        elif head == previous and any(
            f.startswith(f"{directory}/") and not NOT_USER_FACING.search(f) for f in files
        ):
            findings.append(
                f"{name}: user-facing files changed but version is still `{head}`"
            )

    if len(bumps) > 1:
        findings.append(
            f"{name}: version changed {len(bumps)} times in one push ({', '.join(bumps)}). "
            "One PR = one version"
        )

    for commit in manifest_only_commits(root, base, manifest):
        findings.append(
            f"{name}: {commit} changes only the version. "
            "Put the version in the same commit as the change that requires it"
        )
    return findings


def inspect_marketplace(root):
    """Check that marketplace.json has no `version`, which is not in its schema.

    Broken JSON skips this check (validity is another check's job;
    permanent, since this is a process boundary). Broken JSON is logged to stderr.
    """
    body = git(["show", f"HEAD:{MARKETPLACE}"], root)
    if not body:
        return []
    try:
        entries = json.loads(body).get("plugins") or []
    except json.JSONDecodeError as error:
        print(f"inspect_marketplace: {MARKETPLACE} is not valid JSON: {error}",
              file=sys.stderr)
        return []
    named = [e.get("name") for e in entries if "version" in e]
    if named:
        return [f"{MARKETPLACE}: {', '.join(named)} has `version` (not in the schema)"]
    return []


def build_reason(findings):
    body = "\n".join(f"- {f}" for f in findings)
    return (
        "[coding-standards] This breaks the plugin versioning rules.\n"
        f"{body}\n\n"
        "Run each finding through the decision flow in skills/versioning and references/claude-plugin.md, "
        "then choose one:\n"
        "(a) Fix it: set the correct version, or squash the version-only commit (the default)\n"
        "(b) Leave it: when not bumping is correct, for example because the change does not alter behavior. "
        "Write the reason in your reply to the user, then run the same command again without changing the commits. "
        "A second run on the same commits is not blocked\n\n"
        "Whether a change alters behavior cannot be decided mechanically, so (b) is a valid choice. "
        "But do not run it again without stating the reason."
    )


def deny(findings):
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": build_reason(findings),
        }
    }, ensure_ascii=False))


def main():
    payload = json.load(sys.stdin)
    command = (payload.get("tool_input") or {}).get("command") or ""
    if "push" not in command:
        return

    segments = parse_segments(command)
    if segments is None or find_git_subcommand(segments, "push") is None:
        return

    root = git(["rev-parse", "--show-toplevel"], payload["cwd"])
    if not root:
        return
    root = root.strip()

    refs = remote_refs(root)
    release_ref = released_ref(refs)
    base = base_ref(root, release_ref)
    if not base:
        if exists_at(root, "HEAD", MARKETPLACE):
            deny([
                "Cannot find the base to compare against (no merge-base of origin/main or origin/master "
                "with HEAD). Run `git fetch origin main`, then push"
            ])
        return

    files = changed_files(root, base)
    findings = []
    for directory in touched_plugin_dirs(files):
        findings.extend(inspect_plugin(root, base, release_ref, directory, files))
    if any(f == MARKETPLACE for f in files):
        findings.extend(inspect_marketplace(root))
    if findings and not retried_after_denial(root, "plugin-version", base):
        deny(findings)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # A hook failure must not block the push (permanent, since this is a process boundary).
        # The caught exception goes to stderr. With exit 0, stderr is not passed to Claude
        # but stays in the debug log, so the failure is not silent.
        traceback.print_exc(file=sys.stderr)
