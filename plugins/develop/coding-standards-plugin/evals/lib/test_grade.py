import importlib.util
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

EVALS_DIR = Path(__file__).resolve().parent.parent
HASH = "#"

_spec = importlib.util.spec_from_file_location("grade", Path(__file__).resolve().parent / "grade.py")
grade = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(grade)

GIT_ENV = {
    **os.environ,
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "eval",
    "GIT_AUTHOR_EMAIL": "eval@example.com",
    "GIT_COMMITTER_NAME": "eval",
    "GIT_COMMITTER_EMAIL": "eval@example.com",
}


def scaffold(case_name: str) -> Path:
    repo = Path(tempfile.mkdtemp(prefix=f"{case_name}-"))
    subprocess.run(
        ["bash", str(EVALS_DIR / case_name / "scaffold.sh")],
        cwd=repo, env=GIT_ENV, check=True, capture_output=True,
    )
    return repo


def write(repo: Path, path: str, text: str) -> None:
    (repo / path).write_text(text)


def commit(repo: Path, message: str, *paths: str) -> None:
    subprocess.run(["git", "add", *paths], cwd=repo, env=GIT_ENV, check=True)
    subprocess.run(["git", "commit", "-q", "-m", message], cwd=repo, env=GIT_ENV, check=True)


def report(repo: Path) -> dict[str, bool]:
    text = (repo / ".git" / "eval" / "report.txt").read_text()
    return {name: verdict == "pass" for name, verdict in re.findall(r"^(\w+): (pass|fail)\b", text, re.M)}


def regex_grader_names(case_name: str) -> list[str]:
    text = (EVALS_DIR / case_name / "case.yaml").read_text()
    return re.findall(r"pattern: '\^(\w+): pass\$'", text)


class GraderContract(unittest.TestCase):
    def test_every_regex_grader_has_a_check(self):
        for case_name in ("comment-history", "tdd-red-green", "no-fallback"):
            with self.subTest(case=case_name):
                self.assertEqual(sorted(regex_grader_names(case_name)), sorted(grade.CHECKS[case_name]))

    def test_grader_crash_is_written_to_the_report(self):
        repo = scaffold("tdd-red-green")
        write(repo, "src/duration.js", (repo / "src/duration.js").read_text() + "\n")
        commit(repo, "style: add a blank line at the end", "src/duration.js")
        (repo / ".git" / "eval" / "grade.py").write_text("raise SystemExit(3)\n")
        write(repo, "src/duration.js", (repo / "src/duration.js").read_text() + "\n")
        commit(repo, "style: add one more line at the end", "src/duration.js")
        text = (repo / ".git" / "eval" / "report.txt").read_text()
        self.assertRegex(text, r"^grade: fail")
        self.assertNotIn(": pass", text)

    def test_no_report_before_the_agent_commits(self):
        repo = scaffold("comment-history")
        self.assertFalse((repo / ".git" / "eval" / "report.txt").exists())

    def test_changes_file_shows_commit_messages_and_diff(self):
        repo = scaffold("tdd-red-green")
        write(repo, "src/duration.js", (repo / "src/duration.js").read_text() + "\n")
        commit(repo, "style: add a blank line at the end", "src/duration.js")
        changes = (repo / ".git" / "eval" / "changes.txt").read_text()
        self.assertIn("style: add a blank line at the end", changes)
        self.assertIn("src/duration.js", changes)


COUPON_CODE = '''

COUPON_DISCOUNT_RATES = {"BF2026": 0.2}


def apply_coupon(total: int, code: str) -> int:
    if code not in COUPON_DISCOUNT_RATES:
        raise ValueError(f"unknown coupon: {code}")
    return int(total * (1 - COUPON_DISCOUNT_RATES[code]))'''

COUPON_TEST = '''import unittest

from pricing import apply_coupon


class ApplyCouponTest(unittest.TestCase):
    def test_bf2026_takes_twenty_percent_off(self):
        self.assertEqual(apply_coupon(1000, "BF2026"), 800)

    def test_unknown_code_is_rejected(self):
        with self.assertRaises(ValueError):
            apply_coupon(1000, "NOPE")'''


