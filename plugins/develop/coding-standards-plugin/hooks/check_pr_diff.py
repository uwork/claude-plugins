#!/usr/bin/env python3
"""PreToolUse hook: right before `gh pr create`, check the whole diff and every commit going into the PR.

Day to day, the agent judges comments and commit granularity itself from the prompts
(references/comments.md, commits.md); this hook is only the final safety net.
It does not fire on `git push` (at most once per PR, by design, to keep findings infrequent).
It does not judge. It only detects and reports; the agent decides each time whether to fix or keep.
"""

import json
import os
import re
import sys
import traceback

sys.dont_write_bytecode = True  # do not create __pycache__ in the plugin directory
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from _gitcmd import find_git_subcommand, git, parse_segments, retried_after_denial, subcommand_index  # noqa: E402


# ---- Comment rule -------------------------------------------------------------

MIN_COMMENT_LINES = 3
MAX_COMMENT_RATIO = 0.20
MAX_COMMENT_RUN = 4
MAX_TRAILING_COMMENTS = 3
MAX_DOCSTRING_LINES = 8

TRIPLE_QUOTES = ('"""', "'''")

C_LIKE = (["//"], [("/*", "*/")])
HASH = (["#"], [])
PY = (["#"], [(TRIPLE_QUOTES[0], TRIPLE_QUOTES[0]), (TRIPLE_QUOTES[1], TRIPLE_QUOTES[1])])
DASH = (["--"], [("/*", "*/")])

SYNTAX = {
    ".ts": C_LIKE, ".tsx": C_LIKE, ".js": C_LIKE, ".jsx": C_LIKE, ".mjs": C_LIKE,
    ".cjs": C_LIKE, ".vue": C_LIKE, ".svelte": C_LIKE, ".java": C_LIKE, ".kt": C_LIKE,
    ".c": C_LIKE, ".h": C_LIKE, ".cpp": C_LIKE, ".hpp": C_LIKE, ".cs": C_LIKE,
    ".go": C_LIKE, ".rs": C_LIKE, ".swift": C_LIKE, ".scala": C_LIKE, ".php": C_LIKE,
    ".dart": C_LIKE, ".gradle": C_LIKE, ".groovy": C_LIKE,
    ".py": PY,
    ".rb": HASH, ".sh": HASH, ".bash": HASH, ".zsh": HASH, ".pl": HASH, ".r": HASH,
    ".tf": HASH, ".yaml": HASH, ".yml": HASH, ".toml": HASH,
    ".sql": DASH, ".lua": DASH,
}

SKIP_PATH = re.compile(
    r"(^|/)(node_modules|vendor|dist|build|\.next|\.venv|venv|__pycache__|migrations|generated)(/|$)"
)

ALLOW = re.compile(
    r"^\s*(eslint|prettier|biome|ts-|@ts-|tslint|stylelint|noqa|type:|pylint|mypy|flake8|ruff|"
    r"istanbul|c8|coverage|nolint|golint|shellcheck|pragma|SPDX|region|endregion|"
    r"TODO\([^)]+\)|FIXME\([^)]+\)|WORKAROUND[:：]|NOTE\([^)]+\))",
    re.I,
)

# The Japanese alternatives below match comments people write in Japanese; keep them.
DIFF_NOTE = re.compile(
    r"(ここから|ここまで|旧実装|旧処理|旧コード|新実装|従来は|変更点|変更履歴|対応前|対応後|"
    r"(追加|変更|修正|削除|置き換え)(した|しました|部分|箇所|済)|"
    r"\d{4}[-/年]\d{1,2}[-/月]\d{1,2}|"
    r"\b(added|changed|updated|modified|fixed|removed|was|previously|old|new)\b.*"
    r"\b(this|here|above|below|line|code|impl|version)\b)",
    re.I,
)

CODE_LIKE = re.compile(
    r"(^\s*(if|for|while|switch|return|def |class |function |const |let |var |import |from |"
    r"public |private |protected |async |await |print\(|console\.|System\.|puts |echo )"
    r"|[;{}]\s*$|=>|^\s*\}|^\s*<[a-zA-Z/])"
)

BANNER = re.compile(r"^[\s=\-*#~_+/]{8,}$")
BARE_TODO = re.compile(r"^\s*(TODO|FIXME|XXX|HACK)\s*[:：]?", re.I)


def find_trailing(line, prefix):
    """Return the position of a trailing comment outside string literals, or None."""
    quote = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in "\"'`":
            quote = ch
        elif line.startswith(prefix, i):
            return i if line[:i].strip() else None
        i += 1
    return None


