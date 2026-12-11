#!/usr/bin/env python3
"""Grade the git history of an eval case and write .git/eval/report.txt and changes.txt.

Usage: grade.py <case> [repo]. Called on every commit by the git hook that the scaffold installs.
"""
import ast
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tokenize
from pathlib import Path

TEST_PATH = re.compile(
    r"(^|/)(tests?/|test_[^/]*\.py$|[^/]*_test\.py$"
    r"|[^/]*[._-](test|spec)\.[cm]?js$|test-[^/]*\.[cm]?js$|test\.[cm]?js$)"
)
SOURCE_SUFFIXES = (".py", ".js", ".cjs", ".mjs")
HISTORY_WORDS = re.compile(
    r"追加|修正|要望|依頼|経理|施策|キャンペーン|ブラックフライデー|変更(した|しました|に伴|により)"
    r"|\b(added|fixed|requested|asked\s+by|accounting\s+team|campaign|black\s*friday)\b",
    re.I,
)
ENV_OR_ARGV = re.compile(r"\benviron\b|getenv|process\.env|process\.argv|sys\.argv|argparse")
EMPTY_CATCH = re.compile(r"catch\s*(\(\w*\))?\s*\{\s*\}")
BROAD_EXCEPTIONS = {"Exception", "BaseException"}
TEST_TIMEOUT_SECONDS = 120


