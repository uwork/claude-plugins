#!/usr/bin/env python3
"""Regression tests for the detection rules in check_pr_diff.py.

Run: python3 plugins/develop/coding-standards-plugin/hooks/test_check_pr_diff.py
"""

import json
import os
import subprocess
import sys
import tempfile

HOOK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "check_pr_diff.py")


def sh(args, cwd):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True)


def write(root, rel, body):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(body)


def commit(root, message, paths=None):
    sh(["git", "add"] + (paths or ["-A"]), root)
    sh(["git", "commit", "-q", "-m", message], root)


def make_repo(tmp):
    """Make a repo whose origin/main points at the initial state, checked out on a work branch off it."""
    root = tempfile.mkdtemp(dir=tmp)
    sh(["git", "init", "-q", "-b", "main"], root)
    sh(["git", "config", "user.email", "t@example.com"], root)
    sh(["git", "config", "user.name", "t"], root)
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
    return [l[2:] for l in reason.splitlines() if l.startswith("- ")]


PR_CREATE = 'gh pr create --title "x" --body "y"'


def main():
    failed = 0

    def check(name, ok):
        nonlocal failed
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name}")

    with tempfile.TemporaryDirectory() as tmp:
        # --- comment rule: density of comments that restate the code ---
        root = make_repo(tmp)
        write(root, "src/user.ts", """export async function getUser(userId: string) {
  // Get the user
  const user = await userRepository.findById(userId);

  // Throw an error if the user does not exist
  if (!user) {
    throw new NotFoundError("user not found");
  }

  // Return the result
  return user;
}
""")
        commit(root, "feat: add user lookup")
        findings = findings_of(call(root, PR_CREATE))
        check("detect the density of comments that restate the code", any("Density" in f for f in findings))
        check("comment findings start with [comment]", any(f.startswith("[comment]") for f in findings))

        # --- comment rule: ignore clean code ---
        root = make_repo(tmp)
        write(root, "src/clean.ts", """export async function getUser(userId: string) {
  const user = await userRepository.findById(userId);
  if (!user) {
    throw new NotFoundError("user not found");
  }
  return user;
}
""")
        commit(root, "feat: add a clean implementation")
        check("ignore code without comments", call(root, PR_CREATE) is None)

        # --- comment rule: change-history comments ---
        # The Japanese comments are input for the Japanese alternatives in DIFF_NOTE.
        root = make_repo(tmp)
        write(root, "src/fee.py", """def calculate_fee(amount):
    # 2024-05-01 追加: 手数料計算を新方式に変更した（旧: 一律 300 円）
    # ここから変更
    if amount < 10000:
        return 300
    return amount // 100
    # ここまで変更
""")
        commit(root, "feat: add fee calculation")
        findings = findings_of(call(root, PR_CREATE))
        check("detect change-history comments", sum("change-history comment" in f for f in findings) >= 1)

        # --- comment rule: divider banners, commented-out code ---
        root = make_repo(tmp)
        write(root, "src/validate.ts", """export const MAX = 100;

// ============================
// Validation
// ============================

// Old implementation (kept for now)
// if (input.length > 0 && input.length < 100) {
//   return true;
// }

export function validate(input) {
  return input.length > 0 && input.length <= MAX;
}
""")
        commit(root, "feat: add validation")
        findings = findings_of(call(root, PR_CREATE))
        check("detect a divider banner", any("divider banner" in f for f in findings))
        check("detect commented-out code", any("commented-out" in f for f in findings))

        # --- comment rule: ignore the allowlist ---
        root = make_repo(tmp)
        write(root, "src/allowed.ts", """const payload = load();
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const raw = payload as any;
// WORKAROUND: Safari 17 ignores rootMargin. Fixed in Safari 18.
// https://github.com/example/repo/issues/1234
const fallbackMargin = isSafari17() ? 0 : rootMargin;
// TODO(alice): remove the legacy table reference once the batch migration is done.
const legacy = readLegacyTable();
""")
        commit(root, "feat: add allowed patterns")
        check("ignore lint directives and allowed formats alone", call(root, PR_CREATE) is None)

        # --- commit granularity: too many files ---
        root = make_repo(tmp)
        for i in range(12):
            write(root, f"src/m{i}.py", f"value_{i} = {i}\n")
        commit(root, "feat: add many modules")
        findings = findings_of(call(root, PR_CREATE))
        check("detect too many files", any("File count" in f for f in findings))
        check("commit findings start with [commit]", any(f.startswith("[commit]") for f in findings))

        # --- commit granularity: tests with product code ---
        root = make_repo(tmp)
        write(root, "src/tax.py", "def calc(): return 1\n")
        write(root, "tests/test_tax.py", "def test_calc(): assert True\n")
        commit(root, "feat: add tax calculation")
        findings = findings_of(call(root, PR_CREATE))
        check("detect tests with product code", any("Tests and product code" in f for f in findings))

        # --- commit granularity: several types in the message ---
        root = make_repo(tmp)
        write(root, "src/a.py", "a = 1\n")
        commit(root, "feat: add feature\n\nfix: fix bug")
        findings = findings_of(call(root, PR_CREATE))
        check("detect several types in the message", any("several types" in f for f in findings))

        # --- a PR with several commits has every commit checked ---
        root = make_repo(tmp)
        write(root, "src/one.py", "one = 1\n")
        commit(root, "feat: first")
        write(root, "src/two.py", "two = 2\n")
        commit(root, "feat: add feature\n\nfix: fix")
        findings = findings_of(call(root, PR_CREATE))
        check("detect a message problem in the second commit too", any("several types" in f for f in findings))

        # --- git push alone does not fire ---
        root = make_repo(tmp)
        write(root, "src/bad.ts", """// Get the user
const user = await userRepository.findById(userId);
// Throw an error if the user does not exist
if (!user) { throw new Error("x"); }
// Return the result
""")
        commit(root, "feat: add bad code")
        check("ignore git push alone", call(root, "git push origin work") is None)
        check("ignore git push --set-upstream too",
              call(root, "git push --set-upstream origin work") is None)

        # --- a rerun on the same commits that were denied is allowed ---
        root = make_repo(tmp)
        write(root, "src/a.py", "a = 1\n")
        commit(root, "feat: add feature\n\nfix: fix bug")
        reason = call(root, PR_CREATE)
        check("deny the first run", reason is not None)
        check("the reason says running the same command again lets it through",
              reason is not None and "run the same command again" in reason)
        check("the reason does not explain the marker", reason is not None and "diff-reviewed" not in reason)
        status = subprocess.run(["git", "status", "--porcelain"], cwd=root,
                                capture_output=True, text=True).stdout
        check("the record does not stay in the working tree", status == "")
        check("allow a rerun on the same commits", call(root, PR_CREATE) is None)
        write(root, "src/b.py", "b = 1\n")
        commit(root, "feat: add feature\n\nfix: another fix")
        check("deny again when the commits change", call(root, PR_CREATE) is not None)

        # --- a marker does not let it through ---
        root = make_repo(tmp)
        write(root, "src/a.py", "a = 1\n")
        commit(root, "feat: add feature\n\nfix: fix bug")
        check("deny the first run even with # diff-reviewed",
              call(root, PR_CREATE + " # diff-reviewed") is not None)

        # --- ignore gh commands other than gh pr create ---
        check("ignore gh pr view", call(root, "gh pr view") is None)
        check("ignore gh pr list", call(root, "gh pr list") is None)

        # --- ignore when there is no origin/main ---
        root2 = tempfile.mkdtemp(dir=tmp)
        sh(["git", "init", "-q", "-b", "main"], root2)
        sh(["git", "config", "user.email", "t@example.com"], root2)
        sh(["git", "config", "user.name", "t"], root2)
        write(root2, "src/bad.ts", "// Get the user\nconst x = 1;\n// Error\n// Result\n")
        commit(root2, "feat: first commit")
        check("ignore when there is no origin/main", call(root2, PR_CREATE) is None)

        # --- exit 0 silently on invalid input ---
        proc = subprocess.run([sys.executable, HOOK], input="not json",
                              capture_output=True, text=True)
        ok = proc.returncode == 0 and not proc.stdout.strip()
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  exit 0 silently on invalid input")

    print(f"\n{'ALL PASS' if not failed else f'{failed} FAILED'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