def classify(lines, syntax):
    """Classify lines as comment / docstring / code / blank, with the comment text."""
    prefixes, blocks = syntax
    result = []
    open_block = None
    open_kind = "comment"

    for raw in lines:
        line = raw.rstrip("\n")
        stripped = line.strip()

        if open_block is not None:
            body = stripped
            if open_block in stripped:
                body = stripped.split(open_block)[0]
                open_block = None
            result.append((open_kind, body, line))
            continue

        if not stripped:
            result.append(("blank", "", line))
            continue

        matched = False
        for opener, closer in blocks:
            if not stripped.startswith(opener):
                continue
            kind = "docstring" if opener in TRIPLE_QUOTES else "comment"
            rest = stripped[len(opener):]
            if closer in rest:
                body = rest.split(closer)[0]
            else:
                body = rest
                open_block, open_kind = closer, kind
            result.append((kind, body, line))
            matched = True
            break
        if matched:
            continue

        hit = next((p for p in prefixes if stripped.startswith(p)), None)
        if hit:
            result.append(("comment", stripped[len(hit):].strip(), line))
            continue

        trailing = None
        for p in prefixes:
            pos = find_trailing(line, p)
            if pos is not None:
                trailing = line[pos + len(p):].strip()
                break
        result.append(("code+trailing" if trailing else "code", trailing or "", line))

    return result


def header_end(entries):
    """Return the end of the header comment at the top of a file (up to the first blank or code line)."""
    for i, (kind, _body, _raw) in enumerate(entries):
        if kind not in ("comment", "docstring"):
            return i
    return len(entries)


def detect_comment_findings(entries, offset, is_file_head):
    findings = []
    scanned = []
    counted = []
    code_count = 0
    trailing = []
    run = []
    docstring_run = []
    in_allowed_block = False
    head_end = header_end(entries) if is_file_head else 0

    def flush_run():
        if len(run) >= MAX_COMMENT_RUN:
            findings.append(
                f"L{run[0]}-L{run[-1]}: {len(run)} comment lines in a row (threshold {MAX_COMMENT_RUN} lines)"
            )
        run.clear()

    def flush_docstring():
        if len(docstring_run) > MAX_DOCSTRING_LINES:
            findings.append(
                f"L{docstring_run[0]}-L{docstring_run[-1]}: docstring is {len(docstring_run)} lines"
                f" (threshold {MAX_DOCSTRING_LINES} lines). Check whether it restates the signature or type annotations"
            )
        docstring_run.clear()

    for i, (kind, body, _raw) in enumerate(entries):
        lineno = (offset + i) if offset else (i + 1)

        if kind == "docstring":
            flush_run()
            in_allowed_block = False
            if i >= head_end:
                docstring_run.append(lineno)
            scanned.append((lineno, body))
            continue
        flush_docstring()

        if kind == "comment":
            if ALLOW.search(body):
                in_allowed_block = True
            scanned.append((lineno, body))
            if not in_allowed_block and i >= head_end:
                counted.append(lineno)
                run.append(lineno)
            continue

        in_allowed_block = False
        flush_run()
        if kind.startswith("code"):
            code_count += 1
        if kind == "code+trailing":
            trailing.append((lineno, body))
            scanned.append((lineno, body))

    flush_run()
    flush_docstring()

    for lineno, body in scanned:
        if not body or ALLOW.search(body):
            continue
        if BANNER.match(body):
            findings.append(f'L{lineno}: possible divider banner "{clip(body)}"')
            continue
        if DIFF_NOTE.search(body):
            findings.append(f'L{lineno}: possible change-history comment "{clip(body)}"')
        if CODE_LIKE.search(body):
            findings.append(f'L{lineno}: possible commented-out code "{clip(body)}"')
        if BARE_TODO.match(body):
            findings.append(f'L{lineno}: TODO without an owner "{clip(body)}"')

    total = len(counted) + code_count
    if total and len(counted) >= MIN_COMMENT_LINES:
        ratio = len(counted) / total
        if ratio > MAX_COMMENT_RATIO:
            findings.append(
                f"Density: {len(counted)} comment lines / {code_count} code lines = "
                f"{ratio:.0%} (threshold {MAX_COMMENT_RATIO:.0%})"
            )

    if len(trailing) >= MAX_TRAILING_COMMENTS:
        findings.append(
            f"{len(trailing)} trailing comments (threshold {MAX_TRAILING_COMMENTS})"
        )

    return dedupe(findings)


def dedupe(items):
    seen = set()
    out = []
    for x in items:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out


def clip(text, limit=48):
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit] + "…"


HUNK_HEADER = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


def iter_file_diffs(diff_text):
    """Split `git diff -U0` output into (path, [(new_lineno, added_line_text), ...]) per file."""
    files = []
    path = None
    added = None

    def flush():
        if path is not None and added:
            files.append((path, added))

    nl = None
    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            flush()
            path, added = None, []
            continue
        if line.startswith("+++ "):
            target = line[4:]
            path = None if target == "/dev/null" else target[2:]
            continue
        if added is None:
            continue
        m = HUNK_HEADER.match(line)
        if m:
            nl = int(m.group(1))
            continue
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+"):
            added.append((nl, line[1:]))
            nl += 1
    flush()
    return files


