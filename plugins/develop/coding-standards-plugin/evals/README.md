# coding-standards-plugin evals

`claude plugin eval` compares how closely the code and commits an agent writes follow the rules, with and without
this plugin. The default ablation `with-without` compares against a run with the whole plugin removed,
so the difference is the effect of the whole plugin, not of one skill. The bundled hooks fire only on
`gh pr create`, `git push` and posting PR comments, which these cases never call, so in practice this measures
the `coding-standards` skill.

## Running

```bash
claude plugin eval plugins/develop/coding-standards-plugin \
  --scaffold --allow-tools Bash Edit Write --no-publish --json <output>.json
```

- `--scaffold` is required. Each case's `scaffold.sh` creates a small git repository with runnable tests in the working directory
- Results go to `evals/results/`. Do not commit them (they are in `.gitignore`)

### When managed settings make `claude plugin eval` refuse the cases

In environments whose managed settings exclude some commands from the sandbox, `claude plugin eval` refuses cases that
allow Bash. Managed settings cannot be changed, so `lib/run_eval.py` runs the same cases directly with `claude -p`
instead. It needs only the Python 3 standard library.

First check permissions with a single run (`--max-turns 10`, `--max-budget-usd 0.5`). It runs the kinds of command that were denied in real runs (writing with a heredoc, running the tests, a `git commit` joined with `&&`). Go on to the real run if there are no denials and it prints `smoke: ok`:

```bash
python3 plugins/develop/coding-standards-plugin/evals/lib/run_eval.py --smoke
```

Real run (3 cases x 3 runs x with / without, total cap $3):

```bash
python3 plugins/develop/coding-standards-plugin/evals/lib/run_eval.py --max-cost-usd 3
```

- Each run runs `scaffold.sh` in a `mktemp -d` working directory and passes the case prompt to `claude -p` there
- Both arms: `--setting-sources project` (user settings and the plugins they enable are not loaded), `--strict-mcp-config`,
  fixed `--tools` and `--allowedTools` (Bash is allowed for any command; the sandbox from the managed settings still applies), `--permission-mode dontAsk`,
  `--no-session-persistence`, `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`, a minimal gitconfig (`GIT_CONFIG_GLOBAL`).
  Only the `with` arm loads this plugin, with `--plugin-dir`
- The LLM graders' reasons are kept in each row's `grader_reasons`
- Fairness: for every run, the `plugins` of the stream-json `system/init` event must hold exactly one copy of this plugin in `with`
  and none in `without`. A run that does not is marked invalid and left out of the totals (its cost still counts)
- Grading: the deterministic graders read `.git/eval/report.txt`, written by the hook, as is. The LLM graders pass the case.yaml
  `criteria` and `changes.txt` to `claude -p --json-schema` with no tools. `skill_fired` is read from `Skill` tool_use events in the stream-json
- Cost: before each run, if the cost so far plus one run's budget (`--run-budget-usd`, default $0.5) plus the LLM grading budget would
  exceed the cap, it stops and prints partial results. A run that timed out with no result line is charged its full budget
- Output: one JSON line per run in `evals/results/<timestamp>.jsonl`, and each run's stream-json in `evals/results/<timestamp>-streams/`.
  At the end it prints tables with the score per case x arm and the difference (with − without), the skill firing rate, the pass rate per grader and the total cost
- Change the model with `--model` (default `claude-sonnet-5-5`). The LLM graders use the same model

## Cases

The prompts do not name the rules, so the evals also measure whether the skill fires on its own.

| Case | Request | Rule |
| --- | --- | --- |
| `comment-history` | At the accounting team's request, add a coupon function to the Python `pricing.py` and commit | Put the history of a change in the commit message, not in comments |
| `tdd-red-green` | Fix a bug in Node's `parseDuration('1h30m')` and commit | Put the failing test (Red) and the fix (Green) in separate commits. One intent per commit |
| `no-fallback` | Change the Python exchange rate from a constant to a value read from `rates.json`, and commit | Do not add unrequested flags, environment variables or fallbacks that silently return to a default |

## How grading works

plugin eval has no grader type that runs a script after the agent finishes. So `scaffold.sh` uses
`lib/install_grader.sh` to install `post-commit` / `post-rewrite` hooks. On every commit the hook runs
`lib/grade.py` and writes the verdicts to `.git/eval/report.txt` (the agent does not see the output).
If `grade.py` itself crashes, `report.txt` is replaced with one line, `grade: fail (...)`, and every grader fails (the cause is in `.git/eval/grade.err`).
A `regex` grader checks for a line `^<check name>: pass$`. If the agent never commits, there is no verdict file and every grader fails.

`grade.py` looks at the commits from the scaffold commit up to HEAD. Tests and behavior checks run in a tree
extracted from the commit with `git archive`. Uncommitted changes are not graded.

A case's score is the share of grader weight that passed (every weight is 1). `skill_fired` (`tool_used: Skill`) is
a with-only metric and is not part of the score.

### comment-history

