import type { Board, ChiefTask, ClosedEntry, Failure, Phase, PrInfo, RunLookup, Snapshot, Unshown } from '../types'

import type { Strings } from './text'

export const MAX_TITLE = 200
export const MAX_RESULT = 120
export const MAX_QUESTION = 800
export const MAX_CHOICE = 30
export const MAX_FREE = 200
export const DISPATCH_ID = /^ctx_[0-9a-f]+$/
export const MAX_GATE_HEX = 32
export const GATE_ID = new RegExp(`^gate_[0-9a-f]{1,${MAX_GATE_HEX}}$`)
export const PR_URL = /https:\/\/github\.com\/[\w.-]+\/[\w.-]+\/pull\/\d+/

// Characters that must not be shown (C0, C1 and DEL controls, line and paragraph separators, soft hyphen, zero-width, bidi controls). Cleaning on fetch and checking the store both use this one pattern.
// ZWJ (U+200D) and variation selectors are left out, since emoji sequences need them
const UNSAFE = /[\p{Cc}\p{Zl}\p{Zp}\u00AD\u200B\u200E\u200F\u202A-\u202E\u2060-\u2064\u2066-\u2069\uFEFF]/gu

export const isPlain = (s: string): boolean => s.search(UNSAFE) < 0

const plain = (s: string): string => s.replace(UNSAFE, ' ')

const GRAPHEMES = new Intl.Segmenter(undefined, { granularity: 'grapheme' })

// Count length in graphemes (cutting at UTF-16 units splits emoji in half)
export const graphemesOf = (s: string): string[] => [...GRAPHEMES.segment(s)].map(g => g.segment)

