#!/usr/bin/env python3
"""Check, as far as a machine can decide, that the repository is safe to publish.

Usage: python3 scripts/check_public.py [repository root]
Prints one finding per line and exits 1 if there is any.
Only files tracked by git are checked. Secrets are left to gitleaks (a separate CI step).
"""

import json
import os
import re
import subprocess
import sys

SELF = {"scripts/check_public.py", "scripts/test_check_public.py"}
MARKETPLACE = ".claude-plugin/marketplace.json"
MARKETPLACE_NAME = "dev-plugins"
PLUGIN_DIR = re.compile(r"^plugins/[^/]+/[^/]+$")

PRIVATE_PATTERNS = [
    (re.compile(r"(?<![\w.-])(?:/Users|/home)/[A-Za-z0-9._-]+|\b[A-Za-z]:[\\/]+Users[\\/]+[A-Za-z0-9._-]+", re.I),
     "home directory path"),
    (re.compile(r"\buwork/(?!claude-plugins(?:\.git)?(?![\w.-]))[A-Za-z0-9._-]+"),
     "uwork repository other than this one"),
]
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")
ALLOWED_EMAIL = re.compile(r"@(?:[\w-]+\.)*example\.(?:com|org|net)$|^noreply@anthropic\.com$|^git@github\.com$")

PLUGIN_NAME = re.compile(r"(?<![.\w-])([a-z0-9]+(?:-[a-z0-9]+)*-plugin)\b")
NOT_PLUGIN_NAMES = {"claude-plugin"}
ATTRIBUTION_HEADING = re.compile(r"^#{2,3}\s*Attribution", re.M | re.I)
LICENSE_FILES = ("LICENSE", "LICENSE.md", "NOTICE", "NOTICE.md")
HOOK_HEADING = re.compile(r"^#{2,4}.*hook", re.M | re.I)
DIRECT_COMMAND = re.compile(r'^"?\$\{CLAUDE_PLUGIN_ROOT\}/([^"\s]+)')


def tracked(root):
    """Return the paths tracked by git, with their modes."""
    out = subprocess.run(["git", "ls-files", "-s", "-z"], cwd=root, check=True,
                         capture_output=True, text=True).stdout
    files = {}
    for record in filter(None, out.split("\0")):
        meta, path = record.split("\t", 1)
        files[path] = meta.split()[0]
    return files


SYMLINK = "120000"


def read(root, path):
    """Return the text. None for a binary file (contains NUL); ValueError for text that is not UTF-8."""
    with open(os.path.join(root, path), "rb") as f:
        data = f.read()
    if b"\0" in data and not data.startswith((b"\xff\xfe", b"\xfe\xff")):  # a UTF-16 BOM means text
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError(f"{path}: not UTF-8, so its content cannot be checked. Save it as UTF-8") from error


def scan_private(root, files):
    findings = []
    for path in sorted(files):
        if path in SELF or files[path] == SYMLINK:
            continue
        try:
            text = read(root, path)
        except ValueError as error:
            findings.append(str(error))
            continue
        if text is None:
            continue
        for number, line in enumerate(text.splitlines(), 1):
            for pattern, label in PRIVATE_PATTERNS:
                for match in pattern.finditer(line):
                    findings.append(f"{path}:{number}: {label}: {match.group(0)}")
            for match in EMAIL.finditer(line):
                if not ALLOWED_EMAIL.search(match.group(0)):
                    findings.append(f"{path}:{number}: email address outside example domains: {match.group(0)}")
    return findings


def load_marketplace(root):
    with open(os.path.join(root, MARKETPLACE), encoding="utf-8") as f:
        return json.load(f)


def manifest_dirs(files):
    return {os.path.dirname(os.path.dirname(p)) for p in files if p.endswith("/.claude-plugin/plugin.json")}


def plugin_dirs(files):
    return sorted(d for d in manifest_dirs(files) if PLUGIN_DIR.match(d))


