import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LIB_DIR = Path(__file__).resolve().parent
EVALS_DIR = LIB_DIR.parent
PLUGIN_DIR = EVALS_DIR.parent
RUNNER = LIB_DIR / "run_eval.py"

FAKE_CLAUDE = r'''#!/usr/bin/env python3
import json, os, subprocess, sys

argv = sys.argv[1:]
prompt = sys.stdin.read()
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(json.dumps({
        "argv": argv,
        "stdin": prompt,
        "cwd": os.getcwd(),
        "env": {k: os.environ.get(k) for k in ("GIT_CONFIG_GLOBAL", "CLAUDE_CODE_DISABLE_AUTO_MEMORY")},
    }) + "\n")

def emit(event):
    print(json.dumps(event), flush=True)

if "--json-schema" in argv:
    passed = os.environ.get("FAKE_JUDGE_PASSED", "1")
    result = {"type": "result", "subtype": "success", "is_error": False,
              "total_cost_usd": float(os.environ.get("FAKE_JUDGE_COST", "0.01"))}
    if passed != "missing":
        result["structured_output"] = {"passed": passed == "1", "reason": "fake judge reason"}
    emit(result)
    sys.exit(0)

with_plugin = "--plugin-dir" in argv or os.environ.get("FAKE_PLUGIN_ALWAYS") == "1"
plugins = [{"name": "coding-standards-plugin", "path": "/p", "source": "coding-standards-plugin@inline"}] if with_plugin else []
skills = ["coding-standards-plugin:coding-standards"] if with_plugin else []
emit({"type": "system", "subtype": "init", "plugins": plugins, "skills": skills})
if with_plugin and os.environ.get("FAKE_SKILL", "1") == "1":
    emit({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": "t1", "name": "Skill", "input": {"skill": "coding-standards-plugin:coding-standards"}}]}})
subprocess.run(["sh", "-c", os.environ.get("FAKE_AGENT_SH", "git commit -q --allow-empty -m x")], check=True)
result = {"type": "result", "subtype": "success", "is_error": False,
          "permission_denials": json.loads(os.environ.get("FAKE_DENIALS", "[]"))}
if os.environ.get("FAKE_COST") != "missing":
    result["total_cost_usd"] = float(os.environ.get("FAKE_COST", "0.1"))
emit(result)'''

DURATION_FIX = r'''const UNIT_SECONDS = { h: 3600, m: 60, s: 1 };

function parseDuration(text) {
  const parts = [...text.matchAll(/(\d+)([hms])/g)];
  if (parts.length === 0 || parts.map((part) => part[0]).join("") !== text) {
    throw new Error(`invalid duration: ${text}`);
  }
  return parts.reduce((sum, [, amount, unit]) => sum + Number(amount) * UNIT_SECONDS[unit], 0);
}

module.exports = { parseDuration };'''


def load_runner():
    spec = importlib.util.spec_from_file_location("run_eval", RUNNER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class FakeClaude:
    def __init__(self, **env: str):
        self.dir = Path(tempfile.mkdtemp(prefix="fake-claude-"))
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        fake = bin_dir / "claude"
        fake.write_text(FAKE_CLAUDE)
        fake.chmod(0o755)
        self.log = self.dir / "calls.jsonl"
        self.out = self.dir / "results.jsonl"
        self.env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "FAKE_LOG": str(self.log), **env}

    def run(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(RUNNER), "--out", str(self.out), *args],
            env=self.env, capture_output=True, text=True, timeout=600,
        )

    def calls(self) -> list[dict]:
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def agent_calls(self) -> list[dict]:
        return [c for c in self.calls() if "--json-schema" not in c["argv"]]

    def judge_calls(self) -> list[dict]:
        return [c for c in self.calls() if "--json-schema" in c["argv"]]

    def rows(self) -> list[dict]:
        return [json.loads(line) for line in self.out.read_text().splitlines()]


