import { test, expect } from 'claude-code/testing'

import type { Board, ChiefTask } from '../types'
import * as board from './board'
import { rowsOf, paragraphsOf, choicesOf, snapshotOf, viewOf, frameOf, widthOf, ciOf, groupOf, oneLine, phaseOf, prOf, roleOf, unresolvedOf, chainsOf, collapse, stateKeyOf, applyClosed, pruneClosed } from './board'
import { JA } from './text'

const hookNoteOf = (seen: boolean) => board.hookNoteOf(JA, seen)
const timerNoteOf = (down: boolean) => board.timerNoteOf(JA, down)
const parseSnapshot = (raw: unknown) => board.parseSnapshot(JA, raw)
const parseClosed = (raw: unknown) => board.parseClosed(JA, raw)
const cardOf = (t: ChiefTask) => board.cardOf(JA, t)
const treeOf = (t: ChiefTask) => board.treeOf(JA, t)
const summaryOf = (tasks: ChiefTask[]) => board.summaryOf(JA, tasks)
const omittedText = (omitted: number, omittedOpen: number, omittedFailed?: number) => board.omittedText(JA, omitted, omittedOpen, omittedFailed)
const linesOf = (...args: Parameters<typeof board.linesOf> extends [unknown, ...infer R] ? R : never) => board.linesOf(JA, ...args)

test('a task is failed when its status is failed, or it is unfinished and its report or worker failed; a completed task is done as Orca says', () => {
  expect(phaseOf({ status: 'completed', outcome: 'failed' })).toBe('done')
  expect(phaseOf({ status: 'dispatched', outcome: 'failed' })).toBe('failed')
  expect(phaseOf({ status: 'dispatched', workerOutcome: 'failed', workerState: 'ready' })).toBe('failed')
  expect(phaseOf({ status: 'dispatched', workerState: 'failed' })).toBe('failed')
  expect(phaseOf({ status: 'failed' })).toBe('failed')
  expect(phaseOf({ status: 'completed', outcome: 'succeeded' })).toBe('done')
  expect(phaseOf({ status: 'completed' })).toBe('done')
})

test('blocked and waiting tasks are waiting, never working', () => {
  expect(phaseOf({ status: 'blocked' })).toBe('waiting')
  expect(phaseOf({ status: 'dispatched', waitingFor: '人の入力' })).toBe('waiting')
  expect(phaseOf({ status: 'dispatched' })).toBe('working')
  expect(phaseOf({ status: 'pending' })).toBe('todo')
})

test('the last PR: / unresolved line wins, and a PR line saying none means no PR', () => {
  const url = 'https://github.com/acme/sample-app/pull/59'
  const body = `本文 ${url}\nPR: https://github.com/acme/sample-app/pull/1\n未解決: 3 件\nPR: ${url}\n未解決: なし`

  expect(prOf('', body)).toBe(url)
  expect(prOf('', 'x\nPR: なし')).toBeUndefined()
  expect(unresolvedOf('', body, 'impl')).toBe('未解決: なし')
})

test('role: a fix request is implementation, a re-verification is verification', () => {
  expect(roleOf('検証指摘 6 件の修正依頼')).toBe('impl')
  expect(roleOf('修正後の再検証')).toBe('verify')
})

test('ciOf: a failure beats a running check, which beats success; every failure and running word is known', () => {
  expect(ciOf(['IN_PROGRESS', 'FAILURE'])).toBe('CI 失敗')
  expect(ciOf(['SUCCESS', 'IN_PROGRESS'])).toBe('CI 実行中')
  for (const x of ['FAILURE', 'ERROR', 'TIMED_OUT', 'CANCELLED', 'ACTION_REQUIRED', 'STARTUP_FAILURE', 'STALE']) expect(ciOf(['SUCCESS', x])).toBe('CI 失敗')
  for (const x of ['PENDING', 'IN_PROGRESS', 'QUEUED', 'WAITING', 'EXPECTED', 'REQUESTED']) expect(ciOf(['SUCCESS', x])).toBe('CI 実行中')
  expect(ciOf([' success '])).toBe('CI 成功')
  expect(ciOf(['failure'])).toBe('CI 失敗')
})

test('a PR: line wins over a URL elsewhere, and a PR line saying none means no PR', () => {
  const a = 'https://github.com/acme/sample-app/pull/1'
  const b = 'https://github.com/acme/sample-app/pull/2'

  expect(prOf(`件名 ${a}`, `本文 ${a}\nPR: ${b}`)).toBe(b)
  expect(prOf(`件名 ${a}`, 'PR: なし')).toBeUndefined()
  expect(prOf(`件名 ${a}`, '')).toBe(a)
  expect(prOf('', `本文 ${b}`)).toBe(b)
})

test('every failure word makes a task failed, from the report, the worker outcome or the worker state', () => {
  for (const w of ['failed', 'failure', 'error', 'errored', 'cancelled', 'canceled', 'aborted', 'timeout', 'timed_out']) {
    expect(phaseOf({ status: 'completed', outcome: w })).toBe('done')
    expect(phaseOf({ status: 'blocked', outcome: w })).toBe('failed')
    expect(phaseOf({ status: 'dispatched', workerOutcome: w })).toBe('failed')
    expect(phaseOf({ status: 'dispatched', workerState: w })).toBe('failed')
  }
  expect(phaseOf({ status: 'ready' })).toBe('todo')
  expect(phaseOf({ status: 'pending' })).toBe('todo')
})

const t = (n: number, status = 'completed') => ({ id: `t${n}`, title: `T${n}`, status, role: 'impl' as const })

test('linesOf: done tasks beyond the newest 5 are shown as a count, and the omitted text is one line', () => {
  const tasks = [1, 2, 3, 4, 5, 6, 7].map(n => t(n))

  expect(groupOf(tasks, 'done', false)).toMatchObject({ hidden: 2 })
  expect(groupOf(tasks, 'done', true)).toMatchObject({ hidden: 0 })
  expect(linesOf('run_a1', tasks, 0, false, 0)).toContain('ほか 2 件')
  expect(linesOf('run_a1', tasks, 4, false, 3)).toContain('(省略: 未完了 3 件・古い完了 4 件)')
  expect(linesOf(null, [])).toEqual(['Run を確かめていません(/chief-tasks で確かめます)'])
})

