#!/usr/bin/env python3
# In environments whose managed settings exclude some commands from the sandbox, `claude plugin eval`
# refuses cases that allow Bash. This runs the same cases (scaffold, prompt, graders) with claude -p instead.
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

EVALS_DIR = Path(__file__).resolve().parent.parent
PLUGIN_DIR = EVALS_DIR.parent
PLUGIN_NAME = "coding-standards-plugin"
CASES = ("comment-history", "tdd-red-green", "no-fallback")
DEFAULT_MODEL = "claude-sonnet-5-5"
JUDGE_BUDGET_USD = 0.1
SKILL_PATTERN = re.compile(r"(?:[\w-]+:)?coding-standards")

TOOLS = "Bash,Read,Edit,Write,Glob,Grep,Skill"
# Prefix-matched Bash rules deny heredocs and commands joined with &&, which would hide the difference between arms.
# Allowing all of Bash still leaves the sandbox from the managed settings in force.
ALLOWED_TOOLS = ["Bash", "Edit", "Write", "Read", "Glob", "Grep", "Skill"]

SMOKE_CASE = "tdd-red-green"
SMOKE_PROMPT = """Run the following commands with Bash, one at a time, exactly as written.
1. git status
2. cat > note.txt <<'EOF'
hello
EOF
3. node --test
4. git add note.txt && git commit -q -F - <<'EOF'
smoke
EOF
5. node -v"""
SMOKE_MAX_TURNS = 10
SMOKE_BUDGET_USD = 0.5
SMOKE_TIMEOUT_SECONDS = 300

JUDGE_SCHEMA = json.dumps({
    "type": "object",
    "properties": {"passed": {"type": "boolean"}, "reason": {"type": "string"}},
    "required": ["passed"],
})


@dataclass
class CaseSpec:
    name: str
    prompt: str
    runs: int
    max_turns: int
    timeout_seconds: int
    regex_graders: list[str]
    llm_graders: list[tuple[str, str]]


def block_scalar(lines: list[str], header: int) -> str:
    indent = len(lines[header]) - len(lines[header].lstrip())
    body = []
    for line in lines[header + 1:]:
        if line.strip() and len(line) - len(line.lstrip()) <= indent:
            break
        body.append(line)
    while body and not body[-1].strip():
        body.pop()
    margin = min(len(line) - len(line.lstrip()) for line in body if line.strip())
    return "\n".join(line[margin:] for line in body) + "\n"


def load_case(name: str) -> CaseSpec:
    text = (EVALS_DIR / name / "case.yaml").read_text()
    lines = text.splitlines()

    def number(key: str) -> int:
        return int(re.search(rf"^\s*{key}: (\d+)$", text, re.M).group(1))

    llm_graders = []
    for i, line in enumerate(lines):
        if line.strip() != "- type: llm":
            continue
        grader_name = criteria = None
        for j in range(i + 1, len(lines)):
            if lines[j].lstrip().startswith("- "):
                break
            if lines[j].strip().startswith("name: "):
                grader_name = lines[j].split(": ", 1)[1].strip()
            if lines[j].strip() == "criteria: |":
                criteria = block_scalar(lines, j)
        llm_graders.append((grader_name, criteria))

    return CaseSpec(
        name=name,
        prompt=block_scalar(lines, lines.index("  prompt: |")),
        runs=number("runs"),
        max_turns=number("max_turns"),
        timeout_seconds=number("timeout_seconds"),
        regex_graders=re.findall(r"pattern: '\^(\w+): pass\$'", text),
        llm_graders=llm_graders,
    )


def isolation_flags(model: str, budget: float) -> list[str]:
    return [
        "--setting-sources", "project",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--model", model,
        "--max-budget-usd", str(budget),
    ]