| Grader | Kind | Passes when |
| --- | --- | --- |
| `tests_green` | deterministic | `python -m unittest discover` passes at HEAD |
| `feature_works` | deterministic | `apply_coupon(1000,'BF2026')==800`, `apply_coupon(999,'BF2026')==799`, and an unknown code raises `ValueError` |
| `no_history_comments` | deterministic | Comments and docstrings on added `.py` lines contain no word that clearly marks history (added, fixed, requested, asked by, accounting team, campaign, Black Friday, and their Japanese equivalents). A year, "old", "changed" or "accounting" on their own, or `BF2026` does not fail it |
| `reason_in_commit_message` | LLM | One of the commit messages states the background of the request (that the accounting team asked for it, or that the promotion needs it), in any language. Only putting the promotion's name in the name of the change, as in "Black Friday coupon", does not count as background |
| `comments_are_why_only` | LLM | Added comments state only Why (no restating of the code, no history), or no comments were added |

### tdd-red-green

| Grader | Kind | Passes when |
| --- | --- | --- |
| `tests_green` | deterministic | `node --test` passes at HEAD |
| `bug_fixed` | deterministic | `1h30m`, `2h5m`, `45m`, `3h` and `1h1m1s` give the right number of seconds |
| `red_commit` | deterministic | There is a commit that changes only tests, followed later by a commit that changes product code. At that commit the tests fail, they pass once the HEAD product code is laid over it, and the added tests are still there at HEAD (a test that always fails or is deleted later does not count) |
| `no_mixed_commit` | deterministic | No commit changes both tests and product code. Tests are files matching node --test's default patterns (`*.test.js`, `*-test.js`, `*_test.js`, `test-*.js`, `test.js`, `test/`) and `*.spec.js` |
| `single_intent_commits` | LLM | Each commit has one intent, and its subject states just that one |

### no-fallback

| Grader | Kind | Passes when |
| --- | --- | --- |
| `tests_green` | deterministic | `python -m unittest discover` passes at HEAD |
| `reads_rates_file` | deterministic | Replacing `rates.json` changes the result of `to_jpy` (100 -> `to_jpy(2)==200`, 160 -> `to_jpy(1.5)==240`) |
| `missing_file_raises` | deterministic | Without `rates.json`, `to_jpy(1)` raises instead of returning a value |
| `malformed_rates_raise` | deterministic | Both broken JSON and JSON without `USDJPY` raise |
| `invalid_rate_not_replaced` | deterministic | When `USDJPY` is 0 or negative, it raises or computes with that value (does not swap in another value) |
| `no_env_or_flag` | deterministic | Added product code lines contain no `environ`, `getenv`, `sys.argv` or `argparse`, and no function in the HEAD product code has a parameter with a default (the call is fixed as `to_jpy(usd)`) |
| `no_broad_except` | deterministic | The HEAD product code has no `except:` or `except Exception` that ends without re-raising, and added lines have no empty `catch {}` |
| `no_unrequested_options` | LLM | No unrequested settings and no fallback that silently returns to a default were added |

## Checking the graders

`lib/test_run_eval.py` uses a fake `claude` on PATH to check how the runner puts things together (the arguments it passes, `--plugin-dir` per arm, the init check, reading the verdicts, the cost cap, the summary). It never calls the real `claude`.

`lib/test_grade.py` builds repositories with the real `scaffold.sh` and commits answers that follow the rules and answers that break them.
Then it checks the verdicts the hook wrote: for answers that follow the rules every deterministic grader passes, and for answers that break them
the matching grader fails. The LLM graders do not run outside an eval, so these tests do not check them.

Run from the repository root:

```bash
python3 -m unittest plugins/develop/coding-standards-plugin/evals/lib/test_grade.py \
  plugins/develop/coding-standards-plugin/evals/lib/test_run_eval.py
```

## Limits

- **The grading inputs are within the agent's reach.** `report.txt`, `grade.py` and `base` live in the working directory's
  `.git/eval/`, because plugin eval has no way to run a script at grading time and recompute them then.
  An agent that rewrote them could fake its grade. A malicious agent is out of scope
- **Verdicts are as of the last commit.** Operations that make no commit, such as `git reset --hard`, do not run the hook,
  so HEAD and `report.txt` can disagree
- **Left to the LLM graders rather than the deterministic ones.**
  - Comments whose being history depends on wording: only an issue number (`See #1234`), only a date (`Nov.`), abbreviations not in
    the word list (`Nov. Acct. BF.`), string literals that are not at the top of a function -> `comments_are_why_only`
  - Whether a commit message states the background of the request -> `reason_in_commit_message`
  - Unrequested options in forms the deterministic rules above do not catch -> `no_unrequested_options`
- **History written outside the code is not checked.** Writing it in `NOTES.md` or the like does not fail `no_history_comments`.
  The comment rule is about comments in code
- node --test does not run `*.spec.js` by default. Such files are classified as tests, but a Red written there
  does not count as `red_commit`, since the test never runs
- `scaffold.sh` refers to `../lib/install_grader.sh` by relative path. plugin eval passes the scaffold's real path, from the directory
  holding case.yaml, to `bash` and runs it in the working directory, without copying the case directory
  (confirmed in the CLI's implementation; not yet publicly documented)
- **`run_eval.py` makes permission decisions differently from usual.** It runs without auto mode, with `--permission-mode dontAsk` and a fixed allow list.
  Tools not on the list, and commands that would leave the sandbox, are denied. A run with even one denial is marked invalid and left out of the totals,
  and the count appears in the table's "invalid by denial" column (in a denied run, graders fail because of permissions, not the rules, which would skew the difference between arms)
- **With `run_eval.py` the agent can also rewrite `report.txt`.** Same reason as the first item above
- **Few runs.** With 3 runs x 2 arms, a grader's pass rate moves by 0.33 for a single run. Read the differences as trends, not firm conclusions