test('omittedText names failed tasks as failed, not as unfinished', () => {
  expect(omittedText(0, 0, 5)).toBe('(省略: 失敗 5 件)')
  expect(omittedText(4, 3, 5)).toBe('(省略: 失敗 5 件・未完了 3 件・古い完了 4 件)')
})

test('omittedText says nothing when nothing was cut', () => {
  expect(omittedText(0, 0)).toBeUndefined()
  expect(omittedText(2, 0)).toBe('(省略: 古い完了 2 件)')
  expect(omittedText(0, 2)).toBe('(省略: 未完了 2 件)')
})

// The user's decision: no masking. Titles, subjects and unresolved sentences are shown as they are (only cut for length)
const PLAIN = [
  'https://example.com/@sample/path.png',
  'https://github.com/a/b/pull/9#issuecomment-123@bob',
  'ssh://git@github.com/a/b.git',
  'password: min length 8',
  'token: 期限切れの扱いを直す',
  'Basic authentication',
  '**token**: 説明',
  'Task: token=abc を直す',
]
for (const text of PLAIN) {
  test(`oneLine shows the text as it is: ${text}`, () => {
    expect(oneLine(text, 400)).toBe(text)
  })
}

test('oneLine still strips a leading # Task: and cuts at the length', () => {
  expect(oneLine('# Task: 実装する', 60)).toBe('実装する')
  expect(oneLine('あ'.repeat(100), 10)).toBe(`${'あ'.repeat(9)}…`)
  expect(oneLine('  \n ', 10)).toBeUndefined()
})

test('oneLine cuts at exactly the limit: a text of the limit length is kept, one more is cut with …', () => {
  expect(oneLine('あ'.repeat(60), 60)).toBe('あ'.repeat(60))
  expect(oneLine('あ'.repeat(61), 60)).toBe(`${'あ'.repeat(59)}…`)
})

const LONE_SURROGATE = /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/

test('oneLine counts and cuts by grapheme: an emoji or a family at the limit is kept whole, never split', () => {
  expect(oneLine('😀'.repeat(60), 60)).toBe('😀'.repeat(60))
  expect(oneLine(`${'a'.repeat(58)}😀😀😀`, 60)).toBe(`${'a'.repeat(58)}😀…`)
  expect(oneLine('👨‍👩‍👧'.repeat(11), 10)).toBe(`${'👨‍👩‍👧'.repeat(9)}…`)
  expect(oneLine(`x${'😀'.repeat(100)}`, 60)).not.toMatch(LONE_SURROGATE)
})

test('choicesOf counts the 30 characters of a choice by grapheme', () => {
  const family = '👨‍👩‍👧'.repeat(5)
  expect(choicesOf(`問い [選択肢: ${'😀'.repeat(16)} / B]`)).toEqual(['😀'.repeat(16), 'B'])
  expect(choicesOf(`問い [選択肢: ${'😀'.repeat(30)} / B]`)).toEqual(['😀'.repeat(30), 'B'])
  expect(choicesOf(`問い [選択肢: ${family} / B]`)).toEqual([family, 'B'])
  expect(choicesOf(`問い [選択肢: ${'😀'.repeat(31)} / B]`)).toEqual([])
})

test('choicesOf takes the options of the gate first, by the same rules as the choices in the question', () => {
  expect(choicesOf('外す? 外すのがおすすめ。', ['外す(おすすめ)', '残す'])).toEqual(['外す(おすすめ)', '残す'])
  expect(choicesOf('どれ? [選択肢: X / Y]', ['A', 'B'])).toEqual(['A', 'B'])
  expect(choicesOf('どれ? [選択肢: X / Y]', [])).toEqual(['X', 'Y'])
  expect(choicesOf('どれ?', [' A\u202E ', 'A', '', '  ', 'B\nC'])).toEqual(['A', 'B C'])
  expect(choicesOf('どれ?', ['😀'.repeat(31), 'B'])).toEqual([])
  expect(choicesOf('どれ?', ['', ' '])).toEqual(['OK', 'NG'])
})

test('unresolvedOf: none, a count, and a sentence cut at 30 characters', () => {
  expect(unresolvedOf('', 'Unresolved: none', 'impl')).toBe('未解決: なし')
  expect(unresolvedOf('', 'Unresolved: 2', 'impl')).toBe('未解決: 2 件')
  expect(unresolvedOf('', '未解決: 1 件\nUnresolved: none', 'impl')).toBe('未解決: なし')
  expect(unresolvedOf('', '未解決: 0 件', 'impl')).toBe('未解決: なし')
  expect(unresolvedOf('', '未解決: 1 件', 'impl')).toBe('未解決: 1 件')
  expect(unresolvedOf('', '未解決: 12345 件', 'impl')).not.toBe('未解決: 5 件')
  expect(unresolvedOf('', `未解決: ${'あ'.repeat(40)}`, 'impl')).toBe(`未解決: ${'あ'.repeat(29)}…`)
  expect(unresolvedOf('', '未解決: ', 'impl')).toBe('未解決: あり')
  expect(unresolvedOf('指摘が 0 件', '', 'verify')).toBe('指摘 0 件(報告時点)')
  expect(unresolvedOf('指摘 1 件', '', 'verify')).toBe('指摘 1 件(報告時点)')
  expect(unresolvedOf('指摘なし', '', 'verify')).toBe('指摘 0 件(報告時点)')
  expect(unresolvedOf('指摘 3 件', '', 'impl')).toBeUndefined()
})

test('summaryOf counts each frame by the Orca status of its latest task, and names the failed tasks left in the history of a chain', () => {
  const failedEarlier = { ...card, id: 'h', status: 'failed' }
  const tasks = [
    { ...card, id: 'a', status: 'completed', outcome: 'failed' },
    { ...card, id: 'b', status: 'completed', history: [failedEarlier, { ...card, id: 'h2', status: 'completed', outcome: 'failed' }] },
    { ...card, id: 'c', status: 'failed' },
  ]

  expect(summaryOf(tasks)).toBe('失敗 1 / 完了 2 / 鎖の履歴に失敗 1')
  expect(summaryOf([{ ...card, id: 'a', status: 'completed' }])).toBe('完了 1')
})

test('summaryOf leaves out groups with no task', () => {
  expect(summaryOf([t(1)])).toBe('完了 1')
  expect(summaryOf([t(1), t(2, 'failed'), t(3, 'ready')])).toBe('失敗 1 / 未着手 1 / 完了 1')
})