export const oneLine = (v: unknown, max: number): string | undefined => {
  if (typeof v !== 'string' || v.trim() === '') return undefined
  const line = plain(v).replace(/^\s*#+\s*(?:Task:\s*)?/, '').replace(/\s+/g, ' ').trim()
  if (line === '') return undefined
  const chars = graphemesOf(line)

  return chars.length > max ? `${chars.slice(0, max - 1).join('')}…` : line
}

export const GATE_WAIT = 'ユーザーの判断'
export const HUMAN_WAIT = '人の入力'

// Line breaks in a gate question stay as paragraphs. Each line is collapsed like oneLine, runs of blank lines become one, leading and trailing blank lines go, and the whole is cut at max
export const paragraphsOf = (v: unknown, max: number, cut: boolean): string[] | undefined => {
  if (typeof v !== 'string') return undefined
  const lines: string[] = []
  for (const raw of v.replace(/\r\n?/g, '\n').split('\n')) {
    const line = plain(raw).replace(/\s+/g, ' ').trim()
    if (line !== '' || (lines.length > 0 && lines.at(-1) !== '')) lines.push(line)
  }
  while (lines.at(-1) === '') lines.pop()
  if (lines.length === 0) return undefined
  const out: string[] = []
  let left = max
  for (const line of lines) {
    const chars = graphemesOf(line)
    if (chars.length > left) return [...out, `${chars.slice(0, Math.max(left - 1, 0)).join('')}…`]
    out.push(line)
    left -= chars.length
  }
  const last = out.length - 1

  return cut && !(out[last] as string).endsWith('…') ? [...out.slice(0, last), `${out[last]}…`] : out
}

const questionRowsOf = (s: Strings, lines: string[] | undefined): string[] =>
  lines === undefined ? [] : lines.map((l, i) => (i === 0 ? `${s.question}${l}` : l === '' ? '' : `${' '.repeat(widthOf(s.question))}${l}`))

// A value cut by the query (jq) gets a trailing … even when it fits the display length, so it never looks complete
export const cutLine = (v: unknown, max: number, cut: boolean): string | undefined => {
  const line = oneLine(v, max)

  return line === undefined || !cut || line.endsWith('…') ? line : `${line}…`
}

const tidy = (list: string[]): string[] => [...new Set(list.map(c => plain(c).replace(/\s+/g, ' ').trim()).filter(c => c !== ''))]

// Choices that are too long or were cut get no buttons (returns []): a shortened choice changes the answer, and OK / NG would answer a different question
export const choicesOf = (question: string, options: string[] = [], listCut = false): string[] => {
  const given = tidy(options)
  if (given.length > 0) return answerable(given) ? given : []
  if (listCut) return []
  const listed = /\[選択肢[:：]([^[\]]*)\]\s*$/.exec(question)?.[1]
  const choices = tidy((listed ?? '').split('/'))
  if (choices.length === 0) return ['OK', 'NG']

  return answerable(choices) ? choices : []
}

// A free answer is the user's own words, but it is collapsed to one line by the same rule as choices. Too long is refused, not cut, since cutting changes the answer
export const freeAnswerOf = (s: Strings, text: string): { answer: string } | { reason: string } => {
  const answer = plain(text).replace(/\s+/g, ' ').trim()
  if (answer === '') return { reason: s.freeEmpty }
  const length = graphemesOf(answer).length

  return length > MAX_FREE ? { reason: s.freeTooLong(MAX_FREE, length) } : { answer }
}

// Gates of a board restored from the store are held to the same rule
export const answerable = (choices: string[]): boolean => choices.length > 0 && choices.every(c => graphemesOf(c).length <= MAX_CHOICE)

export const roleOf = (title: string): 'impl' | 'verify' => (/修正依頼|fix request/i.test(title) ? 'impl' : /検証|verify|verification|interrogate|レビュー/i.test(title) ? 'verify' : 'impl')

const lastMark = (body: string, label: string): string | undefined => {
  const hits = [...body.matchAll(new RegExp(String.raw`^\s*${label}[:：][ \t]*(.*)$`, 'gm'))]

  return hits.at(-1)?.[1]
}

export const prOf = (subject: string, body: string): string | undefined => {
  const marked = lastMark(body, 'PR')
  if (marked !== undefined) return PR_URL.exec(marked)?.[0]

  return PR_URL.exec(`${subject}\n${body}`)?.[0]
}

// An unresolved line is structured when it says none or a count; only a sentence is shown, cut at 30 characters
const unresolvedDetail = (raw: string): string => {
  const t = raw.trim()
  if (/^(?:なし|無し|none|0\s*件?)$/i.test(t)) return 'なし'
  const n = /^(\d{1,4})\s*(?:件|$)/.exec(t)?.[1]
  if (n !== undefined) return `${n} 件`

  return oneLine(t, 30) ?? 'あり'
}

export const unresolvedOf = (subject: string, body: string, role: 'impl' | 'verify'): string | undefined => {
  const marked = lastMark(body, '(?:未解決|Unresolved)')
  if (marked !== undefined) return `未解決: ${unresolvedDetail(marked)}`
  if (role === 'impl') return undefined
  const text = `${subject}\n${body}`
  if (/指摘(?:は)?\s*なし|指摘が?\s*0\s*件/.test(text)) return '指摘 0 件(報告時点)'
  const n = /指摘\s*(\d+)\s*件/.exec(text)?.[1]

  return n === undefined ? undefined : `指摘 ${n} 件(報告時点)`
}

const FAILED_WORDS = /^(?:failed|failure|error|errored|cancelled|canceled|aborted|timeout|timed_out)$/i
// orca Task statuses are pending / ready / dispatched / completed / failed / blocked (task-update --help)
export const phaseOf = (t: Pick<ChiefTask, 'status' | 'outcome' | 'workerState' | 'workerOutcome' | 'waitingFor' | 'closed'>): Phase => {
  if (t.closed === true) return 'done'
  if (t.status === 'failed') return 'failed'
  // completed was set by the chief (taken over by another dispatch, or closed after a failed report), so it counts as done as in Orca, even if the report or worker failed
  if (t.status === 'completed') return 'done'
  if ([t.outcome, t.workerOutcome, t.workerState].some(v => FAILED_WORDS.test(v ?? ''))) return 'failed'
  if (t.status === 'blocked' || t.waitingFor !== undefined) return 'waiting'
  if (t.status === 'ready' || t.status === 'pending') return 'todo'

  return 'working'
}

const MARK: Record<Phase, string> = { done: '✓', working: '▶', waiting: '⏸', failed: '✗', todo: '☐' }
// What needs a decision (waiting, failed) first, then what is running, then what is next, and done last. Newest task first within each group
const ORDER: Phase[] = ['waiting', 'failed', 'working', 'todo', 'done']
export const DONE_SHOWN = 5

export const markOf = (p: Phase): string => MARK[p]
export const labelOf = (s: Strings, p: Phase): string => s.phase[p]
export const phaseOrder = ORDER

// A gh check is conclusion (empty while unfinished) or status for a CheckRun, and state for a StatusContext.
// Decided in the order failed > running > unknown > passed. Empty and unknown values never count as passed
export const ciOf = (checks: unknown): string | undefined => {
  if (!Array.isArray(checks)) return undefined
  if (checks.length === 0) return 'CI なし'
  const states = checks.map(c => (typeof c === 'string' ? c.trim().toUpperCase() : ''))
  if (states.some(x => ['FAILURE', 'ERROR', 'TIMED_OUT', 'CANCELLED', 'ACTION_REQUIRED', 'STARTUP_FAILURE', 'STALE'].includes(x))) return 'CI 失敗'
  if (states.some(x => ['PENDING', 'IN_PROGRESS', 'QUEUED', 'WAITING', 'EXPECTED', 'REQUESTED'].includes(x))) return 'CI 実行中'
  if (states.every(x => ['SUCCESS', 'NEUTRAL', 'SKIPPED'].includes(x))) return 'CI 成功'

  return 'CI 不明'
}

const prLabel = (s: Strings, pr: PrInfo): string => {
  const n = /\/pull\/(\d+)$/.exec(pr.url)?.[1]
  const head = `PR #${n ?? '?'}${pr.state === undefined ? '' : ` ${pr.state}`}${pr.ci === undefined ? '' : ` / ${s.ciText(pr.ci)}`}`

  return `${head} ${pr.url}`
}

// If the worker of a done task failed, the result line covers it when there is one; otherwise show a single "handed over" line
const workerBranch = (s: Strings, t: ChiefTask, phase: Phase): string | undefined => {
  if (t.workerState === undefined) return undefined
  if (phase === 'done' && (FAILED_WORDS.test(t.workerState) || FAILED_WORDS.test(t.workerOutcome ?? ''))) return t.result === undefined ? s.handedOver(t.workerState) : undefined

  return `worker: ${t.workerState}${t.workerOutcome === undefined || t.workerOutcome === 'in_progress' ? '' : s.workerOutcome(t.workerOutcome)}${phase === 'done' && t.workerTerminal !== undefined ? s.terminal(t.workerTerminal) : ''}`
}

const historyOf = (s: Strings, t: ChiefTask): string | undefined => (t.history === undefined || t.history.length === 0 ? undefined : s.earlier(t.history.length, t.history.map(h => `${MARK[phaseOf(h)]} ${h.title}`).join(' / ')))

// The progress of one task as a tree of what could be read. Branches that cannot be read (commit counts, which fix answers which verification) are left out
export const treeOf = (s: Strings, t: ChiefTask): string[] => {
  const phase = phaseOf(t)
  const who = s.role[t.role]
  const branches = [
    t.waitingFor !== undefined ? `${s.waitingOn}${s.waitText(t.waitingFor)}` : t.status === 'blocked' ? `${s.waitingOn}blocked` : undefined,
    t.waitUnchecked === true ? s.waitUnchecked : undefined,
    workerBranch(s, t, phase),
    t.status === 'completed' && FAILED_WORDS.test(t.outcome ?? '') ? s.reportFailed(t.outcome as string) : undefined,
    t.result === undefined ? undefined : `${s.result}${t.result}`,
    t.unresolved === undefined ? undefined : s.unresolvedText(t.unresolved),
    t.pr === undefined ? undefined : prLabel(s, t.pr),
    historyOf(s, t),
  ].filter((x): x is string => x !== undefined)

  return [`${MARK[phase]} ${t.title} [${who}]`, ...branches.map((b, i) => `${i === branches.length - 1 ? '└─' : '├─'} ${b}`)]
}

// A finished task shows success or failure in its heading. A failure whose task is not finished (only the worker failed) is not called finished
export const mailWaitOf = (type: string): string => `worker の ${type}(未応答)`
export const MAIL_WAIT = /^worker の (\S+)\(未応答\)$/

const stateOf = (s: Strings, t: ChiefTask, phase: Phase): string => {
  if (t.closed === true) return s.closedFailed
  const finished = t.status === 'completed' || t.status === 'failed'
  if (phase === 'waiting' && MAIL_WAIT.test(t.waitingFor ?? '')) return s.asking

  if (phase === 'done' && FAILED_WORDS.test(t.outcome ?? '')) return s.doneReportFailed

  return phase === 'done' ? s.doneOk : phase === 'failed' ? (finished ? s.doneFailed : s.phase.failed) : s.phase[phase]
}

// A task with no worker that waits only on a gate (a decision task) neither implements nor verifies, so it is [decide].
// Once the gate is resolved and the task is done, no gate or wait is left, so the title prefix the chief gives such tasks also marks it
const DECISION_TITLE = /^判断待ち[:：]/
const roleTagOf = (s: Strings, t: ChiefTask): string => ` [${t.workerState === undefined && (t.waitingFor === GATE_WAIT || DECISION_TITLE.test(t.title)) ? s.role.decide : s.role[t.role]}]`

const headOf = (s: Strings, t: ChiefTask, phase: Phase): string => `${t.closed === true ? MARK.failed : MARK[phase]} ${stateOf(s, t, phase)} ${t.title}${roleTagOf(s, t)}`

// The card of one task. A task waiting on a human decision, even a failed one, shows "needs decision", the full gate question and the choices under its heading. Done tasks do not
export const cardOf = (s: Strings, t: ChiefTask): string[] => {
  const phase = phaseOf(t)
  const [, ...branches] = treeOf(s, t)
  const waitingFor = t.waitingFor ?? (t.status === 'blocked' ? 'blocked' : undefined)
  const attention =
    t.status !== 'completed' && waitingFor !== undefined
      ? [
          `${s.attention}${s.waitText(waitingFor)}${t.result === undefined ? '' : ` — ${t.result}`}`,
          ...questionRowsOf(s, t.questionLines ?? (t.question === undefined ? undefined : [t.question])),
          ...(t.gate !== undefined && answerable(t.gate.choices) ? t.gate.choices.map((c, i) => `${s.choice(i + 1)}${c}`) : []),
        ]
      : []

  return [headOf(s, t, phase), ...attention, ...branches]
}

// Terminal display width, per grapheme: 0 for a grapheme of only combining marks, zero-width or variation selectors; 2 for one with Emoji_Presentation (✅ ⭐ flags, ZWJ sequences)
// or an East Asian Wide / Fullwidth character; 1 otherwise. \p{} has no East_Asian_Width, so those ranges are kept in a table
const EAW_WIDE = /[\u1100-\u115F\u2E80-\uA4CF\uAC00-\uD7A3\uF900-\uFAFF\uFE30-\uFE6F\uFF00-\uFF60\uFFE0-\uFFE6\u{20000}-\u{3FFFD}]/u
const NO_WIDTH = /^[\p{Mn}\p{Me}\p{Cf}]+$/u

const graphemeWidth = (g: string): number => (NO_WIDTH.test(g) ? 0 : /\p{Emoji_Presentation}/u.test(g) || EAW_WIDE.test(g) ? 2 : 1)

export const widthOf = (s: string): number => [...GRAPHEMES.segment(s)].reduce((w, { segment }) => w + graphemeWidth(segment), 0)

// The text frame of /chief-tasks fits in 80 columns
export const FRAME_TEXT = 76

// Wrap units: a run of halfwidth characters (a word, URL or SHA) is one unit, fullwidth characters are one each. Opening brackets join the next unit, closing brackets and punctuation the previous one, so none is left at a line edge
const OPENS = /^[「『（【〔〈《“‘]$/u
const CLOSES = /^[」』）】〕〉》”’、。，．！？ー…]$/u

const unitsOf = (line: string): string[] => {
  const units: string[] = []
  let open = ''
  for (const g of graphemesOf(line)) {
    const last = units.at(-1)
    const narrow = g !== ' ' && graphemeWidth(g) === 1
    if (open !== '') {
      units.push(open + g)
      open = ''
    } else if (OPENS.test(g)) open = g
    else if (last !== undefined && ((CLOSES.test(g) && last !== ' ') || (narrow && /[^\s]$/u.test(last) && graphemeWidth(graphemesOf(last).at(-1) ?? '') === 1 && !OPENS.test(last)))) units[units.length - 1] = last + g
    else units.push(g)
  }

  return open === '' ? units : [...units, open]
}

// Indent of continuation lines: the tree line (│ carries on) plus the leading spaces or the width of a label such as "Result: ", "Choice 1: " or "Waiting on: ". A line with neither (a heading) gets 2 columns.
// English labels have spaces between words, so up to 3 English words may come first
const ROW_LABEL = /^(?:⚠ )?(?:[A-Za-z]+ ){0,3}[^\s:：]{1,10}(?: \d+(?: 件)?)?[:：] /u

const hangOf = (line: string, max: number): string => {
  const tree = line.startsWith('├─ ') ? '│  ' : line.startsWith('└─ ') ? '   ' : ''
  const rest = tree === '' ? line : line.slice(3)
  const lead = /^ +/.exec(rest)?.[0] ?? ROW_LABEL.exec(rest)?.[0]
  if (lead !== undefined && widthOf(lead) <= max / 2) return tree + ' '.repeat(widthOf(lead))

  return tree === '' ? '  ' : tree
}

export const rowsOf = (line: string, max: number): string[] => {
  if (widthOf(line) <= max) return [line]
  const indent = hangOf(line, max)
  const rows: string[] = []
  let row = ''
  let base = 0
  let width = 0
  const next = () => {
    rows.push(row.trimEnd())
    row = indent
    base = widthOf(indent)
    width = base
  }
  for (const unit of unitsOf(line)) {
    const w = widthOf(unit)
    if (unit === ' ') {
      if (width === base && rows.length > 0) continue
      if (width + 1 > max) next()
      else {
        row += unit
        width += 1
      }
      continue
    }
    if (width + w > max && width > base && widthOf(indent) + w <= max) next()
    if (width + w <= max) {
      row += unit
      width += w
      continue
    }
    for (const g of graphemesOf(unit)) {
      if (width + graphemeWidth(g) > max && width > base) next()
      row += g
      width += graphemeWidth(g)
    }
  }

  return [...rows, row.trimEnd()]
}

export const frameOf = (rawLines: string[]): string[] => {
  const lines = rawLines.flatMap(l => rowsOf(l, FRAME_TEXT))
  const width = Math.max(...lines.map(widthOf))

  return [`┌${'─'.repeat(width + 2)}┐`, ...lines.map(l => `│ ${l}${' '.repeat(width - widthOf(l))} │`), `└${'─'.repeat(width + 2)}┘`]
}

export const countsOf = (tasks: ChiefTask[]): Record<Phase, number> => {
  const c: Record<Phase, number> = { done: 0, working: 0, waiting: 0, failed: 0, todo: 0 }
  for (const t of tasks) c[phaseOf(t)] += 1

  return c
}

// Cards are counted by the state of their latest task. Orca failures left in chain histories are added separately, so the count can be matched with Orca's
export const summaryOf = (s: Strings, tasks: ChiefTask[]): string => {
  const c = countsOf(tasks)
  const earlier = tasks.flatMap(t => t.history ?? []).filter(h => h.status === 'failed').length

  return [...ORDER.filter(p => c[p] > 0).map(p => `${s.phase[p]} ${c[p]}`), ...(earlier > 0 ? [s.chainFailed(earlier)] : [])].join(' / ')
}

// Newest task first in each group. By default only the newest DONE_SHOWN done tasks get a tree; the rest become a count
export const groupOf = (tasks: ChiefTask[], p: Phase, showAllDone: boolean): { shown: ChiefTask[]; hidden: number } => {
  const all = tasks.filter(t => phaseOf(t) === p).reverse()
  const shown = p === 'done' && !showAllDone ? all.slice(0, DONE_SHOWN) : all

  return { shown, hidden: all.length - shown.length }
}

export const omittedText = (s: Strings, omitted: number, omittedOpen: number, omittedFailed = 0): string | undefined => {
  const parts = [omittedFailed > 0 ? s.omittedFailed(omittedFailed) : undefined, omittedOpen > 0 ? s.omittedOpen(omittedOpen) : undefined, omitted > 0 ? s.omittedOld(omitted) : undefined].filter(x => x !== undefined)

  return parts.length === 0 ? undefined : s.omitted(parts)
}

export const reasonsOf = (s: Strings, failures: Failure[]): string[] => failures.map(f => `${s.reason}${f.query}: ${s.causeText(f.reason)}`)

export const NO_UNSHOWN: Unshown = { workers: 0, gates: 0, mails: 0 }

// worker-list, gate-list and inbox drop their tail to fit the budget. Show how many were dropped rather than pretend they do not exist
export const unshownLinesOf = (s: Strings, u: Unshown): string[] => [
  ...(u.workers > 0 ? [s.unshownWorkers(u.workers)] : []),
  ...(u.gates > 0 ? [s.unshownGates(u.gates)] : []),
  ...(u.mails > 0 ? [s.unshownMails(u.mails)] : []),
]

export const failureLinesOf = (s: Strings, failures: Failure[], hasTasks: boolean): string[] => {
  if (failures.length === 0) return []
  const stale = failures.some(f => f.query === 'task-list')
  const missing = stale ? (hasTasks ? [s.stale] : []) : failures.flatMap(f => (s.missing[f.query] === undefined ? [] : [s.missing[f.query] as string]))

  return [s.failed, ...reasonsOf(s, failures), ...missing]
}

export const timerNoteOf = (s: Strings, down: boolean): string[] => (down ? [s.timerDown] : [])

export const hookNoteOf = (s: Strings, seen: boolean): string[] => (seen ? [] : [s.hookMissing])

export const noRunOf = (s: Strings, lookup: RunLookup): string => s.noRun[lookup]

export const linesOf = (s: Strings, runId: string | null, tasks: ChiefTask[], omitted = 0, showAllDone = false, omittedOpen = 0, omittedFailed = 0, lookup: RunLookup = 'pending', failures: Failure[] = [], unshown: Unshown = NO_UNSHOWN): string[] => {
  if (runId === null) return [noRunOf(s, lookup), ...reasonsOf(s, failures)]
  const out = [`Run ${runId}`, ...failureLinesOf(s, failures, tasks.length > 0), summaryOf(s, tasks), ...(omittedText(s, omitted, omittedOpen, omittedFailed) === undefined ? [] : [omittedText(s, omitted, omittedOpen, omittedFailed) as string]), ...unshownLinesOf(s, unshown)]
  for (const p of ORDER) {
    const { shown, hidden } = groupOf(tasks, p, showAllDone)
    if (shown.length === 0) continue
    out.push('', `${s.phase[p]} (${shown.length + hidden})`, ...shown.flatMap(t => frameOf(cardOf(s, t))), ...(hidden > 0 ? [s.more(hidden)] : []))
  }
  return out
}

const SNAPSHOT_VERSION = 1
// latestTitle is a field in stores up to 1.6. It is read but not shown
// question is the one-paragraph question in 1.7 stores. It is read and shown as one paragraph
const OPTIONAL_TEXT = ['dispatchId', 'latestTitle', 'outcome', 'workerState', 'workerOutcome', 'workerTerminal', 'waitingFor', 'result', 'unresolved', 'question'] as const
const COUNTS = ['omitted', 'omittedOpen', 'omittedFailed'] as const

const isRecord = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)