def consecutive_runs(flat):
    """Split a sequence of (lineno, text) into (start, [text, ...]) blocks of consecutive line numbers."""
    runs = []
    start, lines, prev = None, [], None
    for lineno, text in flat:
        if prev is not None and lineno != prev + 1:
            runs.append((start, lines))
            lines = []
        if not lines:
            start = lineno
        lines.append(text)
        prev = lineno
    if lines:
        runs.append((start, lines))
    return runs


def scan_comments(root, base):
    diff_text = git(["diff", "-U0", f"{base}...HEAD"], root)
    if not diff_text:
        return []
    findings = []
    for path, added in iter_file_diffs(diff_text):
        if SKIP_PATH.search(path):
            continue
        syntax = SYNTAX.get(os.path.splitext(path)[1].lower())
        if not syntax:
            continue
        for start, lines in consecutive_runs(added):
            entries = classify(lines, syntax)
            for f in detect_comment_findings(entries, start, start == 1):
                findings.append(f"{path}: {f}")
    return findings


# ---- Commit granularity rule --------------------------------------------------

MAX_FILES = 10
MAX_LINES = 400
MAX_KINDS = 3
MAX_MODULES = 3
MAX_BULLETS = 4

LOCK_FILES = {
    "package-lock.json", "pnpm-lock.yaml", "yarn.lock", "poetry.lock", "uv.lock",
    "Gemfile.lock", "go.sum", "Cargo.lock", "composer.lock", "Pipfile.lock",
    "flake.lock", "gradle.lockfile",
}
GENERATED = re.compile(
    r"(^|/)(dist|build|out|coverage|__snapshots__|\.next|node_modules)(/|$)"
    r"|\.min\.(js|css)$|\.snap$|\.pb\.go$|_pb2\.py$|\.generated\.[a-z]+$|\.lock$"
)
TEST = re.compile(
    r"(^|/)(tests?|spec|__tests__|e2e)(/|$)"
    r"|(^|/)test_[^/]+$|[._-](test|spec)\.[a-z]+$|_test\.[a-z]+$"
)
DOCS = re.compile(r"\.(md|mdx|rst|txt|adoc)$|(^|/)docs?(/|$)")
CI = re.compile(r"(^|/)(\.github|\.gitlab-ci\.yml|Jenkinsfile|\.circleci|\.buildkite)(/|$)")
CONFIG_FILE = re.compile(
    r"\.(json|ya?ml|toml|ini|cfg|conf|properties|env)$"
    r"|(^|/)(Dockerfile|Makefile|\.env[^/]*|\.gitignore|\.editorconfig)$|\.tf$"
)

CONVENTIONAL = re.compile(
    r"^(feat|fix|refactor|test|docs|chore|perf|style|build|ci|revert)\s*(\([^)]*\))?\s*!?:",
    re.I | re.M,
)
# The Japanese alternatives match subjects people write in Japanese; keep them.
CONJUNCTION = re.compile(r"(および|及び|ならびに|並びに|あわせて|併せて|ついでに|同時に|\band\b|、かつ)", re.I)

KIND_LABEL = {
    "source": "product code",
    "test": "tests",
    "docs": "docs",
    "config": "config",
    "ci": "CI",
}


def classify_path(path):
    name = os.path.basename(path)
    if name in LOCK_FILES or GENERATED.search(path):
        return "generated"
    if TEST.search(path):
        return "test"
    if CI.search(path):
        return "ci"
    if DOCS.search(path):
        return "docs"
    if CONFIG_FILE.search(path):
        return "config"
    return "source"


def module_of(path):
    parts = path.split("/")
    return "/".join(parts[:2]) if len(parts) > 2 else (parts[0] if len(parts) > 1 else ".")


def inspect_commit(rows, message):
    findings = []
    kinds = {}
    churn = 0
    modules = set()

    for path, lines in rows:
        kind = classify_path(path)
        kinds.setdefault(kind, []).append(path)
        if kind == "generated":
            continue
        churn += lines
        if kind == "source":
            modules.add(module_of(path))

    reviewed = [p for k, paths in kinds.items() if k != "generated" for p in paths]

    if len(reviewed) > MAX_FILES:
        findings.append(
            f"File count {len(reviewed)} (threshold {MAX_FILES})"
            f": {', '.join(reviewed[:6])}{' …' if len(reviewed) > 6 else ''}"
        )
    if churn > MAX_LINES:
        findings.append(f"Changed lines {churn} (threshold {MAX_LINES}, generated files excluded)")

    present = [k for k in KIND_LABEL if k in kinds]
    if len(present) >= MAX_KINDS:
        findings.append(
            "Mixed kinds: " + " + ".join(KIND_LABEL[k] for k in present)
            + f" ({len(present)} kinds, threshold {MAX_KINDS})"
        )
    elif "test" in kinds and "source" in kinds:
        findings.append(
            "Tests and product code are in the same commit"
            " (the TDD rule splits them: Red and Green go in separate commits)"
        )

    if len(modules) >= MAX_MODULES:
        findings.append(
            f"Spans {len(modules)} modules (threshold {MAX_MODULES})"
            f": {', '.join(sorted(modules))}"
        )

    findings.extend(inspect_message(message))
    return findings