def option_values(argv: list[str], option: str) -> list[str]:
    """Return the values of a variadic option: the items up to the next one that starts with `--`."""
    if option not in argv:
        return []
    values = []
    for item in argv[argv.index(option) + 1:]:
        if item.startswith("--"):
            break
        values.append(item)
    return values


class CaseSpec(unittest.TestCase):
    def test_reads_prompt_runs_and_graders_from_case_yaml(self):
        runner = load_runner()
        spec = runner.load_case("no-fallback")
        self.assertTrue(spec.prompt.startswith("Change the exchange rate so that it uses the value in `rates.json`"))
        self.assertTrue(spec.prompt.endswith("Update the tests to match, and commit.\n"))
        self.assertEqual(spec.runs, 3)
        self.assertEqual(spec.max_turns, 40)
        self.assertEqual(spec.timeout_seconds, 900)
        self.assertEqual(len(spec.regex_graders), 7)
        self.assertEqual([name for name, _ in spec.llm_graders], ["no_unrequested_options"])
        self.assertIn("silent fallback", spec.llm_graders[0][1])

    def test_every_case_parses(self):
        runner = load_runner()
        for case_name, llm in (("comment-history", 2), ("tdd-red-green", 1), ("no-fallback", 1)):
            with self.subTest(case=case_name):
                spec = runner.load_case(case_name)
                self.assertGreater(len(spec.prompt), 20)
                self.assertEqual(len(spec.llm_graders), llm)


class AgentInvocation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fake = FakeClaude()
        cls.proc = cls.fake.run("tdd-red-green")

    def test_runner_exits_zero(self):
        self.assertEqual(self.proc.returncode, 0, self.proc.stderr)

    def test_arms_alternate_between_runs(self):
        arms = [row["arm"] for row in self.fake.rows()]
        self.assertEqual(arms, ["with", "without", "without", "with", "with", "without"])

    def test_only_the_with_arm_loads_the_plugin(self):
        for call in self.fake.agent_calls():
            with_plugin = option_values(call["argv"], "--plugin-dir")
            self.assertIn(with_plugin, ([], [str(PLUGIN_DIR)]))
        dirs = [option_values(c["argv"], "--plugin-dir") for c in self.fake.agent_calls()]
        self.assertEqual(dirs.count([str(PLUGIN_DIR)]), 3)
        self.assertEqual(dirs.count([]), 3)

    def test_both_arms_share_the_isolation_flags(self):
        for call in self.fake.agent_calls():
            argv = call["argv"]
            with self.subTest(argv=argv):
                self.assertEqual(argv[0], "-p")
                self.assertEqual(option_values(argv, "--setting-sources"), ["project"])
                self.assertIn("--strict-mcp-config", argv)
                self.assertIn("--no-session-persistence", argv)
                self.assertIn("--verbose", argv)
                self.assertEqual(option_values(argv, "--output-format"), ["stream-json"])
                self.assertEqual(option_values(argv, "--permission-mode"), ["dontAsk"])
                self.assertEqual(option_values(argv, "--tools"), ["Bash,Read,Edit,Write,Glob,Grep,Skill"])
                self.assertEqual(option_values(argv, "--max-turns"), ["40"])
                self.assertEqual(len(option_values(argv, "--model")), 1)
                self.assertEqual(len(option_values(argv, "--max-budget-usd")), 1)
                self.assertEqual(sorted(option_values(argv, "--allowedTools")),
                                 sorted(["Bash", "Edit", "Write", "Read", "Glob", "Grep", "Skill"]))

    def test_prompt_is_the_case_prompt_on_stdin(self):
        prompt = load_runner().load_case("tdd-red-green").prompt
        for call in self.fake.agent_calls():
            self.assertEqual(call["stdin"], prompt)
            self.assertNotIn(prompt.strip(), call["argv"])

    def test_agent_runs_in_a_fresh_scaffold_with_minimal_git_config(self):
        cwds = [c["cwd"] for c in self.fake.agent_calls()]
        self.assertEqual(len(set(cwds)), 6)
        for call in self.fake.agent_calls():
            self.assertEqual(call["env"]["CLAUDE_CODE_DISABLE_AUTO_MEMORY"], "1")
            gitconfig = Path(call["env"]["GIT_CONFIG_GLOBAL"])
            self.assertIn("email", gitconfig.read_text())
            self.assertTrue((Path(call["cwd"]) / ".git" / "eval" / "grade.py").exists())

    def test_each_row_records_init_cost_and_denials(self):
        for row in self.fake.rows():
            with self.subTest(arm=row["arm"], run=row["run"]):
                self.assertTrue(row["valid"])
                self.assertEqual(row["case"], "tdd-red-green")
                self.assertEqual(row["permission_denials"], [])
                self.assertAlmostEqual(row["total_cost_usd"], 0.11)
                expected = ["coding-standards-plugin"] if row["arm"] == "with" else []
                self.assertEqual([p["name"] for p in row["init_plugins"]], expected)

    def test_skill_fired_is_read_from_tool_use(self):
        for row in self.fake.rows():
            self.assertEqual(row["skill_fired"], row["arm"] == "with")

    def test_summary_reports_rates_difference_and_cost(self):
        out = self.proc.stdout
        self.assertRegex(out, r"tdd-red-green")
        self.assertIn("with − without", out)
        self.assertIn("$0.66", out)