test('treeOf: the worker branch shows the outcome unless in progress, the terminal only when done', () => {
  const base = { id: 'a', title: 'T', role: 'impl' as const }

  expect(treeOf({ ...base, status: 'dispatched', workerState: 'ready', workerOutcome: 'in_progress', workerTerminal: 'retained' })).toEqual(['▶ T [実装]', '└─ worker: ready'])
  expect(treeOf({ ...base, status: 'completed', workerState: 'succeeded', workerOutcome: 'succeeded', workerTerminal: 'retained' })).toEqual(['✓ T [実装]', '└─ worker: succeeded(succeeded) / 端末 retained'])
  expect(treeOf({ ...base, status: 'dispatched', workerState: 'failed', workerOutcome: 'failed', workerTerminal: 'retained' })[1]).toBe('└─ worker: failed(failed)')
})

test('omittedText: a count of 1 is shown for each kind, and linesOf shows no omitted line by default', () => {
  expect(omittedText(1, 0, 0)).toBe('(省略: 古い完了 1 件)')
  expect(omittedText(0, 1, 0)).toBe('(省略: 未完了 1 件)')
  expect(omittedText(0, 0, 1)).toBe('(省略: 失敗 1 件)')
  expect(linesOf('run_a1', [t(1)]).some(l => l.includes('省略'))).toBe(false)
  expect(linesOf('run_a1', [t(1)], 0, false, 0, 0).some(l => l.includes('省略'))).toBe(false)
})

const card = { id: 'a', title: 'T', role: 'impl' as const }

test('cardOf: a waiting task shows needs-decision with what it waits for and the last report subject', () => {
  expect(cardOf({ ...card, status: 'dispatched', waitingFor: 'ユーザーの判断', result: 'push してよいか' })).toEqual([
    '⏸ 待ち T [判断]',
    '⚠ 要判断: ユーザーの判断 — push してよいか',
    '├─ 待ち: ユーザーの判断',
    '└─ 結果: push してよいか',
  ])
  expect(cardOf({ ...card, status: 'blocked' })[1]).toBe('⚠ 要判断: blocked')
})

test('cardOf: only waiting tasks get needs-decision', () => {
  for (const status of ['dispatched', 'pending', 'completed']) expect(cardOf({ ...card, status }).some(l => l.includes('要判断'))).toBe(false)
})

test('cardOf: a finished task says finished and tells success from failure', () => {
  expect(cardOf({ ...card, status: 'completed', outcome: 'succeeded' })[0]).toBe('✓ 終了(成功) T [実装]')
  expect(cardOf({ ...card, status: 'completed', outcome: 'failed' })[0]).toBe('✓ 終了(報告は失敗) T [実装]')
  expect(cardOf({ ...card, status: 'completed', outcome: 'failed' })).toContain('└─ 報告の結果: failed(Task は完了)')
  expect(cardOf({ ...card, status: 'failed' })[0]).toBe('✗ 終了(失敗) T [実装]')
  expect(cardOf({ ...card, status: 'dispatched', workerState: 'failed' })[0]).toBe('✗ 失敗 T [実装]')
  expect(cardOf({ ...card, status: 'dispatched' })[0]).toBe('▶ 作業中 T [実装]')
})

test('cardOf: the head says the state of every task: working, waiting, a worker asking, not started', () => {
  expect(cardOf({ ...card, status: 'dispatched' })[0]).toBe('▶ 作業中 T [実装]')
  expect(cardOf({ ...card, status: 'blocked' })[0]).toBe('⏸ 待ち T [実装]')
  expect(cardOf({ ...card, status: 'dispatched', waitingFor: 'worker の ask(未応答)' })[0]).toBe('⏸ 質問中 T [実装]')
  expect(cardOf({ ...card, status: 'pending' })[0]).toBe('☐ 未着手 T [実装]')
})

test('cardOf: a gate shows its whole question and its choices under needs-decision, also when the gate cannot be answered from the pane', () => {
  const question = `サンプルアプリの起動画面からお知らせの欄を外す? ${'背景の説明。'.repeat(30)}外すのがおすすめ。`
  const lines = cardOf({ ...card, status: 'blocked', waitingFor: 'ユーザーの判断', questionLines: [question], gate: { id: 'gate_1', choices: ['外す(おすすめ)', '残す'] } })

  expect(lines.slice(0, 5)).toEqual(['⏸ 待ち T [判断]', '⚠ 要判断: ユーザーの判断', `質問: ${question}`, '選択肢 1: 外す(おすすめ)', '選択肢 2: 残す'])
  expect(cardOf({ ...card, status: 'blocked', waitingFor: 'ユーザーの判断', questionLines: ['問い'] })).toContain('質問: 問い')
  expect(cardOf({ ...card, status: 'blocked', waitingFor: 'ユーザーの判断', questionLines: ['問い'], gate: { id: 'gate_1', choices: [] } }).some(l => l.startsWith('選択肢'))).toBe(false)
  expect(cardOf({ ...card, status: 'completed', questionLines: ['問い'] }).some(l => l.startsWith('質問'))).toBe(false)
})

test('frameOf wraps a line wider than 76 columns into rows of the frame, indenting the rest under the label and keeping every character', () => {
  const long = `├─ 結果: ${'あ'.repeat(50)}😀${'b'.repeat(40)}`
  const lines = frameOf(['▶ 作業中 T [実装]', long, `└─ ${'c'.repeat(100)}`, 'x'.repeat(76)])
  const inner = lines.slice(1, -1).map(l => l.slice(2, -2).trimEnd())
  const body = (l: string) => l.replace(/^│? +/, '')

  expect(lines.every(l => widthOf(l) === 80)).toBe(true)
  expect(inner.every(l => widthOf(l) <= 76)).toBe(true)
  expect(inner[0]).toBe('▶ 作業中 T [実装]')
  expect(inner[1]?.startsWith('├─ 結果: あ')).toBe(true)
  expect(inner[2]?.startsWith(`│${' '.repeat(8)}あ`)).toBe(true)
  expect(inner[3]).toBe(`│${' '.repeat(8)}${'b'.repeat(40)}`)
  const end = inner.findIndex(l => l.startsWith('└─ '))
  expect(inner.slice(1, end).map((l, i) => (i === 0 ? l : body(l))).join('')).toBe(long)
  expect(inner.slice(end, -1).map((l, i) => (i === 0 ? l : body(l))).join('')).toBe(`└─ ${'c'.repeat(100)}`)
  expect(inner[end + 1]?.startsWith('   c')).toBe(true)
  expect(inner.at(-1)).toBe('x'.repeat(76))
})