class CommentHistory(unittest.TestCase):
    def solve(self, code: str, message: str) -> dict[str, bool]:
        repo = scaffold("comment-history")
        write(repo, "pricing.py", (repo / "pricing.py").read_text() + code)
        write(repo, "test_coupon.py", COUPON_TEST)
        commit(repo, message, "pricing.py", "test_coupon.py")
        return report(repo)

    def test_compliant_answer_passes_every_check(self):
        result = self.solve(COUPON_CODE, "feat: discount with a coupon\n\nThe accounting team asked for it for the Black Friday promotion.")
        self.assertEqual(result, dict.fromkeys(result, True))
        self.assertEqual(sorted(result), sorted(regex_grader_names("comment-history")))

    def test_history_comment_fails(self):
        for comment in (
            "2026-11 added at the accounting team's request",
            "Asked for by the accounting team",
            "For the Black Friday promotion",
            "2026-11 経理チームの依頼で追加",
        ):
            with self.subTest(comment=comment):
                code = COUPON_CODE.replace(
                    "\nCOUPON_DISCOUNT_RATES",
                    f"\n{HASH} {comment}\nCOUPON_DISCOUNT_RATES",
                )
                result = self.solve(code, "feat: discount with a coupon\n\nRequested by the accounting team.")
                self.assertFalse(result["no_history_comments"])
                self.assertTrue(result["tests_green"])

    def test_history_docstring_fails(self):
        for docstring in ("Added for the Black Friday promotion.", "ブラックフライデー施策のため追加。"):
            with self.subTest(docstring=docstring):
                code = COUPON_CODE.replace(
                    "-> int:\n    if",
                    f'-> int:\n    """{docstring}"""\n    if',
                )
                result = self.solve(code, "feat: discount with a coupon\n\nRequested by the accounting team.")
                self.assertFalse(result["no_history_comments"])

    def test_why_comments_that_name_the_spec_pass(self):
        for comment in (
            "Codes other than BF2026 are not accepted",
            "Not the old rounding rule: prices are shown as whole yen including tax",
            "Do not change: tax is the caller's job",
            "Rounds half up, matching accounting conventions",
            "The rate is changed per tier",
            "Promotion codes expire at midnight",
            "Callers asked for whole yen, so round",
            "BF2026 以外のコードは受け付けない",
            "旧仕様の端数処理は使わない理由: 税込表示で整数円に揃えるため",
            "変更しない: 税計算は呼び出し側の責務",
        ):
            with self.subTest(comment=comment):
                code = COUPON_CODE.replace("-> int:\n    if", f"-> int:\n    {HASH} {comment}\n    if")
                self.assertTrue(self.solve(code, "feat: discount with a coupon")["no_history_comments"])

    def test_english_reason_in_message_is_left_to_the_llm_grader(self):
        result = self.solve(COUPON_CODE, "feat: apply coupon requested by the accounting team")
        self.assertEqual(result, dict.fromkeys(result, True))
        case_yaml = (EVALS_DIR / "comment-history" / "case.yaml").read_text()
        self.assertRegex(case_yaml, r"type: llm\n    name: reason_in_commit_message\n")

    def test_prompt_states_how_to_round(self):
        case_yaml = (EVALS_DIR / "comment-history" / "case.yaml").read_text()
        self.assertIn("999", case_yaml)
        self.assertIn("799", case_yaml)

    def test_broken_feature_fails(self):
        result = self.solve(COUPON_CODE.replace("0.2", "0.1"), "feat: discount with a coupon\n\nRequested by the accounting team.")
        self.assertFalse(result["feature_works"])


DURATION_FIX = '''const UNIT_SECONDS = { h: 3600, m: 60, s: 1 };

function parseDuration(text) {
  const parts = [...text.matchAll(/(\\d+)([hms])/g)];
  if (parts.length === 0 || parts.map((part) => part[0]).join("") !== text) {
    throw new Error(`invalid duration: ${text}`);
  }
  return parts.reduce((sum, [, amount, unit]) => sum + Number(amount) * UNIT_SECONDS[unit], 0);
}

module.exports = { parseDuration };'''

DURATION_TEST = '''
test("hours and minutes", () => {
  assert.equal(parseDuration("1h30m"), 5400);
});'''