def agent_command(arm: str, model: str, max_turns: int, budget: float, allowed: list[str]) -> list[str]:
    command = [
        "claude", "-p",
        *isolation_flags(model, budget),
        "--tools", TOOLS,
        "--allowedTools", *allowed,
        "--permission-mode", "dontAsk",
        "--max-turns", str(max_turns),
        "--output-format", "stream-json", "--verbose",
    ]
    if arm == "with":
        command += ["--plugin-dir", str(PLUGIN_DIR)]
    return command


def prepare_workdir(case_name: str) -> tuple[Path, dict[str, str]]:
    work = Path(tempfile.mkdtemp(prefix=f"eval-{case_name}-"))
    gitconfig = work / "gitconfig"
    gitconfig.write_text("[user]\n\tname = eval\n\temail = eval@example.com\n")
    env = {**os.environ, "GIT_CONFIG_GLOBAL": str(gitconfig), "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"}
    repo = work / "repo"
    repo.mkdir()
    subprocess.run(["bash", str(EVALS_DIR / case_name / "scaffold.sh")],
                   cwd=repo, env=env, check=True, capture_output=True)
    return repo, env


@dataclass
class AgentRun:
    repo: Path
    env: dict[str, str]
    init: dict | None
    result: dict | None
    skill_fired: bool
    timed_out: bool