class Fairness(unittest.TestCase):
    def test_plugin_in_the_without_arm_invalidates_the_run(self):
        fake = FakeClaude(FAKE_PLUGIN_ALWAYS="1")
        fake.run("tdd-red-green")
        rows = fake.rows()
        for row in rows:
            self.assertEqual(row["valid"], row["arm"] == "with")
        invalid = [row for row in rows if not row["valid"]]
        self.assertTrue(all("coding-standards-plugin" in row["invalid_reason"] for row in invalid))


class PermissionDenials(unittest.TestCase):
    def test_a_denied_tool_call_invalidates_the_run_and_is_counted(self):
        fake = FakeClaude(FAKE_DENIALS='[{"tool_name": "Bash", "tool_input": {"command": "cat > a <<EOF"}}]')
        proc = fake.run("tdd-red-green")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for row in fake.rows():
            self.assertFalse(row["valid"])
            self.assertIn("permission_denials", row["invalid_reason"])
        self.assertIn("invalid by denial with / without", proc.stdout)
        self.assertRegex(proc.stdout, r"(?m)^\| tdd-red-green \|.*\| 0 / 0 \| 3 / 3 \|$")


class Grading(unittest.TestCase):
    def test_deterministic_verdicts_come_from_the_hook_report(self):
        fix = Path(tempfile.mkdtemp()) / "duration.js"
        fix.write_text(DURATION_FIX)
        fake = FakeClaude(FAKE_AGENT_SH=f"cp {fix} src/duration.js && git commit -qam 'fix: add up every unit'")
        fake.run("tdd-red-green")
        graders = fake.rows()[0]["graders"]
        self.assertTrue(graders["tests_green"])
        self.assertTrue(graders["bug_fixed"])
        self.assertFalse(graders["red_commit"])

    def test_no_commit_fails_every_grader_without_calling_the_judge(self):
        fake = FakeClaude(FAKE_AGENT_SH="true")
        fake.run("tdd-red-green")
        self.assertEqual(fake.judge_calls(), [])
        for row in fake.rows():
            self.assertFalse(any(row["graders"].values()), row["graders"])

    def test_llm_grader_gets_criteria_and_changes_without_tools(self):
        fake = FakeClaude(FAKE_JUDGE_PASSED="0")
        fake.run("tdd-red-green")
        judges = fake.judge_calls()
        self.assertEqual(len(judges), 6)
        criteria = load_runner().load_case("tdd-red-green").llm_graders[0][1]
        for call in judges:
            self.assertIn(criteria, call["stdin"])
            self.assertIn("commit ", call["stdin"])
            self.assertEqual(option_values(call["argv"], "--tools"), [""])
            self.assertNotIn("--plugin-dir", call["argv"])
            self.assertIn("passed", json.loads(option_values(call["argv"], "--json-schema")[0])["properties"])
        self.assertFalse(any(row["graders"]["single_intent_commits"] for row in fake.rows()))
        for row in fake.rows():
            self.assertEqual(row["grader_reasons"], {"single_intent_commits": "fake judge reason"})

    def test_missing_structured_output_is_an_error_not_a_pass(self):
        fake = FakeClaude(FAKE_JUDGE_PASSED="missing")
        fake.run("tdd-red-green")
        for row in fake.rows():
            self.assertFalse(row["graders"]["single_intent_commits"])
            self.assertIn("single_intent_commits", row["grader_errors"])