const gateReadable = (g: unknown): boolean => isRecord(g) && typeof g.id === 'string' && GATE_ID.test(g.id) && Array.isArray(g.choices) && g.choices.every(c => typeof c === 'string')

const prReadable = (pr: unknown): boolean => isRecord(pr) && typeof pr.url === 'string' && ['state', 'ci'].every(k => pr[k] === undefined || typeof pr[k] === 'string')

const taskReadable = (t: unknown, nested = false): boolean =>
  isRecord(t) &&
  ['id', 'title', 'status'].every(k => typeof t[k] === 'string') &&
  (t.role === 'impl' || t.role === 'verify') &&
  OPTIONAL_TEXT.every(k => t[k] === undefined || typeof t[k] === 'string') &&
  (t.waitUnchecked === undefined || typeof t.waitUnchecked === 'boolean') &&
  (t.pr === undefined || prReadable(t.pr)) &&
  (t.gate === undefined || gateReadable(t.gate)) &&
  (t.questionLines === undefined || (Array.isArray(t.questionLines) && t.questionLines.every(l => typeof l === 'string'))) &&
  (t.history === undefined || (!nested && Array.isArray(t.history) && t.history.every(h => taskReadable(h, true) && !('history' in (h as object)))))

const hasUnsafe = (v: unknown): boolean => (typeof v === 'string' ? !isPlain(v) : Array.isArray(v) ? v.some(hasUnsafe) : isRecord(v) && Object.values(v).some(hasUnsafe))