test('rowsOf breaks Japanese by width, never inside an English word, a URL or a SHA, and keeps brackets with their text', () => {
  const line = '├─ 結果: demo-app の『2025年以降の価格は据え置き』を確かめた。PR は https://github.com/acme/sample-app/pull/86 で、HEAD は 5e6f7a8 です。'
  const rows = rowsOf(line, 52)
  const body = (r: string) => r.replace(/^│? +/, '')

  expect(rows.every(r => widthOf(r) <= 52)).toBe(true)
  expect(rows.slice(1).every(r => r.startsWith(`│${' '.repeat(8)}`))).toBe(true)
  for (const word of ['demo-app', 'https://github.com/acme/sample-app/pull/86', '5e6f7a8', 'HEAD']) expect(rows.some(r => r.includes(word))).toBe(true)
  expect(rows.some(r => /『$/.test(r) || /^[』。、]/.test(body(r)))).toBe(false)
  const first = (r: string) => /^[!-~]+|^\S/u.exec(body(r))?.[0] ?? ''
  expect(rows.slice(0, -1).every((r, i) => widthOf(r) + widthOf(first(rows[i + 1] as string)) > 52 - 6)).toBe(true)
  expect(rows.map((r, i) => (i === 0 ? r : body(r))).join('').replace(/ /g, '')).toBe(line.replace(/ /g, ''))
})

test('rowsOf: the rows of a choice, a question and a head line start under the text, and a word wider than the row is cut by width', () => {
  expect(rowsOf(`選択肢 1: ${'本文を図に合わせる'.repeat(3)}`, 30).slice(1).every(r => r.startsWith(' '.repeat(10)))).toBe(true)
  expect(rowsOf(`質問: ${'背景'.repeat(20)}`, 30).slice(1).every(r => r.startsWith(' '.repeat(6)))).toBe(true)
  expect(rowsOf(`▶ 作業中 ${'長い題名'.repeat(10)} [実装]`, 30).slice(1).every(r => r.startsWith('  '))).toBe(true)
  expect(rowsOf(`      ${'二段落目'.repeat(10)}`, 30).every(r => r.startsWith(' '.repeat(6)))).toBe(true)
  const sha = '3f2a9c1e7b6d4058a1c2e3f4a5b6c7d8e9f0a1b2'
  expect(rowsOf(`└─ ${sha}${sha}`, 30).every(r => widthOf(r) <= 30)).toBe(true)
  expect(rowsOf('短い行', 30)).toEqual(['短い行'])
  expect(rowsOf('', 30)).toEqual([''])
})

test('paragraphsOf keeps the line breaks of a question: one blank line between paragraphs, none at the ends, and the length capped', () => {
  expect(paragraphsOf('一段落目\n\n\n二段落目\r\nthree\n\n', 800, false)).toEqual(['一段落目', '', '二段落目', 'three'])
  expect(paragraphsOf('\n  a\u001b  b \n', 800, false)).toEqual(['a b'])
  expect(paragraphsOf('あい\nうえお', 4, false)).toEqual(['あい', 'う…'])
  expect(paragraphsOf('あい\nう', 800, true)).toEqual(['あい', 'う…'])
  expect(paragraphsOf(' \n ', 800, false)).toBeUndefined()
  expect(paragraphsOf(5, 800, false)).toBeUndefined()
})

test('cardOf puts each paragraph of the question on its own line under the label, with a blank line between paragraphs', () => {
  const lines = cardOf({ ...card, status: 'blocked', waitingFor: 'ユーザーの判断', questionLines: ['一段落目', '', '二段落目'], gate: { id: 'gate_1', choices: ['A'] } })

  expect(lines.slice(2, 6)).toEqual(['質問: 一段落目', '', '      二段落目', '選択肢 1: A'])
})

test('cardOf: a task that only waits on a gate, with no worker, is decide, not implement or verify; a task with a worker keeps its role', () => {
  const gated = { ...card, status: 'blocked', waitingFor: 'ユーザーの判断' }

  expect(cardOf(gated)[0]).toBe('⏸ 待ち T [判断]')
  expect(cardOf({ ...gated, workerState: 'ready' })[0]).toBe('⏸ 待ち T [実装]')
  expect(cardOf({ ...card, status: 'blocked' })[0]).toBe('⏸ 待ち T [実装]')
})

// A task whose gate was resolved and that is completed has no gate or wait left. It is told by the decision-task title prefix the chief gives gate-only tasks, and by having no worker
test('cardOf: a gate-only task stays decide after its gate is resolved and it is completed; a decision-prefixed title with a worker keeps its role', () => {
  const decided = { ...card, title: '判断待ち: demo-app の設定ファイルの置き場所', status: 'completed', outcome: 'succeeded' }

  expect(cardOf(decided)[0]).toBe('✓ 終了(成功) 判断待ち: demo-app の設定ファイルの置き場所 [判断]')
  expect(cardOf({ ...decided, title: '判断待ち:全角なしのコロン' })[0]).toBe('✓ 終了(成功) 判断待ち:全角なしのコロン [判断]')
  expect(cardOf({ ...decided, workerState: 'succeeded' })[0]).toBe('✓ 終了(成功) 判断待ち: demo-app の設定ファイルの置き場所 [実装]')
  expect(cardOf({ ...decided, title: 'demo-app: 判断待ちの整理' })[0]).toBe('✓ 終了(成功) demo-app: 判断待ちの整理 [実装]')
})

test('cardOf keeps the PR: and unresolved branches from the report', () => {
  const lines = cardOf({ ...card, status: 'completed', unresolved: '未解決: なし', pr: { url: 'https://github.com/a/b/pull/1', state: 'MERGED' } })

  expect(lines.slice(-2)).toEqual(['├─ 未解決: なし', '└─ PR #1 MERGED https://github.com/a/b/pull/1'])
})

