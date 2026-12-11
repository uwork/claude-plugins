#!/usr/bin/env python3
"""Regression tests for the checks in check_plugin_version.py.

Run: python3 plugins/develop/coding-standards-plugin/hooks/test_check_plugin_version.py
"""

import json
import os
import subprocess
import sys
import tempfile

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "check_plugin_version.py")
PLUGIN_DIR = "plugins/develop/demo"
MANIFEST = f"{PLUGIN_DIR}/.claude-plugin/plugin.json"
SKILL = f"{PLUGIN_DIR}/skills/demo/SKILL.md"
TEST_FILE = f"{PLUGIN_DIR}/hooks/test_demo.py"


def sh(args, cwd):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True)


def write(root, rel, body):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(body)


def manifest(version):
    return json.dumps({"name": "demo", "version": version}, ensure_ascii=False, indent=2) + "\n"


def marketplace(with_version=False):
    entry = {"name": "demo", "source": f"./{PLUGIN_DIR}", "description": "demo"}
    if with_version:
        entry["version"] = "1.0.0"
    return json.dumps({"name": "mk", "plugins": [entry]}, ensure_ascii=False, indent=2) + "\n"


def commit(root, message):
    sh(["git", "add", "-A"], root)
    sh(["git", "commit", "-q", "-m", message], root)


def make_repo(tmp, released):
    """With released=True, make a repo where the demo plugin exists on origin/main."""
    root = tempfile.mkdtemp(dir=tmp)
    sh(["git", "init", "-q", "-b", "main"], root)
    sh(["git", "config", "user.email", "t@example.com"], root)
    sh(["git", "config", "user.name", "t"], root)
    write(root, ".claude-plugin/marketplace.json", marketplace())
    if released:
        write(root, MANIFEST, manifest("1.2.3"))
        write(root, SKILL, "---\nname: demo\n---\n\nBody\n")
    else:
        write(root, "README.md", "# base\n")
    commit(root, "chore: init")
    sh(["git", "update-ref", "refs/remotes/origin/main", "HEAD"], root)
    sh(["git", "switch", "-q", "-c", "work"], root)
    return root