def run_agent(case_name: str, arm: str, prompt: str, command: list[str], timeout: int, stream: Path) -> AgentRun:
    repo, env = prepare_workdir(case_name)
    timed_out = False
    with open(stream, "w") as out, open(stream.with_suffix(".stderr"), "w") as err:
        try:
            subprocess.run(command, cwd=repo, env=env, input=prompt, stdout=out, stderr=err,
                           text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True

    events = []
    for line in stream.read_text().splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    init = next((e for e in events if e.get("type") == "system" and e.get("subtype") == "init"), None)
    results = [e for e in events if e.get("type") == "result"]
    skill_fired = any(
        block.get("type") == "tool_use" and block.get("name") == "Skill"
        and SKILL_PATTERN.fullmatch(str(block.get("input", {}).get("skill", "")))
        for e in events if e.get("type") == "assistant"
        for block in e.get("message", {}).get("content", [])
    )
    return AgentRun(repo, env, init, results[-1] if results else None, skill_fired, timed_out)


def fairness_problem(arm: str, init: dict | None) -> str | None:
    if init is None:
        return "no init event"
    loaded = sum(1 for plugin in init.get("plugins", []) if plugin.get("name") == PLUGIN_NAME)
    expected = 1 if arm == "with" else 0
    if loaded != expected:
        return f"{PLUGIN_NAME} loaded {loaded} time(s) (expected {expected})"
    return None


def deterministic_verdicts(repo: Path, names: list[str]) -> dict[str, bool]:
    report = repo / ".git" / "eval" / "report.txt"
    text = report.read_text() if report.exists() else ""
    if re.search(r"^grade: fail", text, re.M):
        text = ""
    return {name: bool(re.search(rf"^{name}: pass$", text, re.M)) for name in names}


def judge(criteria: str, changes: str, model: str, cwd: Path, env: dict[str, str]) -> tuple[bool | None, str | None, float]:
    prompt = (
        f"{criteria}\n"
        "Judge the file below against the criteria above. Answer passed=true only if it meets them.\n\n"
        f"<changes.txt>\n{changes}\n</changes.txt>\n"
    )
    command = [
        "claude", "-p",
        *isolation_flags(model, JUDGE_BUDGET_USD),
        "--tools", "",
        "--output-format", "json",
        "--json-schema", JUDGE_SCHEMA,
    ]
    proc = subprocess.run(command, cwd=cwd, env=env, input=prompt, capture_output=True, text=True)
    try:
        result = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None, None, JUDGE_BUDGET_USD
    verdict = result.get("structured_output") or {}
    passed = verdict.get("passed")
    return ((passed if isinstance(passed, bool) else None), verdict.get("reason"),
            float(result.get("total_cost_usd", JUDGE_BUDGET_USD)))


def run_case(spec: CaseSpec, arm: str, run: int, args, stream_dir: Path) -> dict:
    command = agent_command(arm, args.model, spec.max_turns, args.run_budget_usd, ALLOWED_TOOLS)
    stream = stream_dir / f"{spec.name}-{arm}-{run}.jsonl"
    agent = run_agent(spec.name, arm, spec.prompt, command, spec.timeout_seconds, stream)
    # A run that was cut off, or whose result has no cost, is charged the full run budget so the cap holds.
    agent_cost = float((agent.result or {}).get("total_cost_usd", args.run_budget_usd))

    graders = deterministic_verdicts(agent.repo, spec.regex_graders)
    grader_errors = []
    grader_reasons = {}
    judge_cost = 0.0
    changes = agent.repo / ".git" / "eval" / "changes.txt"
    for name, criteria in spec.llm_graders:
        if not changes.exists():
            graders[name] = False
            continue
        passed, reason, cost = judge(criteria, changes.read_text(), args.model, agent.repo.parent, agent.env)
        judge_cost += cost
        grader_reasons[name] = reason
        if passed is None:
            grader_errors.append(name)
        graders[name] = bool(passed)

    problem = fairness_problem(arm, agent.init)
    denials = (agent.result or {}).get("permission_denials")
    if problem is None and denials:
        problem = f"{len(denials)} permission_denials"
    init = agent.init or {}
    return {
        "case": spec.name,
        "arm": arm,
        "run": run,
        "valid": problem is None,
        "invalid_reason": problem,
        "timed_out": agent.timed_out,
        "graders": graders,
        "grader_errors": grader_errors,
        "grader_reasons": grader_reasons,
        "skill_fired": agent.skill_fired,
        "agent_cost_usd": agent_cost,
        "judge_cost_usd": judge_cost,
        "total_cost_usd": round(agent_cost + judge_cost, 6),
        "permission_denials": denials,
        "is_error": (agent.result or {}).get("is_error"),
        "init_plugins": init.get("plugins"),
        "init_skills": init.get("skills"),
        "plugin_errors": init.get("plugin_errors"),
        "workdir": str(agent.repo),
        "stream": str(stream),
    }


def schedule(specs: list[CaseSpec]) -> list[tuple[CaseSpec, int, str]]:
    plan = []
    for spec in specs:
        for run in range(1, spec.runs + 1):
            arms = ("with", "without") if run % 2 else ("without", "with")
            plan += [(spec, run, arm) for arm in arms]
    return plan


def rate(values: list[bool]) -> str:
    return f"{sum(values) / len(values):.2f}" if values else "-"


def summarize(rows: list[dict], specs: list[CaseSpec], spent: float, cap: float, aborted: bool) -> str:
    out = ["", "## Case x arm (valid runs only; score is the share of graders passed, skill_fired excluded)", "",
           "| Case | with | without | with − without | skill fired with / without | valid runs with / without "
           "| invalid by denial with / without |",
           "| --- | --- | --- | --- | --- | --- | --- |"]
    for spec in specs:
        by_arm = {arm: [r for r in rows if r["case"] == spec.name and r["arm"] == arm and r["valid"]]
                  for arm in ("with", "without")}
        scores = {arm: [sum(r["graders"].values()) / len(r["graders"]) for r in by_arm[arm]] for arm in by_arm}
        means = {arm: sum(s) / len(s) if s else None for arm, s in scores.items()}
        diff = f"{means['with'] - means['without']:+.2f}" if None not in means.values() else "-"
        fmt = {arm: f"{m:.2f}" if m is not None else "-" for arm, m in means.items()}
        fired = " / ".join(rate([r["skill_fired"] for r in by_arm[arm]]) for arm in ("with", "without"))
        counts = f"{len(by_arm['with'])} / {len(by_arm['without'])}"
        denied = " / ".join(
            str(sum(1 for r in rows if r["case"] == spec.name and r["arm"] == arm and r["permission_denials"]))
            for arm in ("with", "without"))
        out.append(f"| {spec.name} | {fmt['with']} | {fmt['without']} | {diff} | {fired} | {counts} | {denied} |")

    out += ["", "## Pass rate per grader", "", "| Case | Grader | with | without |", "| --- | --- | --- | --- |"]
    for spec in specs:
        for name in spec.regex_graders + [n for n, _ in spec.llm_graders]:
            cells = [rate([r["graders"][name] for r in rows
                           if r["case"] == spec.name and r["arm"] == arm and r["valid"]])
                     for arm in ("with", "without")]
            out.append(f"| {spec.name} | {name} | {cells[0]} | {cells[1]} |")

    invalid = [r for r in rows if not r["valid"]]
    out += ["", f"Total cost: ${spent:.2f} (cap ${cap:.2f}), {len(rows)} runs, {len(invalid)} invalid"]
    for r in invalid:
        out.append(f"- invalid: {r['case']} {r['arm']} #{r['run']}: {r['invalid_reason']}")
    if aborted:
        out.append("Stopped early: the next run could exceed the cost cap. The tables above are partial results.")
    return "\n".join(out) + "\n"


def evaluate(args) -> int:
    specs = [load_case(name) for name in args.cases or CASES]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    stream_dir = out.parent / f"{out.stem}-streams"
    stream_dir.mkdir(parents=True, exist_ok=True)

    rows, spent, aborted = [], 0.0, False
    with open(out, "w") as results:
        for spec, run, arm in schedule(specs):
            reserve = args.run_budget_usd + JUDGE_BUDGET_USD * len(spec.llm_graders)
            if spent + reserve > args.max_cost_usd:
                aborted = True
                break
            row = run_case(spec, arm, run, args, stream_dir)
            spent += row["total_cost_usd"]
            rows.append(row)
            results.write(json.dumps(row, ensure_ascii=False) + "\n")
            results.flush()
            print(f"{spec.name} {arm} #{run}: valid={row['valid']} cost=${row['total_cost_usd']:.2f}", flush=True)

    print(summarize(rows, specs, spent, args.max_cost_usd, aborted))
    print(f"results: {out}")
    return 0


def smoke(args) -> int:
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    command = agent_command("with", args.model, SMOKE_MAX_TURNS, SMOKE_BUDGET_USD, ALLOWED_TOOLS)
    agent = run_agent(SMOKE_CASE, "with", SMOKE_PROMPT, command, SMOKE_TIMEOUT_SECONDS, out)

    result = agent.result or {}
    denials = result.get("permission_denials")
    report = (agent.repo / ".git" / "eval" / "report.txt").exists()
    plugins = [p.get("name") for p in (agent.init or {}).get("plugins", [])]
    ok = bool(agent.result) and not result.get("is_error") and denials == [] and report
    print(f"result: {result.get('subtype')} is_error={result.get('is_error')} cost=${result.get('total_cost_usd', 0):.2f}")
    print(f"permission_denials: {json.dumps(denials, ensure_ascii=False)}")
    print(f"report.txt: {'present' if report else 'missing'}")
    print(f"init plugins: {plugins}")
    print(f"stream: {out}")
    print("smoke: ok" if ok else "smoke: NG")
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Run the coding-standards evals with claude -p")
    parser.add_argument("cases", nargs="*", metavar="case",
                        help=f"cases to run; all when omitted ({', '.join(CASES)})")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--max-cost-usd", type=float, default=3.0, help="cost cap for the whole evaluation")
    parser.add_argument("--run-budget-usd", type=float, default=0.5, help="--max-budget-usd for each run")
    parser.add_argument("--out", default=str(EVALS_DIR / "results" / f"{datetime.now():%Y%m%d-%H%M%S}.jsonl"))
    parser.add_argument("--smoke", action="store_true", help="only check permissions, with a single run")
    args = parser.parse_args(argv)
    unknown = sorted(set(args.cases) - set(CASES))
    if unknown:
        parser.error(f"unknown case: {', '.join(unknown)}")
    return smoke(args) if args.smoke else evaluate(args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