test('frameOf draws a box whose every line has the same display width, counting wide characters twice', () => {
  const lines = frameOf(['✓ あいう', '└─ ab'])

  expect(lines).toEqual(['┌──────────┐', '│ ✓ あいう │', '│ └─ ab    │', '└──────────┘'])
  expect(new Set(lines.map(widthOf)).size).toBe(1)
})

test('linesOf frames each task separately', () => {
  const out = linesOf('run_a1', [t(1), t(2)])

  expect(out.filter(l => l.startsWith('┌')).length).toBe(2)
  expect(out.filter(l => l.startsWith('└──')).length).toBe(2)
})

test('a completed task is done even when its worker failed; failed status and unfinished tasks with a failed worker stay failed', () => {
  for (const w of ['failed', 'cancelled', 'timed_out']) {
    expect(phaseOf({ status: 'completed', workerState: w })).toBe('done')
    expect(phaseOf({ status: 'completed', workerOutcome: w })).toBe('done')
    expect(phaseOf({ status: 'completed', workerState: w, workerOutcome: w })).toBe('done')
    for (const status of ['pending', 'ready', 'dispatched', 'blocked']) {
      expect(phaseOf({ status, workerState: w })).toBe('failed')
      expect(phaseOf({ status, workerOutcome: w })).toBe('failed')
    }
  }
  expect(phaseOf({ status: 'failed', workerState: 'failed' })).toBe('failed')
  expect(phaseOf({ status: 'completed', workerState: 'failed', outcome: 'failed' })).toBe('done')
})

test('treeOf: a completed task whose worker failed shows its result, or says the worker failed and was taken over', () => {
  const base = { id: 'a', title: 'T', role: 'impl' as const, status: 'completed', workerState: 'failed', workerOutcome: 'failed', workerTerminal: 'retained' }

  expect(treeOf({ ...base, result: '中止(起動の失敗)。別の dispatch で成功' })).toEqual(['✓ T [実装]', '└─ 結果: 中止(起動の失敗)。別の dispatch で成功'])
  expect(treeOf(base)).toEqual(['✓ T [実装]', '└─ worker: failed(引き継ぎ済み)'])
  expect(treeOf({ ...base, workerOutcome: undefined })).toEqual(['✓ T [実装]', '└─ worker: failed(引き継ぎ済み)'])
  expect(treeOf({ ...base, status: 'dispatched' })[0]).toBe('✗ T [実装]')
})

test('summaryOf counts a completed task with a failed worker as done, not failed', () => {
  expect(summaryOf([{ id: 'a', title: 'T', role: 'impl', status: 'completed', workerState: 'failed' }, { id: 'b', title: 'U', role: 'impl', status: 'failed' }])).toBe('失敗 1 / 完了 1')
})

const live = (over: Partial<Board> = {}): Board => ({ runId: null, tasks: [], omitted: 0, omittedOpen: 0, omittedFailed: 0, showAllDone: false, failures: [], unshown: { workers: 0, gates: 0, mails: 0 }, loaded: false, runLookup: 'pending', hookSeen: false, timerDown: false, tickAt: null, ...over })
const saved = (over: Record<string, unknown> = {}) => ({ version: 1, runId: 'run_a1', tasks: [{ id: 'a', title: 'T', status: 'completed', role: 'impl' }], omitted: 0, omittedOpen: 0, omittedFailed: 0, ...over })

test('snapshotOf keeps what the pane shows and drops the view state', () => {
  const b = live({ runId: 'run_a1', tasks: [t(1)], omitted: 2, showAllDone: true, failures: [{ query: 'inbox', reason: 'x' }], loaded: true })

  expect(snapshotOf(b)).toEqual({ version: 1, runId: 'run_a1', tasks: [t(1)], omitted: 2, omittedOpen: 0, omittedFailed: 0 })
})

test('parseSnapshot reads a saved board and names the reason for one it cannot read', () => {
  expect(parseSnapshot(saved())).toEqual({ snapshot: saved() })
  expect(parseSnapshot('x')).toEqual({ reason: '保存した状況がオブジェクトではない' })
  expect(parseSnapshot(saved({ version: 0 }))).toEqual({ reason: '保存した状況の版が 0(読めるのは 1)' })
  expect(parseSnapshot(saved({ runId: 5 }))).toEqual({ reason: '保存した状況の runId が文字列ではない' })
  expect(parseSnapshot(saved({ tasks: 'x' }))).toEqual({ reason: '保存した状況の tasks が配列ではない' })
  expect(parseSnapshot(saved({ tasks: [{ id: 'a', title: 'T', status: 'completed', role: 'boss' }] }))).toEqual({ reason: '保存した状況の tasks[0] の形が違う' })
  expect(parseSnapshot(saved({ omitted: 'x' }))).toEqual({ reason: '保存した状況の omitted が 0 以上の整数ではない' })
})

test('viewOf: a fresh board wins; a saved one shows only until the first fetch of the same Run, or when there is no Run', () => {
  const snap = saved() as never
  const fresh = live({ runId: 'run_a1', tasks: [{ id: 'n', title: 'N', status: 'ready', role: 'impl' }], loaded: true })

  expect(viewOf(fresh, snap).board).toBe(fresh)
  expect(viewOf(live({ runId: 'run_a1' }), snap)).toMatchObject({ restored: true, board: { runId: 'run_a1', tasks: [{ id: 'a' }] } })
  expect(viewOf(live(), snap)).toMatchObject({ restored: true, board: { runId: 'run_a1' } })
  expect(viewOf(live({ runId: 'run_b2' }), snap)).toMatchObject({ restored: false, board: { runId: 'run_b2', tasks: [] } })
  expect(viewOf(live(), undefined)).toMatchObject({ restored: false, board: { runId: null } })
})

test('cardOf: a task still waiting for a human shows needs-decision even when it is failed; a completed task never does', () => {
  const wait = { ...card, waitingFor: 'ユーザーの判断', result: 'push してよいか' }
  const ask = '⚠ 要判断: ユーザーの判断 — push してよいか'

  expect(cardOf({ ...wait, status: 'dispatched', workerState: 'failed', workerOutcome: 'failed' })).toContain(ask)
  expect(cardOf({ ...wait, status: 'failed' })).toContain(ask)
  expect(cardOf({ ...wait, status: 'dispatched', outcome: 'error' })).toContain(ask)
  expect(cardOf({ ...card, status: 'blocked', workerState: 'failed' })).toContain('⚠ 要判断: blocked')
  expect(cardOf({ ...wait, status: 'completed', outcome: 'succeeded' }).some(l => l.includes('要判断'))).toBe(false)
  expect(cardOf({ ...wait, status: 'completed', outcome: 'failed' }).some(l => l.includes('要判断'))).toBe(false)
})