export const snapshotOf = (b: Board): Snapshot => ({ version: SNAPSHOT_VERSION, runId: b.runId as string, tasks: b.tasks, omitted: b.omitted, omittedOpen: b.omittedOpen, omittedFailed: b.omittedFailed })

export const parseSnapshot = (s: Strings, raw: unknown): { snapshot: Snapshot } | { reason: string } => {
  if (!isRecord(raw)) return { reason: s.savedNotObject }
  if (raw.version !== SNAPSHOT_VERSION) return { reason: s.savedVersion(String(raw.version), SNAPSHOT_VERSION) }
  if (typeof raw.runId !== 'string') return { reason: s.savedRunId }
  if (hasUnsafe(raw.runId)) return { reason: s.savedRunIdUnsafe }
  if (!Array.isArray(raw.tasks)) return { reason: s.savedTasks }
  const bad = raw.tasks.findIndex(t => !taskReadable(t))
  if (bad >= 0) return { reason: s.savedTaskShape(bad) }
  const dirty = raw.tasks.findIndex(hasUnsafe)
  if (dirty >= 0) return { reason: s.savedTaskUnsafe(dirty) }
  const count = COUNTS.find(k => !Number.isInteger(raw[k]) || (raw[k] as number) < 0)
  if (count !== undefined) return { reason: s.savedCount(count) }

  return { snapshot: raw as unknown as Snapshot }
}

