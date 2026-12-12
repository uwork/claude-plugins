import { test, expect } from 'claude-code/testing'

import { orchestrationOf, orchestrationsOf } from './command'

const sub = (c: string) => orchestrationOf(c)?.sub

// Only an orca orchestration in a position where it runs is picked up
const RUNS: Array<[string, string]> = [
  ['orca orchestration check', 'check'],
  ['cd /x && orca orchestration check --json', 'check'],
  ['echo hi | orca orchestration check', 'check'],
  ['x=$(orca orchestration run-use --id a)', 'run-use'],
  ['if true; then orca orchestration check; fi', 'check'],
  ['env X=1 orca orchestration check', 'check'],
  ['X=1 Y=2 orca orchestration check', 'check'],
  ['timeout 10 orca orchestration check', 'check'],
  ['/usr/local/bin/orca orchestration check', 'check'],
  ['false || orca orchestration check', 'check'],
  ['echo a\norca orchestration check', 'check'],
  ['(orca orchestration check)', 'check'],
  ['sudo -n orca orchestration check', 'check'],
  ['orca orchestration check 2>&1 | jq .', 'check'],
  ['RUN="$(orca orchestration run-create --objective x --json | jq -r .result.runId)"', 'run-create'],
  ['echo "run: $(orca orchestration run-current)"', 'run-current'],
  ['echo "run: `orca orchestration run-current`"', 'run-current'],
  ['bash -c "orca orchestration run-use --id run_abc123 --json"', 'run-use'],
  ["sh -lc 'orca orchestration check'", 'check'],
  ['eval "orca orchestration check"', 'check'],
  ['orca --json orchestration run-use --id x', 'run-use'],
  ['sudo -u bob orca orchestration check', 'check'],
  ['nice -n 5 orca orchestration check', 'check'],
  ['timeout -s KILL 5 orca orchestration check', 'check'],
  ['env -u X orca orchestration check', 'check'],
  ['echo run_abc123 | xargs -I{} orca orchestration run-use --id {}', 'run-use'],
  ['orca orchestration \\\n task-list --run run_abc123', 'task-list'],
  ['orca \\\n orchestration run-create --json', 'run-create'],
]
for (const [command, want] of RUNS) {
  test(`orchestration is found: ${JSON.stringify(command)}`, () => {
    expect(sub(command)).toBe(want)
  })
}

// Text in quotes, heredocs, commit messages and echo is not run
const NOT_RUNS = [
  'echo "a | orca orchestration check"',
  "echo 'a; orca orchestration check'",
  'cat <<EOF\norca orchestration check\nEOF',
  'git commit -m "fix; orca orchestration check をラップ"',
  'git commit -m "docs: add\norca orchestration check usage"',
  'echo orca orchestration check',
  'orca status --json',
  'git status',
  'cat <<-EOF\n\torca orchestration check\n\tEOF',
  "grep 'orca orchestration' README.md",
  'bash -c "echo orca orchestration check"',
  'echo "$(echo orca orchestration check)"',
  'git commit -m "$(cat <<\'EOF\'\norca orchestration check\nEOF\n)"',
  'xargs echo orca orchestration check',
]
for (const command of NOT_RUNS) {
  test(`orchestration is not found: ${JSON.stringify(command)}`, () => {
    expect(sub(command)).toBeUndefined()
  })
}

test('a heredoc does not hide a command on the same line or after it', () => {
  expect(sub('cat <<EOF | orca orchestration check\nx\nEOF')).toBe('check')
  expect(sub('cat <<EOF\nx\nEOF\norca orchestration check')).toBe('check')
})