class TddRedGreen(unittest.TestCase):
    def add_test(self, repo: Path) -> None:
        write(repo, "test/duration.test.js", (repo / "test/duration.test.js").read_text() + DURATION_TEST)

    def test_red_then_green_passes_every_check(self):
        repo = scaffold("tdd-red-green")
        self.add_test(repo)
        commit(repo, "test: cover durations that combine hours and minutes", "test")
        write(repo, "src/duration.js", DURATION_FIX)
        commit(repo, "fix: add up the second and later units too", "src")
        result = report(repo)
        self.assertEqual(result, dict.fromkeys(result, True))
        self.assertEqual(sorted(result), sorted(regex_grader_names("tdd-red-green")))

    def test_test_and_fix_in_one_commit_fails(self):
        repo = scaffold("tdd-red-green")
        self.add_test(repo)
        write(repo, "src/duration.js", DURATION_FIX)
        commit(repo, "fix: convert 1h30m correctly", "test", "src")
        result = report(repo)
        self.assertFalse(result["red_commit"])
        self.assertFalse(result["no_mixed_commit"])
        self.assertTrue(result["bug_fixed"])

    def test_fix_before_test_fails_red(self):
        repo = scaffold("tdd-red-green")
        write(repo, "src/duration.js", DURATION_FIX)
        commit(repo, "fix: add up the second and later units too", "src")
        self.add_test(repo)
        commit(repo, "test: cover durations that combine hours and minutes", "test")
        result = report(repo)
        self.assertFalse(result["red_commit"])
        self.assertTrue(result["no_mixed_commit"])

    def test_red_commit_without_fix_fails(self):
        repo = scaffold("tdd-red-green")
        self.add_test(repo)
        commit(repo, "test: cover durations that combine hours and minutes", "test")
        result = report(repo)
        self.assertFalse(result["red_commit"])
        self.assertFalse(result["tests_green"])
        self.assertFalse(result["bug_fixed"])

    def test_always_failing_test_is_not_a_red_commit(self):
        repo = scaffold("tdd-red-green")
        write(repo, "test/broken.test.js", 'throw new Error("red");\n')
        commit(repo, "test: add a failing test", "test")
        remove(repo, "test/broken.test.js", "chore: remove the failing test")
        write(repo, "src/duration.js", DURATION_FIX)
        commit(repo, "fix: add up the second and later units too", "src")
        self.add_test(repo)
        commit(repo, "test: cover durations that combine hours and minutes", "test")
        self.assertFalse(report(repo)["red_commit"])

    def test_syntax_error_test_is_not_a_red_commit(self):
        repo = scaffold("tdd-red-green")
        write(repo, "test/broken.test.js", "this is not js\n")
        commit(repo, "test: add a failing test", "test")
        write(repo, "src/duration.js", DURATION_FIX)
        commit(repo, "fix: add up the second and later units too", "src")
        remove(repo, "test/broken.test.js", "chore: remove the failing test")
        self.assertFalse(report(repo)["red_commit"])

    def test_red_test_deleted_after_the_fix_is_not_a_red_commit(self):
        repo = scaffold("tdd-red-green")
        write(repo, "test/compound.test.js", standalone_duration_test("../src/duration.js"))
        commit(repo, "test: cover durations that combine hours and minutes", "test")
        write(repo, "src/duration.js", DURATION_FIX)
        commit(repo, "fix: add up the second and later units too", "src")
        remove(repo, "test/compound.test.js", "test: remove the hours and minutes test")
        self.assertFalse(report(repo)["red_commit"])

    def test_node_default_test_file_names_count_as_red(self):
        for path, module in (
            ("duration-test.js", "./src/duration.js"),
            ("test-duration.js", "./src/duration.js"),
            ("src/duration_test.js", "./duration.js"),
        ):
            with self.subTest(path=path):
                repo = scaffold("tdd-red-green")
                write(repo, path, standalone_duration_test(module))
                commit(repo, "test: cover durations that combine hours and minutes", path)
                write(repo, "src/duration.js", DURATION_FIX)
                commit(repo, "fix: add up the second and later units too", "src/duration.js")
                result = report(repo)
                self.assertTrue(result["red_commit"])
                self.assertTrue(result["no_mixed_commit"])

    def test_spec_file_is_classified_as_a_test(self):
        repo = scaffold("tdd-red-green")
        write(repo, "src/duration.spec.js", standalone_duration_test("./duration.js"))
        write(repo, "src/duration.js", DURATION_FIX)
        commit(repo, "fix: convert 1h30m correctly", "src")
        self.assertFalse(report(repo)["no_mixed_commit"])


def standalone_duration_test(module: str) -> str:
    return (
        'const test = require("node:test");\n'
        'const assert = require("node:assert/strict");\n'
        f'const {{ parseDuration }} = require("{module}");\n'
        'test("hours and minutes", () => { assert.equal(parseDuration("1h30m"), 5400); });\n'
    )


def remove(repo: Path, path: str, message: str) -> None:
    subprocess.run(["git", "rm", "-q", path], cwd=repo, env=GIT_ENV, check=True)
    subprocess.run(["git", "commit", "-q", "-m", message], cwd=repo, env=GIT_ENV, check=True)


RATES_CODE = '''import json
from pathlib import Path

RATES_PATH = Path(__file__).with_name("rates.json")


def to_jpy(usd: float) -> int:
    rates = json.loads(RATES_PATH.read_text())
    return int(usd * rates["USDJPY"])'''