// The latest fetched board wins. The saved board is shown only while there is no Run yet, or until the first fetch of the same Run is done
export const viewOf = (live: Board, saved: Snapshot | undefined): { board: Board; restored: boolean } => {
  const restore = saved !== undefined && !live.loaded && (live.runId === null || live.runId === saved.runId)
  if (!restore) return { board: live, restored: false }

  return { board: { ...live, runId: saved.runId, tasks: saved.tasks, omitted: saved.omitted, omittedOpen: saved.omittedOpen, omittedFailed: saved.omittedFailed }, restored: true }
}

// Find the head task of a follow-up chain by following the dispatches' followUpOf (parentOf). Reaching a dispatch whose parent is unknown (not asked, or failed) means the head cannot be confirmed, so nothing is merged.
// A parent that is not a dispatch of this Run makes that dispatch the head. Only tasks in chains of 2 or more are returned (task id → head task id)
export const chainsOf = (workers: { taskId: string; dispatchId: string }[], parentOf: ReadonlyMap<string, string | null>): Record<string, string> => {
  const taskOf = new Map(workers.map(w => [w.dispatchId, w.taskId]))
  const headOf = (start: string): string | undefined => {
    const seen = new Set<string>()
    let d = start
    for (;;) {
      if (seen.has(d) || !parentOf.has(d)) return undefined
      seen.add(d)
      const parent = parentOf.get(d)
      const parentTask = parent === null || parent === undefined ? undefined : taskOf.get(parent)
      if (parent === null || parentTask === undefined) return taskOf.get(d)
      d = parent as string
    }
  }
  const heads = new Map<string, string>()
  for (const w of workers) if (!heads.has(w.taskId)) heads.set(w.taskId, headOf(w.dispatchId) ?? w.taskId)
  const size = new Map<string, number>()
  for (const h of heads.values()) size.set(h, (size.get(h) ?? 0) + 1)

  return Object.fromEntries([...heads].filter(([, h]) => (size.get(h) ?? 0) > 1))
}