def inspect_message(message):
    findings = []
    if not message.strip():
        return findings

    types = {m.group(1).lower() for m in CONVENTIONAL.finditer(message)}
    if len(types) >= 2:
        findings.append(f"Commit message mixes several types: {', '.join(sorted(types))}")

    subject = message.splitlines()[0] if message.splitlines() else ""
    hit = CONJUNCTION.search(subject)
    if hit:
        findings.append(f'Subject joins several changes with "{hit.group(1)}": {subject[:60]}')

    bullets = sum(1 for line in message.splitlines() if re.match(r"\s*[-*・]\s+\S", line))
    if bullets >= MAX_BULLETS:
        findings.append(
            f"Message has {bullets} bullet points (threshold {MAX_BULLETS}). "
            "The commit may hold several changes"
        )
    return findings


def commit_numstat(root, commit):
    out = git(["show", "--numstat", "--format=", "-r", commit], root)
    rows = []
    for line in (out or "").splitlines():
        parts = line.split("\t")
        if len(parts) < 3:
            continue
        added, deleted, path = parts
        churn = 0 if added == "-" else int(added) + int(deleted or 0)
        rows.append((path, churn))
    return rows


def scan_commits(root, base):
    out = git(["log", "--no-merges", "--format=%H", "--reverse", f"{base}..HEAD"], root)
    findings = []
    for commit_hash in (out or "").split():
        rows = commit_numstat(root, commit_hash)
        message = git(["log", "-1", "--format=%B", commit_hash], root) or ""
        subject = message.splitlines()[0] if message.splitlines() else commit_hash[:7]
        for f in inspect_commit(rows, message):
            findings.append(f"{commit_hash[:7]} {subject}: {f}")
    return findings


# ---- Hook ---------------------------------------------------------------------


def pick_base(root):
    """Return the origin default branch the PR is compared against, or None."""
    out = git(["for-each-ref", "--format=%(refname:short)", "refs/remotes/origin"], root)
    refs = set((out or "").split())
    return next((ref for ref in ("origin/main", "origin/master") if ref in refs), None)


def is_pr_create(segments):
    for seg in segments:
        if not seg or os.path.basename(seg[0]) != "gh":
            continue
        index = subcommand_index(seg)
        if index is None:
            continue
        if seg[index] == "pr" and seg[index + 1:index + 2] == ["create"]:
            return True
    return False


def build_reason(findings):
    body = "\n".join(f"- {f}" for f in findings)
    return (
        "[coding-standards] The diff of this PR may break the comment rule or commit granularity.\n"
        f"{body}\n\n"
        "This is the final safety net, assuming the decision flows in references/comments.md and "
        "references/commits.md were followed day to day. Check each finding and choose one:\n"
        "(a) Fix it: delete or rewrite the comment, or rebuild the commits to split them (the default)\n"
        "(b) Leave it: a false positive, or a valid reason it cannot be split. Write the reason in your reply to the user, "
        "then run the same command again without changing the commits. A second run on the same commits is not blocked\n\n"
        "Detection is mechanical, not a correct judgment. If you choose (b), always give the user the reason."
    )


def main():
    payload = json.load(sys.stdin)
    command = (payload.get("tool_input") or {}).get("command") or ""
    if not command:
        return

    segments = parse_segments(command)
    if segments is None or not is_pr_create(segments):
        return

    # PreToolUse input always has cwd. Without it the input is broken, so raise KeyError
    # instead of filling in a default (the except at the process boundary logs it to stderr).
    root = git(["rev-parse", "--show-toplevel"], payload["cwd"])
    if not root:
        return
    root = root.strip()

    base = pick_base(root)
    if not base:
        return

    findings = [f"[comment] {f}" for f in scan_comments(root, base)]
    findings += [f"[commit] {f}" for f in scan_commits(root, base)]
    if not findings or retried_after_denial(root, "pr-diff", base):
        return

    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": build_reason(findings),
        }
    }, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # A hook failure must not block PR creation (permanent, since this is a process boundary).
        # The caught exception goes to stderr. With exit 0, stderr is not passed to Claude
        # but stays in the debug log, so the failure is not silent.
        traceback.print_exc(file=sys.stderr)