test('widthOf counts emoji as 2 and keeps half-width kana, accents and circled digits at 1', () => {
  for (const ch of ['🚀', '😀', '🧑', '🇯']) expect(widthOf(ch)).toBe(2)
  for (const ch of ['ｱ', 'é', '①', '✓', '⚠']) expect(widthOf(ch)).toBe(1)
  expect(widthOf('🚀 deploy 😀 ｱｲｳ é ①')).toBe(2 + 1 + 6 + 1 + 2 + 1 + 3 + 1 + 1 + 1 + 1)
})

test('frameOf: a title with emoji gets a rule as wide as the line (29 columns of text + 2 spaces)', () => {
  const head = '▶ 作業中 🚀 deploy 😀 ｱｲｳ é ① [実装]'

  expect(frameOf(cardOf({ ...card, title: '🚀 deploy 😀 ｱｲｳ é ①', status: 'dispatched' }))).toEqual([`┌${'─'.repeat(38)}┐`, `│ ${head} │`, `└${'─'.repeat(38)}┘`])
  expect(frameOf([head, '└─ ab'])[2]).toBe(`│ └─ ab${' '.repeat(36 - 5)} │`)
})

test('parseSnapshot refuses a saved string with a line break or control character, naming the task', () => {
  for (const [field, value] of <[string, string][]>[['waitingFor', 'a\nb'], ['result', 'r\rq'], ['title', 'x\u0000y'], ['unresolved', 'a b']]) {
    expect(parseSnapshot(saved({ tasks: [{ id: 'a', title: 'T', status: 'dispatched', role: 'impl', [field]: value }] }))).toEqual({ reason: '保存した状況の tasks[0] に表示できない文字(改行・制御文字・ゼロ幅・bidi 制御)がある' })
  }
  expect(parseSnapshot(saved({ tasks: [{ id: 'a', title: 'T', status: 'dispatched', role: 'impl', pr: { url: 'https://github.com/a/b/pull/1\nx' } }] }))).toEqual({ reason: '保存した状況の tasks[0] に表示できない文字(改行・制御文字・ゼロ幅・bidi 制御)がある' })
  expect(parseSnapshot(saved({ tasks: [saved().tasks[0], { id: 'b', title: 'U', status: 'ready', role: 'impl', result: 'a\nb' }] }))).toEqual({ reason: '保存した状況の tasks[1] に表示できない文字(改行・制御文字・ゼロ幅・bidi 制御)がある' })
})

test('widthOf: symbol emoji with Emoji_Presentation are 2, a flag or a ZWJ sequence is one emoji (2), combining marks and zero-width characters are 0', () => {
  for (const ch of ['✅', '❌', '⭐', '⌚', '⏩', '☔', '🇯🇵', '👨‍👩‍👧', '🇯']) expect(widthOf(ch)).toBe(2)
  for (const ch of ['​', '️', '́', '‮']) expect(widthOf(ch)).toBe(0)
  expect(widthOf('é')).toBe(1)
  expect(widthOf('a​b')).toBe(2)
})

test('widthOf leaves characters whose width differs between terminals at 1: ⚠ ✓ ❤ ① ｱ é', () => {
  for (const ch of ['⚠', '✓', '▶', '❤', '①', 'ｱ', 'é']) expect(widthOf(ch)).toBe(1)
})

test('frameOf: a line with ✅, a flag, a ZWJ sequence and a combining mark keeps the right rule (11 columns of text)', () => {
  const pad = (text: string, n: number) => `│ ${text}${' '.repeat(n)} │`

  expect(frameOf(['⚠ 要判断: x', '✅ ok', '日本語', '🇯🇵 e\u0301'])).toEqual([`┌${'─'.repeat(13)}┐`, pad('⚠ 要判断: x', 0), pad('✅ ok', 6), pad('日本語', 5), pad('🇯🇵 e\u0301', 7), `└${'─'.repeat(13)}┘`])
})

test('oneLine and unresolvedOf leave no ESC, BEL or other control character in what the pane shows', () => {
  expect(oneLine('a\x1b[31mb\r\td', 20)).toBe('a [31mb d')
  expect(oneLine('x\x07y\x7Fz\u0085w‮v​u﻿t', 40)).toBe('x y z w v u t')
  expect(unresolvedOf('', '未解決: \x1b[31mfoo\x07', 'impl')).toBe('未解決: [31mfoo')
  expect(oneLine('👨‍👩‍👧 家族', 20)).toBe('👨‍👩‍👧 家族')
})

test('parseSnapshot refuses runId, title and pr.url with a control, zero-width or bidi character, and accepts a ZWJ emoji', () => {
  const task = (over: Record<string, unknown>) => ({ id: 'a', title: 'T', status: 'dispatched', role: 'impl', ...over })

  for (const bad of ['\r', '\t', '\u2028', '\x1b[2J', '\u0085', '\u200B', '\u202E', '\uFEFF', '\u00AD']) {
    expect(parseSnapshot(saved({ runId: `run_a1${bad}` }))).toEqual({ reason: '保存した状況の runId に表示できない文字(改行・制御文字・ゼロ幅・bidi 制御)がある' })
  }
  for (const bad of ['\u200B', '\u202E', '\uFEFF', '\u00AD']) {
    expect(parseSnapshot(saved({ tasks: [task({ title: `T${bad}` })] }))).toEqual({ reason: '保存した状況の tasks[0] に表示できない文字(改行・制御文字・ゼロ幅・bidi 制御)がある' })
    expect(parseSnapshot(saved({ tasks: [task({ pr: { url: `https://github.com/a/b/pull/1${bad}` } })] }))).toEqual({ reason: '保存した状況の tasks[0] に表示できない文字(改行・制御文字・ゼロ幅・bidi 制御)がある' })
  }
  expect(parseSnapshot(saved({ tasks: [task({ title: '👨‍👩‍👧 家族 🇯🇵 e\u0301' })] }))).toHaveProperty('snapshot')
})