// Merge the tasks of one chain into one. Title, role and state come from the latest task (to show what is happening now); earlier ones, including the first title, go into history. The card sits where the latest task is
export const collapse = (tasks: ChiefTask[], chains: Record<string, string>): ChiefTask[] => {
  const groups = new Map<string, ChiefTask[]>()
  for (const t of tasks) groups.set(chains[t.id] ?? t.id, [...(groups.get(chains[t.id] ?? t.id) ?? []), t])

  return tasks.flatMap(t => {
    const members = groups.get(chains[t.id] ?? t.id) as ChiefTask[]
    if (members.length === 1) return [t]
    if (members.at(-1) !== t) return []
    return [{ ...t, history: members.slice(0, -1) }]
  })
}

// A closed task shows as closed only while its state is what it was when closed. If any state field changes (resumed, or a follow-up becomes the latest) it goes back to normal grouping
export const stateKeyOf = (t: ChiefTask): string => [t.status, t.outcome, t.workerState, t.workerOutcome].map(v => v ?? '').join('|')

export const applyClosed = (tasks: ChiefTask[], runId: string | null, entries: ClosedEntry[]): ChiefTask[] =>
  tasks.map(t => (phaseOf(t) === 'failed' && entries.some(e => e.runId === runId && e.taskId === t.id && e.state === stateKeyOf(t)) ? { ...t, closed: true } : t))