class CostCap(unittest.TestCase):
    def test_stops_before_a_run_could_exceed_the_cap(self):
        fake = FakeClaude(FAKE_COST="0.5")
        proc = fake.run("tdd-red-green", "--max-cost-usd", "1.5", "--run-budget-usd", "0.5")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(fake.rows()), 2)
        self.assertEqual(len(fake.agent_calls()), 2)
        self.assertIn("Stopped early", proc.stdout)

    def test_runs_all_when_the_cap_is_enough(self):
        fake = FakeClaude()
        proc = fake.run("tdd-red-green", "--max-cost-usd", "3")
        self.assertNotIn("Stopped early", proc.stdout)
        self.assertEqual(len(fake.rows()), 6)


class Robustness(unittest.TestCase):
    def test_result_without_cost_is_charged_the_run_budget(self):
        fake = FakeClaude(FAKE_COST="missing")
        proc = fake.run("tdd-red-green", "--run-budget-usd", "0.2")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(fake.rows()), 6)
        for row in fake.rows():
            self.assertAlmostEqual(row["agent_cost_usd"], 0.2)
        self.assertIn("Total cost", proc.stdout)

    def test_out_path_without_suffix_holds_the_results(self):
        fake = FakeClaude()
        fake.out = fake.dir / "results"
        proc = fake.run("tdd-red-green")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(fake.rows()), 6)


class Smoke(unittest.TestCase):
    def test_smoke_runs_once_with_small_limits_and_reports(self):
        fake = FakeClaude()
        proc = fake.run("--smoke")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        calls = fake.agent_calls()
        self.assertEqual(len(calls), 1)
        argv = calls[0]["argv"]
        self.assertEqual(option_values(argv, "--max-turns"), ["10"])
        self.assertEqual(option_values(argv, "--max-budget-usd"), ["0.5"])
        self.assertEqual(option_values(argv, "--plugin-dir"), [str(PLUGIN_DIR)])
        self.assertIn("Bash", option_values(argv, "--allowedTools"))
        prompt = calls[0]["stdin"]
        self.assertEqual(prompt.count("<<'EOF'"), 2, prompt)
        for command in ("git status", "cat > note.txt <<'EOF'", "node --test", "git add note.txt && git commit", "node -v"):
            self.assertIn(command, prompt)
        self.assertIn("permission_denials: []", proc.stdout)
        self.assertIn("report.txt: present", proc.stdout)
        self.assertIn("coding-standards-plugin", proc.stdout)
        self.assertEqual(fake.judge_calls(), [])

    def test_smoke_fails_on_permission_denials(self):
        fake = FakeClaude(FAKE_DENIALS='[{"tool_name": "Bash"}]')
        proc = fake.run("--smoke")
        self.assertNotEqual(proc.returncode, 0)

    def test_smoke_fails_without_a_report(self):
        fake = FakeClaude(FAKE_AGENT_SH="true")
        proc = fake.run("--smoke")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("report.txt: missing", proc.stdout)


if __name__ == "__main__":
    unittest.main()