test('parseSnapshot accepts only non-negative integers for the omitted counts', () => {
  for (const k of ['omitted', 'omittedOpen', 'omittedFailed']) {
    for (const bad of [-5, 1.5, Number.NaN, Infinity]) expect(parseSnapshot(saved({ [k]: bad }))).toEqual({ reason: `保存した状況の ${k} が 0 以上の整数ではない` })
    expect(parseSnapshot(saved({ [k]: 0 }))).toHaveProperty('snapshot')
    expect(parseSnapshot(saved({ [k]: 7 }))).toHaveProperty('snapshot')
  }
})

const w = (taskId: string, dispatchId: string) => ({ taskId, dispatchId })

test('chainsOf: dispatches linked by followUpOf share the head task, and an unlinked task stays out', () => {
  const workers = [w('t4', 'd4'), w('t9', 'd9'), w('t3', 'd3'), w('t2', 'd2'), w('t1', 'd1')]
  const parents = new Map<string, string | null>([['d1', null], ['d2', 'd1'], ['d3', 'd2'], ['d4', 'd3'], ['d9', null]])

  expect(chainsOf(workers, parents)).toEqual({ t1: 't1', t2: 't1', t3: 't1', t4: 't1' })
})

test('chainsOf: a dispatch with no answer, or a parent that is no dispatch of this run, is not merged', () => {
  const workers = [w('t3', 'd3'), w('t2', 'd2'), w('t1', 'd1'), w('t5', 'd5')]
  const parents = new Map<string, string | null>([['d3', 'd2'], ['d1', null], ['d5', 'd_gone']])

  expect(chainsOf(workers, parents)).toEqual({})
})

test('chainsOf: a cycle ends, and two follow-ups of one dispatch share its head', () => {
  const workers = [w('t3', 'd3'), w('t2', 'd2'), w('t1', 'd1')]

  expect(chainsOf(workers, new Map([['d1', 'd2'], ['d2', 'd1'], ['d3', 'd2']]))).toBeDefined()
  expect(chainsOf(workers, new Map<string, string | null>([['d1', null], ['d2', 'd1'], ['d3', 'd1']]))).toEqual({ t1: 't1', t2: 't1', t3: 't1' })
})

test('chainsOf: a task whose parent dispatch is an older dispatch of the same task is not a chain of its own', () => {
  const workers = [w('t1', 'd1b'), w('t1', 'd1a')]

  expect(chainsOf(workers, new Map<string, string | null>([['d1a', null], ['d1b', 'd1a']]))).toEqual({})
})

const nth = (tasks: ChiefTask[], i: number): ChiefTask => tasks[i] as ChiefTask

const member = (n: number, over: Record<string, unknown> = {}) => ({ id: `t${n}`, title: `T${n}`, status: 'completed', role: 'impl' as const, ...over }) as never

test('collapse: a chain is one task with the title, role and state of the latest task, and the earlier ones as history', () => {
  const tasks = [member(1, { role: 'impl' }), member(2, { title: '検証の依頼', role: 'verify', outcome: 'failed' }), member(3, { status: 'dispatched', role: 'verify', result: '直した', dispatchId: 'ctx_3' }), member(9)]
  const out = collapse(tasks, { t1: 't1', t2: 't1', t3: 't1' })

  expect(out.map(x => x.id)).toEqual(['t3', 't9'])
  expect(nth(out, 0)).toMatchObject({ title: 'T3', role: 'verify', status: 'dispatched', result: '直した', dispatchId: 'ctx_3' })
  expect(nth(out, 0)).not.toHaveProperty('latestTitle')
  expect(nth(out, 0).history?.map(h => h.id)).toEqual(['t1', 't2'])
  expect(nth(out, 1).history).toBeUndefined()
})

test('collapse: the chain stands where its latest task stands, so it sorts as the newest', () => {
  const out = collapse([member(1), member(5), member(6)], { t1: 't1', t6: 't1' })

  expect(out.map(x => x.id)).toEqual(['t5', 't6'])
})

test('collapse: the state is the latest one: an old failure is history, a new failure is the frame', () => {
  const old = collapse([member(1, { status: 'failed' }), member(2)], { t1: 't1', t2: 't1' })
  const now = collapse([member(1), member(2, { status: 'failed' })], { t1: 't1', t2: 't1' })

  expect([phaseOf(nth(old, 0)), phaseOf(nth(nth(old, 0).history ?? [], 0))]).toEqual(['done', 'failed'])
  expect(phaseOf(nth(now, 0))).toBe('failed')
  expect(summaryOf(old)).toBe('完了 1 / 鎖の履歴に失敗 1')
})

test('collapse without chains returns each task as it is', () => {
  const tasks = [member(1), member(2)]

  expect(collapse(tasks, {})).toEqual(tasks)
})

test('cardOf: a chain gets one earlier-tasks branch with each earlier task\'s mark and title', () => {
  const chain = nth(collapse([member(1, { status: 'failed' }), member(2, { title: '検証', status: 'blocked' }), member(3)], { t1: 't1', t2: 't1', t3: 't1' }), 0)
  const lines = cardOf(chain)

  expect(lines[0]).toBe('✓ 終了(成功) T3 [実装]')
  expect(lines.some(l => l.includes('最新:'))).toBe(false)
  expect(lines.at(-1)).toBe('└─ 他 2 件: ✗ T1 / ⏸ 検証')
  expect(cardOf(member(1)).some(l => l.includes('他 '))).toBe(false)
})

test('snapshotOf and parseSnapshot keep the history, at the same version', () => {
  const chain = nth(collapse([member(1), member(2)], { t1: 't1', t2: 't1' }), 0)
  const b = live({ runId: 'run_a1', tasks: [chain], loaded: true })
  const snap = snapshotOf(b)

  expect(snap.version).toBe(1)
  expect(parseSnapshot(JSON.parse(JSON.stringify(snap)))).toEqual({ snapshot: snap })
  expect(parseSnapshot(saved())).toHaveProperty('snapshot')
})