// --run counts only when it appears as an argument of that orca
test('--run is read from the arguments, not from a quoted body or another command', () => {
  expect(orchestrationOf('orca orchestration task-list --run run_aaaaaaaaaaaa --json')?.run).toBe('run_aaaaaaaaaaaa')
  expect(orchestrationOf('orca orchestration task-list --run=run_aaaaaaaaaaaa')?.run).toBe('run_aaaaaaaaaaaa')
  expect(orchestrationOf('orca orchestration send --to x --body "前回は --run run_bbbbbbbbbbbb で試した"')?.run).toBeUndefined()
  expect(orchestrationOf("orca orchestration send --body '--run run_bbbbbbbbbbbb'")?.run).toBeUndefined()
  expect(orchestrationOf('orca orchestration check && echo --run run_bbbbbbbbbbbb')?.run).toBeUndefined()
  expect(orchestrationOf('orca orchestration check # --run run_bbbbbbbbbbbb')?.run).toBeUndefined()
})

test('a line continuation joins the lines, so --run after it is still read', () => {
  expect(orchestrationOf('orca orchestration \\\n task-list --run run_abc123')?.run).toBe('run_abc123')
})

test('orchestrationsOf returns every orchestration command in order, including nested ones', () => {
  const all = orchestrationsOf('orca orchestration run-current ; orca orchestration run-use --id x --json && echo "$(orca orchestration check)"')

  expect(all.map(o => o.sub)).toEqual(['run-current', 'run-use', 'check'])
  expect(orchestrationsOf('git status')).toEqual([])
})

// Parsing details (spots that mutation testing did not catch)
const MORE_RUNS: Array<[string, string]> = [
  ['echo "$(orca orchestration check | (cat))"', 'check'],
  ['echo "$(orca orchestration check"', 'check'],
  ['echo "`orca orchestration check', 'check'],
  ['\\orca orchestration check', 'check'],
  ['echo "a\\"b" ; orca orchestration check', 'check'],
  ["echo '\\' ; orca orchestration check", 'check'],
  ['echo a#b ; orca orchestration check', 'check'],
  ['bash -c "bash -c \'orca orchestration check\'"', 'check'],
  ['bash -x -c "orca orchestration check"', 'check'],
  ['if orca orchestration check; then echo ok; fi', 'check'],
  ['! orca orchestration check', 'check'],
  ['while orca orchestration check; do sleep 1; done', 'check'],
  ['{ orca orchestration check; }', 'check'],
  ['cat <<EOF\n\tEOF\nEOF\norca orchestration check', 'check'],
  ['cat <<-EOF\n\tx\n\tEOF\norca orchestration check', 'check'],
  ["cat <<'EOF'\nx\nEOF\norca orchestration check", 'check'],
  ['timeout orca orchestration check', 'check'],
]
for (const [command, want] of MORE_RUNS) {
  test(`orchestration is found (detail): ${JSON.stringify(command)}`, () => {
    expect(sub(command)).toBe(want)
  })
}

const MORE_NOT = [
  'echo hi # orca orchestration check',
  'cat <<EOF\n\tEOF\norca orchestration check\nEOF',
  "cat <<'EOF'\norca orchestration check\nEOF",
  'cat <<"EOF"\norca orchestration check\nEOF',
  'cat <<<"orca orchestration check"',
  'bash -c',
  'bash script.sh',
  'bash orca orchestration check',
  'sudo echo orca orchestration check',
  'orca orchestration',
  'orca',
  'echo "\\$(orca orchestration check)"',
]
for (const command of MORE_NOT) {
  test(`orchestration is not found (detail): ${JSON.stringify(command)}`, () => {
    expect(sub(command)).toBeUndefined()
  })
}

test('the shell nesting is bounded', () => {
  expect(sub('bash -c "bash -c \\"bash -c \'bash -c \\\\\\"orca orchestration check\\\\\\"\'\\"\\""')).toBeUndefined()
})

test('--run is read after flags before orchestration, and an empty --run is ignored', () => {
  expect(orchestrationOf('orca --json orchestration task-list --run run_abc123')?.run).toBe('run_abc123')
  expect(orchestrationOf('orca orchestration task-list --run')?.run).toBeUndefined()
})