def call(root, command, env=None):
    payload = {
        "hook_event_name": "PreToolUse",
        "cwd": root,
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
    assert out["permissionDecision"] == "deny"
    return out["permissionDecisionReason"]


def findings_of(reason):
    if reason is None:
        return []
    return [line[2:] for line in reason.splitlines() if line.startswith("- ")]


PUSH = "git push origin work"
OTHER_MANIFEST = "plugins/develop/other/.claude-plugin/plugin.json"
OTHER_SKILL = "plugins/develop/other/skills/other/SKILL.md"


def make_merged_repo(tmp, bump_own):
    """Make a repo where main moved on by updating another plugin, and work merged it in.

    work is pushed to origin/work; only the HEAD after the merge is unpushed.
    """
    root = make_repo(tmp, released=True)
    sh(["git", "switch", "-q", "main"], root)
    write(root, OTHER_MANIFEST, manifest("1.0.0"))
    write(root, OTHER_SKILL, "---\nname: other\n---\n\nBody\n")
    commit(root, "feat: add other")
    sh(["git", "update-ref", "refs/remotes/origin/main", "HEAD"], root)
    sh(["git", "switch", "-q", "-C", "work"], root)
    sh(["git", "switch", "-q", "main"], root)
    write(root, OTHER_SKILL, "---\nname: other\n---\n\nChange from another PR\n")
    write(root, OTHER_MANIFEST, manifest("1.1.0"))
    commit(root, "feat: update other")
    sh(["git", "update-ref", "refs/remotes/origin/main", "HEAD"], root)
    sh(["git", "switch", "-q", "work"], root)
    write(root, SKILL, "---\nname: demo\n---\n\nOwn change\n")
    if bump_own:
        write(root, MANIFEST, manifest("1.3.0"))
    commit(root, "feat: change demo")
    sh(["git", "update-ref", "refs/remotes/origin/work", "HEAD"], root)
    sh(["git", "merge", "-q", "--no-ff", "-m", "merge main", "main"], root)
    return root


def main():
    failed = 0

    def check(name, ok):
        nonlocal failed
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name}")

    with tempfile.TemporaryDirectory() as tmp:
        # unreleased but versioned
        root = make_repo(tmp, released=False)
        write(root, MANIFEST, manifest("1.1.0"))
        write(root, SKILL, "---\nname: demo\n---\n\nBody\n")
        commit(root, "feat: add")
        check("deny a version bump while unreleased",
              any("unreleased" in f for f in findings_of(call(root, PUSH))))

        # unreleased, kept at 1.0.0
        root = make_repo(tmp, released=False)
        write(root, MANIFEST, manifest("1.0.0"))
        write(root, SKILL, "---\nname: demo\n---\n\nBody\n")
        commit(root, "feat: add")
        check("allow 1.0.0 while unreleased", call(root, PUSH) is None)

        # released, user-facing change, version unchanged
        root = make_repo(tmp, released=True)
        write(root, SKILL, "---\nname: demo\n---\n\nChange the body\n")
        commit(root, "docs: change the rule")
        check("deny an unchanged version once released",
              any("version is still `1.2.3`" in f for f in findings_of(call(root, PUSH))))

        # released and bumped
        root = make_repo(tmp, released=True)
        write(root, SKILL, "---\nname: demo\n---\n\nChange the body\n")
        write(root, MANIFEST, manifest("1.3.0"))
        commit(root, "feat: add a rule")
        check("allow a bump once released", call(root, PUSH) is None)

        # changes to tests and README alone need no bump
        root = make_repo(tmp, released=True)
        write(root, TEST_FILE, "def test_x():\n    assert True\n")
        write(root, f"{PLUGIN_DIR}/README.md", "# demo\n")
        commit(root, "test: add")
        check("allow an unchanged version for tests and README alone", call(root, PUSH) is None)

        # bumped twice in one push
        root = make_repo(tmp, released=True)
        write(root, SKILL, "---\nname: demo\n---\n\n1\n")
        write(root, MANIFEST, manifest("1.3.0"))
        commit(root, "feat: first")
        write(root, SKILL, "---\nname: demo\n---\n\n2\n")
        write(root, MANIFEST, manifest("1.4.0"))
        commit(root, "feat: second")
        check("deny two bumps in one push",
              any("changed 2 times" in f for f in findings_of(call(root, PUSH))))

        # version-only commit
        root = make_repo(tmp, released=True)
        write(root, SKILL, "---\nname: demo\n---\n\nChange\n")
        commit(root, "feat: change")
        write(root, MANIFEST, manifest("1.3.0"))
        commit(root, "chore: bump the version")
        check("deny a version-only commit",
              any("changes only the version" in f for f in findings_of(call(root, PUSH))))

        # version went down
        root = make_repo(tmp, released=True)
        write(root, SKILL, "---\nname: demo\n---\n\nChange\n")
        write(root, MANIFEST, manifest("1.1.0"))
        commit(root, "feat: change")
        check("deny a version going down",
              any("went down" in f for f in findings_of(call(root, PUSH))))

        # not semver
        root = make_repo(tmp, released=True)
        write(root, MANIFEST, manifest("1.3"))
        write(root, SKILL, "---\nname: demo\n---\n\nChange\n")
        commit(root, "feat: change")
        check("deny a version that is not semver",
              any("not in MAJOR.MINOR.PATCH form" in f for f in findings_of(call(root, PUSH))))

        # version in marketplace.json
        root = make_repo(tmp, released=True)
        write(root, ".claude-plugin/marketplace.json", marketplace(with_version=True))
        write(root, MANIFEST, manifest("1.3.0"))
        write(root, SKILL, "---\nname: demo\n---\n\nChange\n")
        commit(root, "feat: change")
        check("deny a version in marketplace.json",
              any("not in the schema" in f for f in findings_of(call(root, PUSH))))

        # commands out of scope, and no way to turn it off
        root = make_repo(tmp, released=True)
        write(root, SKILL, "---\nname: demo\n---\n\nChange\n")
        commit(root, "docs: change")
        check("ignore commands other than push", call(root, "git log --oneline") is None)
        check("ignore other commands containing push", call(root, 'echo "push later"') is None)
        check("cannot be turned off by an environment variable",
              call(root, PUSH, env={"CODING_STANDARDS_VERSION_HOOK": "off"}) is not None)

        # a rerun on the same commits that were denied is allowed
        root = make_repo(tmp, released=True)
        write(root, SKILL, "---\nname: demo\n---\n\nChange\n")
        commit(root, "docs: change")
        reason = call(root, f"{PUSH} # version-reviewed")
        check("deny the first run even with # version-reviewed", reason is not None)
        check("the reason says running the same command again lets it through",
              reason is not None and "run the same command again" in reason)
        check("the reason does not explain the marker", reason is not None and "version-reviewed" not in reason)
        status = subprocess.run(["git", "status", "--porcelain"], cwd=root,
                                capture_output=True, text=True).stdout
        check("the record does not stay in the working tree", status == "")
        check("allow a rerun on the same commits", call(root, PUSH) is None)
        write(root, SKILL, "---\nname: demo\n---\n\nChange again\n")
        commit(root, "docs: change again")
        check("deny again when the commits change", call(root, PUSH) is not None)

        # branch that merged main in
        root = make_merged_repo(tmp, bump_own=True)
        check("do not deny plugin changes that came in only through the merge",
              call(root, PUSH) is None)

        root = make_merged_repo(tmp, bump_own=False)
        names = [f.split(":")[0] for f in findings_of(call(root, PUSH))]
        check("after the merge, still deny the branch's own missing bump", names == ["demo"])

        # new branch before push (no origin/work)
        root = make_repo(tmp, released=True)
        write(root, SKILL, "---\nname: demo\n---\n\nChange\n")
        commit(root, "docs: change")
        check("deny an unchanged version on an unpushed branch too",
              any("is still" in f for f in findings_of(call(root, PUSH))))

        # the target main cannot be found
        root = make_repo(tmp, released=True)
        sh(["git", "update-ref", "-d", "refs/remotes/origin/main"], root)
        write(root, SKILL, "---\nname: demo\n---\n\nChange\n")
        commit(root, "docs: change")
        check("deny, not silently allow, when main cannot be found",
              any("origin/main" in f for f in findings_of(call(root, PUSH))))

        # only a non-ASCII path changed
        root = make_repo(tmp, released=True)
        write(root, f"{PLUGIN_DIR}/skills/café.md", "Body\n")
        commit(root, "docs: add a file with a non-ASCII name")
        check("deny an unchanged version when only a non-ASCII path changed",
              any("is still" in f for f in findings_of(call(root, PUSH))))

        # a file only moved out of the plugin
        root = make_repo(tmp, released=True)
        sh(["git", "mv", SKILL, "moved.md"], root)
        commit(root, "refactor: move out of the plugin")
        check("deny an unchanged version when a file only moved out of the plugin",
              any("is still" in f for f in findings_of(call(root, PUSH))))

        # changes outside plugins only
        root = make_repo(tmp, released=True)
        write(root, "docs/note.md", "Note\n")
        commit(root, "docs: note")
        check("ignore changes outside plugins", call(root, PUSH) is None)

    proc = subprocess.run([sys.executable, HOOK], input="not json",
                          capture_output=True, text=True)
    check("exit 0 silently on invalid input",
          proc.returncode == 0 and not proc.stdout.strip())

    print(f"\n{'ALL PASS' if not failed else f'{failed} FAILED'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
