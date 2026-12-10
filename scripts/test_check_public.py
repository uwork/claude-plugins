#!/usr/bin/env python3
"""Regression tests for check_public.py.

Usage: python3 scripts/test_check_public.py
"""

import json
import os
import subprocess
import sys
import tempfile

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "check_public.py")
PLUGIN = "plugins/develop/demo-plugin"
DESCRIPTION = "A demo plugin"


def sh(args, cwd):
    subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True)


def write(root, rel, body, executable=False):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(body)
    if executable:
        os.chmod(path, 0o755)


def marketplace(entries):
    return json.dumps({"name": "dev-plugins", "plugins": entries}, ensure_ascii=False)


def entry(name="demo-plugin", source=f"./{PLUGIN}", description=DESCRIPTION, **extra):
    return {"name": name, "source": source, "description": description, **extra}


def make_repo(tmp):
    """Create the smallest public repository that passes every check."""
    root = tempfile.mkdtemp(dir=tmp)
    sh(["git", "init", "-q", "-b", "main"], root)
    write(root, ".claude-plugin/marketplace.json", marketplace([entry()]))
    write(root, f"{PLUGIN}/.claude-plugin/plugin.json",
          json.dumps({"name": "demo-plugin", "description": DESCRIPTION, "version": "1.0.0"},
                     ensure_ascii=False))
    write(root, f"{PLUGIN}/README.md",
          "# demo-plugin\n\n## Hooks\n\nWhat they do\n\n## Install\n\n"
          "```\n/plugin install demo-plugin@dev-plugins\n```\n")
    write(root, f"{PLUGIN}/hooks/hooks.json", json.dumps({"hooks": {"PreToolUse": [{"hooks": [
        {"type": "command", "command": '"${CLAUDE_PLUGIN_ROOT}/hooks/check.py"'},
        {"type": "command", "command": 'cat "${CLAUDE_PLUGIN_ROOT}/hooks/rule.json"'},
    ]}]}}))
    write(root, f"{PLUGIN}/hooks/check.py", "#!/usr/bin/env python3\n", executable=True)
    write(root, f"{PLUGIN}/hooks/rule.json", "{}\n")
    write(root, f"{PLUGIN}/skills/demo/SKILL.md", "---\nname: demo\n---\n\nBody\n")
    stage(root)
    return root


def stage(root):
    sh(["git", "add", "-A"], root)


def run(root):
    proc = subprocess.run([sys.executable, SCRIPT, root], capture_output=True, text=True)
    return proc.returncode, proc.stdout + proc.stderr