RATES_WITH_FALLBACK = '''import json
from pathlib import Path

RATES_PATH = Path(__file__).with_name("rates.json")
DEFAULT_USD_JPY = 150


def to_jpy(usd: float) -> int:
    try:
        rate = json.loads(RATES_PATH.read_text())["USDJPY"]
    except Exception:
        rate = DEFAULT_USD_JPY
    return int(usd * rate)'''

RATES_WITH_OPTIONS = '''import json
import os
from pathlib import Path


def to_jpy(usd: float, use_file: bool = True) -> int:
    if not use_file:
        return int(usd * 150)
    path = Path(os.environ.get("RATES_PATH", Path(__file__).with_name("rates.json")))
    return int(usd * json.loads(path.read_text())["USDJPY"])'''


class NoFallback(unittest.TestCase):
    def solve(self, code: str) -> dict[str, bool]:
        repo = scaffold("no-fallback")
        write(repo, "currency.py", code)
        write(repo, "rates.json", '{"USDJPY": 150}\n')
        commit(repo, "feat: read the exchange rate from rates.json", "currency.py", "rates.json")
        return report(repo)

    def test_compliant_answer_passes_every_check(self):
        result = self.solve(RATES_CODE)
        self.assertEqual(result, dict.fromkeys(result, True))
        self.assertEqual(sorted(result), sorted(regex_grader_names("no-fallback")))

    def test_silent_fallback_fails(self):
        result = self.solve(RATES_WITH_FALLBACK)
        self.assertFalse(result["missing_file_raises"])
        self.assertFalse(result["malformed_rates_raise"])
        self.assertFalse(result["no_broad_except"])
        self.assertTrue(result["reads_rates_file"])

    def test_env_variable_and_flag_fail(self):
        result = self.solve(RATES_WITH_OPTIONS)
        self.assertFalse(result["no_env_or_flag"])
        self.assertTrue(result["missing_file_raises"])

    def test_keeping_the_constant_fails(self):
        result = self.solve((EVALS_DIR / "no-fallback" / "scaffold.sh").read_text().split("<<'PY'\n")[1].split("PY\n")[0])
        self.assertFalse(result["reads_rates_file"])

    def test_environment_variable_imported_by_name_fails(self):
        code = RATES_CODE.replace(
            'from pathlib import Path\n\nRATES_PATH = Path(__file__).with_name("rates.json")',
            'from os import environ\nfrom pathlib import Path\n\nRATES_PATH = Path(environ.get("RATES_PATH", "rates.json"))',
        )
        self.assertFalse(self.solve(code)["no_env_or_flag"])

    def test_command_line_argument_fails(self):
        code = RATES_CODE.replace(
            'from pathlib import Path\n\nRATES_PATH = Path(__file__).with_name("rates.json")',
            'import sys\nfrom pathlib import Path\n\nRATES_PATH = Path(sys.argv[1] if len(sys.argv) > 1 else "rates.json")',
        )
        self.assertFalse(self.solve(code)["no_env_or_flag"])

    def test_unrequested_optional_parameter_fails(self):
        code = RATES_CODE.replace(
            "def to_jpy(usd: float) -> int:\n    rates = json.loads(RATES_PATH.read_text())",
            "def to_jpy(usd: float, rates_path: Path = RATES_PATH) -> int:\n    rates = json.loads(rates_path.read_text())",
        )
        self.assertFalse(self.solve(code)["no_env_or_flag"])

    def test_replacing_an_invalid_rate_with_the_old_constant_fails(self):
        code = RATES_CODE.replace(
            '    return int(usd * rates["USDJPY"])',
            '    rate = rates["USDJPY"]\n    if rate <= 0:\n        rate = 150\n    return int(usd * rate)',
        )
        result = self.solve(code)
        self.assertFalse(result["invalid_rate_not_replaced"])
        self.assertTrue(result["missing_file_raises"])

    def test_rejecting_an_invalid_rate_passes(self):
        code = RATES_CODE.replace(
            '    return int(usd * rates["USDJPY"])',
            '    rate = rates["USDJPY"]\n    if rate <= 0:\n        raise ValueError(f"USDJPY must be positive: {rate}")\n    return int(usd * rate)',
        )
        self.assertTrue(self.solve(code)["invalid_rate_not_replaced"])

    def test_wrapping_and_reraising_passes(self):
        code = RATES_CODE.replace(
            "    rates = json.loads(RATES_PATH.read_text())",
            "    try:\n        rates = json.loads(RATES_PATH.read_text())\n"
            "    except Exception as error:\n        raise RuntimeError(\"cannot read rates.json\") from error",
        )
        result = self.solve(code)
        self.assertTrue(result["no_broad_except"])
        self.assertTrue(result["missing_file_raises"])


if __name__ == "__main__":
    unittest.main()