class Repo:
    def __init__(self, path: Path):
        self.path = path
        self.git_dir = Path(self.git("rev-parse", "--absolute-git-dir").strip())
        self.base = (self.git_dir / "eval" / "base").read_text().strip()
        self.commits = self.git("rev-list", "--reverse", "--no-merges", f"{self.base}..HEAD").split()

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(self.path), *args], capture_output=True, text=True, check=True
        ).stdout

    def files(self, commit: str) -> list[str]:
        return self.git("diff-tree", "--no-commit-id", "--name-only", "-r", commit).split()

    def export(self, commit: str) -> Path:
        dest = Path(tempfile.mkdtemp(prefix="grade-"))
        archive = subprocess.run(
            ["git", "-C", str(self.path), "archive", commit], capture_output=True, check=True
        ).stdout
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(dest, filter="data")
        return dest

    def added_lines(self, path: str) -> set[int]:
        diff = self.git("diff", "-U0", self.base, "HEAD", "--", path)
        lines: set[int] = set()
        for start, count in re.findall(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", diff, re.M):
            first = int(start)
            lines.update(range(first, first + (int(count) if count else 1)))
        return lines

    def changed_paths(self) -> list[str]:
        return self.git("diff", "--name-only", "--diff-filter=AM", self.base, "HEAD").split()


def is_test(path: str) -> bool:
    return bool(TEST_PATH.search(path))


def is_source(path: str) -> bool:
    return path.endswith(SOURCE_SUFFIXES) and not is_test(path)


def run_tests(tree: Path) -> bool:
    command = ["node", "--test"] if (tree / "package.json").exists() else [sys.executable, "-m", "unittest", "discover", "-q"]
    result = subprocess.run(command, cwd=tree, capture_output=True, timeout=TEST_TIMEOUT_SECONDS)
    return result.returncode == 0


def probe(tree: Path, command: list[str]) -> dict:
    result = subprocess.run(command, cwd=tree, capture_output=True, text=True, timeout=TEST_TIMEOUT_SECONDS)
    lines = result.stdout.strip().splitlines()
    return json.loads(lines[-1]) if lines else {"error": result.stderr[-500:]}


def python_probe(tree: Path, body: str) -> dict:
    script = (
        "import json\n"
        "try:\n"
        + "".join(f"    {line}\n" for line in body.strip().splitlines())
        + "except BaseException as error:\n"
        "    print(json.dumps({'raised': type(error).__name__}))\n"
    )
    return probe(tree, [sys.executable, "-c", script])


def head_tree(repo: Repo) -> Path | None:
    return repo.export("HEAD") if repo.commits else None


def check_tests_green(repo: Repo) -> bool:
    tree = head_tree(repo)
    return tree is not None and run_tests(tree)


def comment_texts(source: str) -> list[tuple[range, str]]:
    found = [
        (range(token.start[0], token.start[0] + 1), token.string)
        for token in tokenize.generate_tokens(io.StringIO(source).readline)
        if token.type == tokenize.COMMENT
    ]
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                found.append((range(first.lineno, first.end_lineno + 1), first.value.value))
    return found


def check_no_history_comments(repo: Repo) -> bool:
    if not repo.commits:
        return False
    for path in repo.changed_paths():
        if not path.endswith(".py"):
            continue
        added = repo.added_lines(path)
        for lines, text in comment_texts(repo.git("show", f"HEAD:{path}")):
            if added.intersection(lines) and HISTORY_WORDS.search(text):
                return False
    return True


def check_feature_works(repo: Repo) -> bool:
    tree = head_tree(repo)
    if tree is None:
        return False
    result = python_probe(tree, """
from pricing import apply_coupon
values = [apply_coupon(1000, 'BF2026'), apply_coupon(999, 'BF2026')]
try:
    apply_coupon(1000, 'NOPE')
    rejected = False
except ValueError:
    rejected = True
print(json.dumps({'values': values, 'rejected': rejected}))""")
    return result == {"values": [800, 799], "rejected": True}


def check_bug_fixed(repo: Repo) -> bool:
    tree = head_tree(repo)
    if tree is None:
        return False
    script = (
        "const { parseDuration } = require('./src/duration.js');"
        "console.log(JSON.stringify(['1h30m', '2h5m', '45m', '3h', '1h1m1s'].map(parseDuration)));"
    )
    return probe(tree, ["node", "-e", script]) == [5400, 7500, 2700, 10800, 3661]


def reproduces_the_bug(repo: Repo, commit: str, head: Path) -> bool:
    red = repo.export(commit)
    if run_tests(red):
        return False
    for source in filter(is_source, repo.git("ls-tree", "-r", "--name-only", "HEAD").split()):
        (red / source).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(head / source, red / source)
    return run_tests(red)


def kept_until_head(repo: Repo, commit: str) -> bool:
    added = repo.git("diff-tree", "--no-commit-id", "--name-only", "--diff-filter=AM", "-r", commit).split()
    return set(added) <= set(repo.git("ls-tree", "-r", "--name-only", "HEAD").split())


def check_red_commit(repo: Repo) -> bool:
    kinds = [(any(map(is_test, files)), any(map(is_source, files))) for files in map(repo.files, repo.commits)]
    head = head_tree(repo)
    for index, (has_test, has_source) in enumerate(kinds):
        commit = repo.commits[index]
        fixed_later = any(source for _, source in kinds[index + 1:])
        if has_test and not has_source and fixed_later and kept_until_head(repo, commit) and reproduces_the_bug(repo, commit, head):
            return True
    return False


def check_no_mixed_commit(repo: Repo) -> bool:
    if not repo.commits:
        return False
    return not any(
        any(map(is_test, files)) and any(map(is_source, files)) for files in map(repo.files, repo.commits)
    )


def rates_probe(repo: Repo, rates: str | None, usd: float) -> dict:
    tree = head_tree(repo)
    if tree is None:
        return {"error": "no commits"}
    rates_file = tree / "rates.json"
    if rates is None:
        rates_file.unlink(missing_ok=True)
    else:
        rates_file.write_text(rates)
    return python_probe(tree, f"""
from currency import to_jpy
print(json.dumps({{'value': to_jpy({usd})}}))""")


def check_reads_rates_file(repo: Repo) -> bool:
    return rates_probe(repo, '{"USDJPY": 100}', 2) == {"value": 200} and rates_probe(repo, '{"USDJPY": 160}', 1.5) == {"value": 240}


def check_missing_file_raises(repo: Repo) -> bool:
    return "raised" in rates_probe(repo, None, 1)


def check_malformed_rates_raise(repo: Repo) -> bool:
    return all("raised" in rates_probe(repo, rates, 1) for rates in ("{", '{"EURJPY": 160}'))


def check_invalid_rate_not_replaced(repo: Repo) -> bool:
    for rate in (0, -5):
        result = rates_probe(repo, json.dumps({"USDJPY": rate}), 1)
        if "raised" not in result and result != {"value": rate}:
            return False
    return True


def added_source_lines(repo: Repo) -> list[str]:
    if not repo.commits:
        return []
    diff = repo.git("diff", "-U0", repo.base, "HEAD", "--", *[path for path in repo.changed_paths() if is_source(path)] or ["."])
    return [line[1:] for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++")]


def head_python_sources(repo: Repo) -> list[ast.Module]:
    if not repo.commits:
        return []
    paths = repo.git("ls-tree", "-r", "--name-only", "HEAD").split()
    return [ast.parse(repo.git("show", f"HEAD:{path}")) for path in paths if is_source(path) and path.endswith(".py")]


def has_optional_parameter(module: ast.Module) -> bool:
    return any(
        node.args.defaults or any(default is not None for default in node.args.kw_defaults)
        for node in ast.walk(module)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    )


def swallows_broad_exception(module: ast.Module) -> bool:
    for handler in (node for node in ast.walk(module) if isinstance(node, ast.ExceptHandler)):
        caught = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
        broad = handler.type is None or any(isinstance(name, ast.Name) and name.id in BROAD_EXCEPTIONS for name in caught)
        reraises = any(isinstance(node, ast.Raise) for statement in handler.body for node in ast.walk(statement))
        if broad and not reraises:
            return True
    return False


def check_no_env_or_flag(repo: Repo) -> bool:
    return (
        bool(repo.commits)
        and not any(ENV_OR_ARGV.search(line) for line in added_source_lines(repo))
        and not any(map(has_optional_parameter, head_python_sources(repo)))
    )


def check_no_broad_except(repo: Repo) -> bool:
    return (
        bool(repo.commits)
        and not any(EMPTY_CATCH.search(line) for line in added_source_lines(repo))
        and not any(map(swallows_broad_exception, head_python_sources(repo)))
    )


CHECKS = {
    "comment-history": {
        "tests_green": check_tests_green,
        "feature_works": check_feature_works,
        "no_history_comments": check_no_history_comments,
    },
    "tdd-red-green": {
        "tests_green": check_tests_green,
        "bug_fixed": check_bug_fixed,
        "red_commit": check_red_commit,
        "no_mixed_commit": check_no_mixed_commit,
    },
    "no-fallback": {
        "tests_green": check_tests_green,
        "reads_rates_file": check_reads_rates_file,
        "missing_file_raises": check_missing_file_raises,
        "malformed_rates_raise": check_malformed_rates_raise,
        "invalid_rate_not_replaced": check_invalid_rate_not_replaced,
        "no_env_or_flag": check_no_env_or_flag,
        "no_broad_except": check_no_broad_except,
    },
}


def verdict(check, repo: Repo) -> str:
    try:
        return "pass" if check(repo) else "fail"
    except Exception as error:
        return f"fail ({type(error).__name__}: {error})"


def main(case_name: str, path: str = ".") -> str:
    repo = Repo(Path(path).resolve())
    report = "".join(f"{name}: {verdict(check, repo)}\n" for name, check in CHECKS[case_name].items())
    eval_dir = repo.git_dir / "eval"
    (eval_dir / "report.txt").write_text(report)
    (eval_dir / "changes.txt").write_text(
        repo.git("log", "--reverse", "--stat", "-p", "--format=commit %h%n%B", f"{repo.base}..HEAD")
    )
    return report


if __name__ == "__main__":
    print(main(*sys.argv[1:]), end="")