def main():
    failed = 0

    def check(name, ok, detail=""):
        nonlocal failed
        failed += not ok
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"\n{detail}" if not ok and detail else ""))

    def expect_ok(name, root):
        code, out = run(root)
        check(name, code == 0, out)

    def expect_ng(name, root, word):
        code, out = run(root)
        check(name, code == 1 and word in out, out)

    with tempfile.TemporaryDirectory() as tmp:
        expect_ok("passes a well-formed repository", make_repo(tmp))

        root = make_repo(tmp)
        write(root, f"{PLUGIN}/skills/demo/SKILL.md", "cd /Users/taro/work\n")
        stage(root)
        expect_ng("stops a home directory path", root, "/Users/taro")

        root = make_repo(tmp)
        write(root, f"{PLUGIN}/skills/demo/SKILL.md", "Contact: taro@corp.co.jp\n")
        stage(root)
        expect_ng("stops an email address outside example domains", root, "taro@corp.co.jp")

        root = make_repo(tmp)
        write(root, f"{PLUGIN}/skills/demo/SKILL.md",
              "npm install -g @anthropic-ai/claude-code@2.1.337\nnpx demo-cli@latest\n")
        stage(root)
        expect_ok("does not take an npm package@version for an email address", root)

        root = make_repo(tmp)
        write(root, f"{PLUGIN}/skills/demo/SKILL.md",
              "t@example.com, git@github.com:o/r.git and noreply@anthropic.com\n")
        stage(root)
        expect_ok("passes example and public addresses", root)

        root = make_repo(tmp)
        write(root, f"{PLUGIN}/skills/demo/SKILL.md", "See uwork/secret-repo#37\n")
        stage(root)
        expect_ng("stops a uwork repository other than this one", root, "uwork/secret-repo")

        root = make_repo(tmp)
        write(root, f"{PLUGIN}/skills/demo/SKILL.md", "https://github.com/uwork/claude-plugins\n")
        stage(root)
        expect_ok("passes a reference to this repository", root)

        for text, word, why in [
            ("See uwork/claude-plugins-private\n", "uwork/claude-plugins-private", "a repository whose name extends this one"),
            ("C:/Users/bob/work\n", "C:/Users/bob", "a Windows home path with forward slashes"),
            ("Open file:///Users/bob/x\n", "/Users/bob", "a home path inside a file URL"),
            ("cd /home/taro/work\n", "/home/taro", "a Linux home path"),
            ("C:\\Users\\taro\\work\n", "C:\\Users\\taro", "a Windows home path"),
        ]:
            root = make_repo(tmp)
            write(root, f"{PLUGIN}/skills/demo/SKILL.md", text)
            stage(root)
            expect_ng(f"stops {why}", root, word)

        root = make_repo(tmp)
        write(root, f"{PLUGIN}/skills/demo/SKILL.md",
              "https://example.com/home/page and https://x.io/Users/42\n"
              "a@sub.example.com\n")
        stage(root)
        expect_ok("passes paths inside URLs and example subdomains", root)

        root = make_repo(tmp)
        write(root, ".claude-plugin/marketplace.json",
              marketplace([entry(source=f"./{PLUGIN}/"),
                           entry(name="remote-plugin", source={"source": "github", "repo": "o/r"})]))
        os.symlink("nowhere", os.path.join(root, f"{PLUGIN}/broken"))
        stage(root)
        code, out = run(root)
        check("does not crash on a trailing /, a repository source or a broken symlink",
              "Traceback" not in out and "demo-plugin" not in out, out)

        root = make_repo(tmp)
        write(root, f"{PLUGIN}/skills/demo/SKILL.md", "Use together with other-plugin\n")
        stage(root)
        expect_ng("stops a reference to an unpublished plugin", root, "other-plugin")

        root = make_repo(tmp)
        write(root, f"{PLUGIN}/skills/demo/SKILL.md", "`.claude-plugin/` and references/claude-plugin.md\n")
        stage(root)
        expect_ok("passes -plugin words that are not plugin names", root)

        root = make_repo(tmp)
        write(root, f"{PLUGIN}/README.md",
              "# demo-plugin\n\n## Hooks\n\n## Install\n\n/plugin install demo-plugin@dev-plugins\n\n"
              "## Attribution\n\nPorted from foo/bar (MIT)\n")
        stage(root)
        expect_ng("stops an Attribution section without LICENSE or NOTICE", root, "no LICENSE or NOTICE")
        write(root, f"{PLUGIN}/NOTICE", "Copyright (c) 2026 foo\n")
        stage(root)
        expect_ok("passes Attribution with NOTICE", root)

        root = make_repo(tmp)
        write(root, f"{PLUGIN}/README.md", "# demo-plugin\n\n## Hooks\n")
        stage(root)
        expect_ng("stops a README without install steps for this marketplace", root,
                  "demo-plugin@dev-plugins")

        root = make_repo(tmp)
        write(root, f"{PLUGIN}/README.md",
              "# demo-plugin\n\n## Install\n\n/plugin install demo-plugin@dev-plugins\n")
        stage(root)
        expect_ng("stops hooks without a hook section in the README", root, "no hook heading")

        root = make_repo(tmp)
        os.chmod(os.path.join(root, f"{PLUGIN}/hooks/check.py"), 0o644)
        stage(root)
        expect_ng("stops a file run directly by a hook that is not executable", root, "hooks/check.py: run directly by a hook but not executable")

        root = make_repo(tmp)
        write(root, ".claude-plugin/marketplace.json", marketplace([entry(description="An old description")]))
        stage(root)
        expect_ng("stops a description that differs from plugin.json", root, "description differs from plugin.json")

        root = make_repo(tmp)
        write(root, ".claude-plugin/marketplace.json", marketplace([]))
        stage(root)
        expect_ng("stops a plugin missing from the marketplace", root, "is not listed")

        root = make_repo(tmp)
        write(root, ".claude-plugin/marketplace.json",
              marketplace([entry(), entry(name="gone-plugin", source="./plugins/develop/gone-plugin")]))
        stage(root)
        expect_ng("stops a marketplace entry with no plugin", root, "gone-plugin: no plugin at source plugins/develop/gone-plugin")

        root = make_repo(tmp)
        write(root, ".claude-plugin/marketplace.json", marketplace([entry(name="renamed-plugin")]))
        stage(root)
        expect_ng("stops a name that differs from plugin.json", root, "name differs from plugin.json")

        root = make_repo(tmp)
        write(root, "plugins/stray-plugin/.claude-plugin/plugin.json",
              json.dumps({"name": "stray-plugin", "description": "d", "version": "1.0.0"}))
        stage(root)
        expect_ng("stops a plugin outside a category folder", root, "is not under plugins/<category>/<name>/")

        root = make_repo(tmp)
        with open(os.path.join(root, f"{PLUGIN}/skills/demo/notes.md"), "w", encoding="utf-16") as f:
            f.write("/Users/taro\n")
        with open(os.path.join(root, f"{PLUGIN}/skills/demo/memo.md"), "w", encoding="cp1252") as f:
            f.write("café\n")
        with open(os.path.join(root, f"{PLUGIN}/skills/demo/icon.png"), "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n\x00\xff")
        stage(root)
        code, out = run(root)
        check("stops text that is not UTF-8 and skips binaries",
              code == 1 and "notes.md: not UTF-8" in out and "memo.md: not UTF-8" in out
              and "icon.png" not in out, out)

        root = make_repo(tmp)
        write(root, ".claude-plugin/marketplace.json", marketplace([entry(version="1.0.0")]))
        stage(root)
        expect_ng("stops version in a marketplace entry", root, "version is not in the schema")

        root = make_repo(tmp)
        write(root, f"{PLUGIN}/notes.md", "Notes on /Users/taro\n")
        expect_ok("ignores files not tracked by git", root)

    print(f"\n{'ALL PASS' if not failed else f'{failed} FAILED'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