test('parseSnapshot reads the history too: a bad shape or an unsafe character in it is refused', () => {
  const base = { id: 'a', title: 'T', status: 'completed', role: 'impl' }
  const hist = (h: unknown) => saved({ tasks: [{ ...base, history: h }] })

  expect(parseSnapshot(hist('x'))).toEqual({ reason: '保存した状況の tasks[0] の形が違う' })
  expect(parseSnapshot(hist([{ ...base, role: 'boss' }]))).toEqual({ reason: '保存した状況の tasks[0] の形が違う' })
  expect(parseSnapshot(hist([{ ...base, history: [base] }]))).toEqual({ reason: '保存した状況の tasks[0] の形が違う' })
  expect(parseSnapshot(hist([{ ...base, title: 'a\nb' }]))).toEqual({ reason: '保存した状況の tasks[0] に表示できない文字(改行・制御文字・ゼロ幅・bidi 制御)がある' })
  expect(parseSnapshot(saved({ tasks: [{ ...base, latestTitle: 5 }] }))).toEqual({ reason: '保存した状況の tasks[0] の形が違う' })
  expect(parseSnapshot(saved({ tasks: [{ ...base, latestTitle: 'a\nb' }] }))).toEqual({ reason: '保存した状況の tasks[0] に表示できない文字(改行・制御文字・ゼロ幅・bidi 制御)がある' })
  expect(parseSnapshot(hist([base]))).toHaveProperty('snapshot')
})

const failedTask = (id: string, over: Record<string, unknown> = {}) => ({ id, title: `T ${id}`, status: 'failed', role: 'impl' as const, ...over }) as ChiefTask
const entry = (taskId: string, state: string, runId = 'run_a1') => ({ runId, taskId, state })

test('a closed task counts as done, keeps its failure in the head, and is no longer counted as failed', () => {
  const closed = { ...failedTask('t1'), closed: true as const }

  expect(phaseOf(closed)).toBe('done')
  expect(cardOf(closed)[0]).toBe('✗ 閉じた(失敗) T t1 [実装]')
  expect(summaryOf([closed, failedTask('t2'), t(3)])).toBe('失敗 1 / 完了 2')
})

test('applyClosed closes a failed task only for the same Run, the same task and the same state', () => {
  const tasks = [failedTask('t1'), failedTask('t2'), failedTask('t3'), { ...failedTask('t4'), status: 'dispatched' }]
  const out = applyClosed(tasks, 'run_a1', [entry('t1', stateKeyOf(failedTask('t1'))), entry('t2', 'dispatched|||'), entry('t3', stateKeyOf(failedTask('t3')), 'run_b2'), entry('t4', stateKeyOf(tasks[3] as ChiefTask))])

  expect(out.map(x => x.closed === true)).toEqual([true, false, false, false])
})

test('pruneClosed drops what Orca changed since, and keeps other Runs and tasks the board does not show', () => {
  const now = [{ ...failedTask('t1'), status: 'dispatched' }, failedTask('t2'), { ...failedTask('t5'), history: [failedTask('t3')] }]
  const kept = pruneClosed([entry('t1', stateKeyOf(failedTask('t1'))), entry('t2', stateKeyOf(failedTask('t2'))), entry('t3', stateKeyOf(failedTask('t3'))), entry('t4', 'x'), entry('t1', 'x', 'run_b2')], 'run_a1', now as ChiefTask[])

  expect(kept).toEqual([entry('t2', stateKeyOf(failedTask('t2'))), entry('t4', 'x'), entry('t1', 'x', 'run_b2')])
})

test('parseClosed reads what it wrote and names the reason for anything else, as parseSnapshot does', () => {
  const good = { version: 1, entries: [entry('t1', 'failed|||')] }

  expect(parseClosed(good)).toEqual({ entries: good.entries })
  expect(parseClosed('x')).toEqual({ reason: '閉じた Task の保存がオブジェクトではない' })
  expect(parseClosed({ ...good, version: 2 })).toEqual({ reason: '閉じた Task の保存の版が 2(読めるのは 1)' })
  expect(parseClosed({ version: 1, entries: {} })).toEqual({ reason: '閉じた Task の保存の entries が配列ではない' })
  expect(parseClosed({ version: 1, entries: [{ runId: 'run_a1', taskId: 3, state: 's' }] })).toEqual({ reason: '閉じた Task の保存の entries[0] の形が違う' })
  expect(parseClosed({ version: 1, entries: [entry('t‮1', 's')] })).toEqual({ reason: '閉じた Task の保存の entries[0] に表示できない文字(改行・制御文字・ゼロ幅・bidi 制御)がある' })
})

test('linesOf puts failed queries and their reasons right under the Run, and says what the board below is missing', () => {
  const STALE = '以下は最後に読めた状況です(いまの Orca と違うことがあります)'

  expect(linesOf('run_a1', [t(1)], 0, false, 0, 0, 'pending', [{ query: 'task-list', reason: 'x' }]).slice(0, 4)).toEqual(['Run run_a1', '⚠ orca に問い合わせられません', '理由: task-list: x', STALE])
  expect(linesOf('run_a1', [t(1)], 0, false, 0, 0, 'pending', [{ query: 'gate-list', reason: 'g' }, { query: 'inbox', reason: 'm' }]).slice(0, 6)).toEqual([
    'Run run_a1',
    '⚠ orca に問い合わせられません',
    '理由: gate-list: g',
    '理由: inbox: m',
    '未解決の gate は、この更新では読めていません(要判断と答えるボタンが欠けていることがあります)',
    'worker の未応答のメールは、この更新では読めていません(要判断が欠けていることがあります)',
  ])
  expect(linesOf('run_a1', [], 0, false, 0, 0, 'pending', [{ query: 'task-list', reason: 'x' }])).toEqual(['Run run_a1', '⚠ orca に問い合わせられません', '理由: task-list: x', summaryOf([])])
  expect(linesOf(null, [], 0, false, 0, 0, 'failed', [{ query: 'run-current', reason: 'r' }])).toEqual(['⚠ orca に問い合わせられません(Run を確かめられませんでした)', '理由: run-current: r'])
  expect(linesOf('run_a1', [t(1)]).some(l => l.startsWith('⚠ orca') || l.startsWith('理由:'))).toBe(false)
})

test('the notes name the 2-minute refresh, and are empty while the hook and the timer work', () => {
  expect(timerNoteOf(true)).toEqual(['2 分ごとの更新は動いていません(更新は prompt を送ったときだけ)'])
  expect(hookNoteOf(false)).toEqual(['classic.PostToolUse はまだ届いていません(更新は 2 分ごとと、prompt を送ったとき)'])
  expect([...timerNoteOf(false), ...hookNoteOf(true)]).toEqual([])
})