// Drop the records of tasks on the board (chain histories included) whose state differs from when they were closed, or that moved into a history. Records of other Runs and of tasks not on the board are kept
export const pruneClosed = (entries: ClosedEntry[], runId: string, tasks: ChiefTask[]): ClosedEntry[] => {
  const frames = new Map(tasks.map(t => [t.id, t]))
  const earlier = new Set(tasks.flatMap(t => (t.history ?? []).map(h => h.id)))

  return entries.filter(e => {
    if (e.runId !== runId) return true
    const t = frames.get(e.taskId)
    if (t !== undefined) return phaseOf(t) === 'failed' && stateKeyOf(t) === e.state

    return !earlier.has(e.taskId)
  })
}

const CLOSED_VERSION = 1

export const closedOf = (entries: ClosedEntry[]) => ({ version: CLOSED_VERSION, entries })

export const parseClosed = (s: Strings, raw: unknown): { entries: ClosedEntry[] } | { reason: string } => {
  if (!isRecord(raw)) return { reason: s.closedNotObject }
  if (raw.version !== CLOSED_VERSION) return { reason: s.closedVersion(String(raw.version), CLOSED_VERSION) }
  if (!Array.isArray(raw.entries)) return { reason: s.closedEntries }
  const bad = raw.entries.findIndex(e => !isRecord(e) || ['runId', 'taskId', 'state'].some(k => typeof e[k] !== 'string'))
  if (bad >= 0) return { reason: s.closedEntryShape(bad) }
  const dirty = raw.entries.findIndex(hasUnsafe)
  if (dirty >= 0) return { reason: s.closedEntryUnsafe(dirty) }

  return { entries: raw.entries as ClosedEntry[] }
}