def check_marketplace(root, files, marketplace):
    findings = [f"{d}: plugin is not under plugins/<category>/<name>/"
                for d in sorted(manifest_dirs(files)) if not PLUGIN_DIR.match(d)]
    # A plugin whose source points at another repository (an object) has no files here to compare
    entries = {e["source"].removeprefix("./").rstrip("/"): e for e in marketplace.get("plugins", [])
               if isinstance(e.get("source"), str)}
    for entry in marketplace.get("plugins", []):
        if "version" in entry:
            findings.append(f"{MARKETPLACE}: {entry.get('name')}: version is not in the schema. "
                            "Write it only in plugin.json")
    for source, entry in entries.items():
        if f"{source}/.claude-plugin/plugin.json" not in files:
            findings.append(f"{MARKETPLACE}: {entry.get('name')}: no plugin at source {source}")
    for directory in plugin_dirs(files):
        with open(os.path.join(root, directory, ".claude-plugin/plugin.json"), encoding="utf-8") as f:
            manifest = json.load(f)
        entry = entries.get(directory)
        if entry is None:
            findings.append(f"{MARKETPLACE}: {manifest.get('name')} ({directory}) is not listed")
            continue
        if entry.get("name") != manifest.get("name"):
            findings.append(f"{MARKETPLACE}: {directory}: name differs from plugin.json")
        if entry.get("description") != manifest.get("description"):
            findings.append(f"{MARKETPLACE}: {manifest.get('name')}: description differs from plugin.json. "
                            "Copy the text from plugin.json as is")
    return findings


def check_plugin(root, files, directory, published):
    findings = []
    manifest = json.loads(read(root, f"{directory}/.claude-plugin/plugin.json"))
    name = manifest.get("name")
    inside = sorted(p for p in files if p.startswith(directory + "/"))

    for path in inside:
        if files[path] == SYMLINK:
            continue
        try:
            text = read(root, path)
        except ValueError:
            continue  # reported by scan_private
        if text is None:
            continue
        for number, line in enumerate(text.splitlines(), 1):
            for match in PLUGIN_NAME.finditer(line):
                word = match.group(1)
                if word not in NOT_PLUGIN_NAMES and word not in published:
                    findings.append(f"{path}:{number}: refers to a plugin not in this marketplace: {word}")

    readme_path = f"{directory}/README.md"
    readme = read(root, readme_path) if readme_path in files else ""
    if f"{name}@{MARKETPLACE_NAME}" not in readme:
        findings.append(f"{readme_path}: install steps lack `/plugin install {name}@{MARKETPLACE_NAME}`")
    if ATTRIBUTION_HEADING.search(readme) and not any(f"{directory}/{n}" in files for n in LICENSE_FILES):
        findings.append(f"{directory}: README has an Attribution section but no LICENSE or NOTICE. "
                        "Put the original copyright notice in NOTICE")

    hooks_path = f"{directory}/hooks/hooks.json"
    if hooks_path in files:
        if not HOOK_HEADING.search(readme):
            findings.append(f"{readme_path}: plugin has hooks but no hook heading saying what runs once installed")
        hooks = json.loads(read(root, hooks_path)).get("hooks", {})
        for groups in hooks.values():
            for group in groups:
                for hook in group.get("hooks", []):
                    match = DIRECT_COMMAND.match(hook.get("command", ""))
                    if not match:
                        continue
                    target = f"{directory}/{match.group(1)}"
                    if files.get(target) != "100755":
                        findings.append(f"{target}: run directly by a hook but not executable (git mode is not 100755)")
    return findings


def main():
    root = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else ".")
    files = tracked(root)
    marketplace = load_marketplace(root)
    published = {e.get("name") for e in marketplace.get("plugins", [])}

    findings = scan_private(root, files)
    findings += check_marketplace(root, files, marketplace)
    for directory in plugin_dirs(files):
        findings += check_plugin(root, files, directory, published)

    for finding in findings:
        print(finding)
    if findings:
        print(f"\n{len(findings)} finding(s). Fix them before publishing.", file=sys.stderr)
        return 1
    print("Publish check: no findings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
