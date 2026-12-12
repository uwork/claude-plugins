import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register, Timer } from 'claude-code'

import type { Board, ChiefTask, Closed, Failure, GateInfo, Language } from '../types'

import { orchestrationsOf } from './command'
import type { Orchestration } from './command'
import { TASK_JQ } from './task-jq'
import { TEXT, languageOf } from './text'
import type { Strings } from './text'
import { GATE_WAIT, HUMAN_WAIT, reasonsOf, paragraphsOf, rowsOf, MAX_CHOICE, MAX_FREE, MAX_GATE_HEX, MAX_QUESTION, MAX_RESULT, cutLine, mailWaitOf, freeAnswerOf, graphemesOf, MAX_TITLE, answerable, chainsOf, collapse, labelOf, linesOf, markOf, oneLine, phaseOf, phaseOrder, prOf, roleOf, summaryOf, unresolvedOf, groupOf, cardOf, ciOf, DISPATCH_ID, GATE_ID, choicesOf, failureLinesOf, unshownLinesOf, NO_UNSHOWN, hookNoteOf, noRunOf, timerNoteOf, omittedText, parseSnapshot, snapshotOf, viewOf, DONE_SHOWN, applyClosed, closedOf, parseClosed, pruneClosed, stateKeyOf } from './board'

const PANE = 'chief-tasks'
const RUN_CURRENT = `orca orchestration run-current --json ${'# chief-tasks'}`
const MAX_WAIT_PROBES = 15
const MAX_FOLLOW_PROBES = 30
const MAX_PRS = 5
const PANE_REFRESH_MS = 120_000
const QUERY_TIMEOUT_MS = 15_000
const PR_TIMEOUT_MS = 10_000
const MARKER = '# chief-tasks'
// Long enough that the answer is never cut in the line to the chief, even with the longest gate id, free answer and title
const maxSubmitOf = (s: Strings) => graphemesOf(s.submitLine(`gate_${'f'.repeat(MAX_GATE_HEX)}`, 'x'.repeat(MAX_FREE), 'x'.repeat(MAX_TITLE))).length

// The Run may be switched only by fixed values (the --run argument) and the structured output of commands that create or select a Run (run-create / run-use / run-current).
// A different Run ID in the output of other commands (check, send and so on) does not switch it
const RUN_SETTING = new Set(['run-create', 'run-use', 'run-current'])
const NOT_ONE_RUN = new Set(['run-list', 'worker-list', 'inbox'])

const EMPTY: Board = { runId: null, tasks: [], omitted: 0, omittedOpen: 0, omittedFailed: 0, showAllDone: false, failures: [], unshown: NO_UNSHOWN, loaded: false, runLookup: 'pending', hookSeen: false, timerDown: false, tickAt: null }
const board = atom({ plugin: 'chief-tasks-plugin', key: 'board' } as const, EMPTY, { shape: 'board-13' })
const STORE_KEY = 'board'
// Closed tasks are not written to Orca (completing them with task-update would make a failure look like a success). They are kept in the plugin store as Run and task pairs and applied only when drawing
const closed = atom({ plugin: 'chief-tasks-plugin', key: 'closed' } as const, { loaded: false, entries: [] } as Closed, { shape: 'closed-1' })
const CLOSED_KEY = 'closed'
// The atom needs an initial value until session.start decides the language. It is Japanese, so drawing before that looks as it did before the language switch existed
const language = atom({ plugin: 'chief-tasks-plugin', key: 'language' } as const, 'ja' as Language, { shape: 'language-1' })

const record = (v: unknown): Record<string, unknown> => (typeof v === 'object' && v !== null ? (v as Record<string, unknown>) : {})

const SAFE_ID = /^[\w-]+$/
const taskCommand = (runId: string, chains: Record<string, string>) => `orca orchestration task-list --run ${runId} --full --json | jq -c --argjson chains '${JSON.stringify(chains)}' '${TASK_JQ}' ${MARKER}`
// worker-list, gate-list and inbox are trimmed by jq to the fields the board reads, up to 24,000 bytes from the start (the Bash output limit is 30,000 bytes of UTF-8).
// Untrimmed, bodies and workspaces exceed the limit and the JSON comes back cut. A gate question is kept up to 800 characters; when longer, questionCut is added
// with its last 400 characters (tail) for reading a trailing [選択肢: …]. options (gate-create --options; a JSON string or an array) keeps only strings, 20 of them, 100 characters each; beyond that, optionsCut
const WORKER_JQ = 'def s($n): if type == "string" then .[0:$n] else null end; def fit($n): length as $all | reduce .[] as $x ({n: 0, stop: false, keep: []}; ($x | tojson | utf8bytelength + 1) as $b | if .stop or .n + $b > $n then .stop = true else .n += $b | .keep += [$x] end) | {keep, omitted: ($all - (.keep | length))}; ([.result.workers[]?|objects|{taskId:(.taskId|s(60)),state:(.state|s(30)),dispatchId:(.dispatchId|s(60)),outcome:(.outcome|s(20)),terminalState:(.terminalState|s(20)),liveness:(.liveness|s(20))}]|fit(24000)) as $f | {ok:.ok,error:.error,result:{workers:$f.keep,omitted:$f.omitted}}'
const GATE_JQ = 'def s($n): if type == "string" then .[0:$n] else null end; def fit($n): length as $all | reduce .[] as $x ({n: 0, stop: false, keep: []}; ($x | tojson | utf8bytelength + 1) as $b | if .stop or .n + $b > $n then .stop = true else .n += $b | .keep += [$x] end) | {keep, omitted: ($all - (.keep | length))}; ([.result.gates[]?|objects|select((.status|if type == "string" then ascii_downcase else "" end) != "resolved")|{id:(.id|s(60)),taskId:((.taskId // .task_id)|s(60)),status:(.status|s(20)),question:(.question|if type == "string" then .[0:800] else null end),questionCut:(.question|type == "string" and length > 800),tail:(.question|if type == "string" and length > 800 then .[-400:] else null end),choicesCut:(.question|type == "string" and length > 800 and contains("[選択肢") and (.[-400:]|contains("[選択肢")|not)),options:(.options|(if type == "string" then (fromjson? // null) else . end)|if type == "array" then [.[]|strings|.[0:100]]|.[0:20] else null end),optionsCut:(.options|(if type == "string" then (fromjson? // null) else . end)|type == "array" and (length > 20 or any(.[]; type == "string" and length > 100)))}]|fit(24000)) as $f | {ok:.ok,error:.error,result:{gates:$f.keep,omitted:$f.omitted}}'
const MAIL_JQ = 'def s($n): if type == "string" then .[0:$n] else null end; def fit($n): length as $all | reduce .[] as $x ({n: 0, stop: false, keep: []}; ($x | tojson | utf8bytelength + 1) as $b | if .stop or .n + $b > $n then .stop = true else .n += $b | .keep += [$x] end) | {keep, omitted: ($all - (.keep | length))}; ([.result.messages[]?|objects|{type:(.type|s(20)),handled:(.handled == true),payload:{taskId:((.payload|objects|.taskId|s(60))//null)}}]|fit(24000)) as $f | {ok:.ok,error:.error,result:{messages:$f.keep,omitted:$f.omitted}}'
const workerCommand = (runId: string) => `orca orchestration worker-list --run ${runId} --json | jq -c '${WORKER_JQ}' ${MARKER}`
const gateCommand = (runId: string) => `orca orchestration gate-list --run ${runId} --json | jq -c '${GATE_JQ}' ${MARKER}`
const MAIL_LIMIT = 100
const inboxCommand = (runId: string) => `orca orchestration inbox --run ${runId} --json --limit ${MAIL_LIMIT} | jq -c '${MAIL_JQ}' ${MARKER}`
const followCommand = (dispatchId: string) => `orca orchestration worker-show --dispatch ${dispatchId} --json | jq -c '{ok:.ok,result:{followUpOf:.result.followUpOf}}' ${MARKER}`
const ASKS = new Set(['ask', 'question', 'escalation'])
const waitCommand = (dispatchId: string) =>
  `orca orchestration worker-show --dispatch ${dispatchId} --json --full | jq -c '{ok:true,result:{wait:.result.observation.agentWait}}' ${MARKER}`
// The combined status state is pending when there are no statuses at all, so it is not used. Unread entries past the 100th add "", which never reads as passed
const PULL_JQ = '{state,merged,draft,sha:.head.sha}'
const RUNS_JQ = '{checks:([.check_runs[]?|(.conclusion // .status // "")] + (if (.total_count // 0) > ([.check_runs[]?]|length) then [""] else [] end))}'
const STATUS_JQ = '{checks:([.statuses[]?|(.state // "")] + (if (.total_count // 0) > ([.statuses[]?]|length) then [""] else [] end))}'
// Choices come from the gate question and are untrusted. Wrap them as one word in single quotes, and attach them to --resolution= so a value starting with -- is not read as a flag
const shellWord = (s: string) => `'${s.replace(/'/g, `'\\''`)}'`
const resolveCommand = (gateId: string, answer: string) => `orca orchestration gate-resolve --id ${gateId} --resolution=${shellWord(answer)} --json ${MARKER}`
const pullCommand = (repo: string, n: string) => `gh api repos/${repo}/pulls/${n} --jq '${PULL_JQ}' ${MARKER}`
const runsCommand = (repo: string, sha: string) => `gh api 'repos/${repo}/commits/${sha}/check-runs?per_page=100' --jq '${RUNS_JQ}' ${MARKER}`
const statusCommand = (repo: string, sha: string) => `gh api 'repos/${repo}/commits/${sha}/status?per_page=100' --jq '${STATUS_JQ}' ${MARKER}`

const RUN_ID = /^run_(?!legacy)[0-9a-f]+$/

const runFromDocument = (v: unknown): string | undefined => {
  const body = record(v)
  const result = record(body.result)
  const id = [result.runId, record(result.run).id, result.id, body.runId].find(x => typeof x === 'string' && RUN_ID.test(x))

  return typeof id === 'string' ? id : undefined
}

// Read every Run ID in stdout, in order: the whole output as one JSON, one JSON per line, `runId=run_…` lines,
// and (only when a command that decides the Run is present) bare ID lines such as the output of `jq -r .result.runId`. Warning lines and the like are skipped
const runsIn = (stdout: string, bareId: boolean): string[] => {
  try {
    const id = runFromDocument(JSON.parse(stdout))

    return id === undefined ? [] : [id]
  } catch {
    // Several outputs in a row
  }
  const out: string[] = []
  for (const raw of stdout.split('\n')) {
    const line = raw.trim()
    let id: string | undefined
    if (line.startsWith('{')) {
      try {
        id = runFromDocument(JSON.parse(line))
      } catch {
        id = undefined
      }
    } else {
      id = /^runId[=:]\s*(run_[0-9a-f]+)$/.exec(line)?.[1] ?? (bareId && RUN_ID.test(line) ? line : undefined)
    }
    if (id !== undefined) out.push(id)
  }

  return out
}

// Returns the Run to switch to, if any. Decided only by --run arguments and the output of commands that decide the Run. Only while there is no Run yet is the structured output of other commands used too
const runOf = (all: Orchestration[], stdout: string, current: string | null): string | undefined => {
  const explicit = all.flatMap(o => (o.run !== undefined && RUN_ID.test(o.run) ? [o.run] : [])).at(-1)
  if (explicit !== undefined) return explicit
  if (all.some(o => NOT_ONE_RUN.has(o.sub))) return undefined
  const setting = all.some(o => RUN_SETTING.has(o.sub))
  if (!setting && current !== null) return undefined

  return runsIn(stdout, setting).at(-1)
}

const REASON = 120
const messageOf = (e: unknown) => (e instanceof Error ? e.message : String(e))

// The plugin's Bash cuts stdout at 30,000 bytes of UTF-8 (a broken last character becomes U+FFFD, adding a few bytes)
const BASH_LIMIT = 30_000
const bytesOf = (s: string) => new TextEncoder().encode(s).length
const said = (what: string, detail: unknown) => {
  const text = oneLine(detail, REASON)

  return text === undefined ? what : `${what}(${text})`
}

const run = async ($: EngineInterface, command: string, timeout = QUERY_TIMEOUT_MS): Promise<Record<string, unknown>> => {
  const out = (await $.tool.call({ tool: 'Bash', command, timeout } as never)) as { deny?: string; isError?: boolean; text?: string; result?: unknown }
  if (out.deny !== undefined) throw new Error(said('拒否されました', out.deny))
  const result = record(out.result)
  // A Bash call that times out is not stopped but moved to the background, and comes back with empty stdout
  if (typeof result.timedOutAfterMs === 'number' || typeof result.backgroundTaskId === 'string') throw new Error(`時間切れ(${timeout / 1000} 秒)`)
  if (out.isError === true) throw new Error(said('Bash が失敗しました', out.text ?? (typeof out.result === 'string' ? out.result : result.stderr)))
  const stdout = typeof result.stdout === 'string' ? result.stdout : ''
  if (stdout.trim() === '') throw new Error(said('出力が空です', result.stderr))
  try {
    return record(JSON.parse(stdout))
  } catch {
    const bytes = bytesOf(stdout)
    throw new Error(bytes >= BASH_LIMIT - 3 ? '出力が Bash の上限(30,000 バイト)で切れて、JSON として読めません' : `出力を JSON として読めません(${bytes} バイト)`)
  }
}

const query = async ($: EngineInterface, command: string): Promise<Record<string, unknown>> => {
  const body = await run($, command)
  if (body.ok !== true) throw new Error(said('orca がエラーを返しました', record(body.error).message ?? record(body.error).code))

  return record(body.result)
}

const failureOf = (query: Failure['query'], e: unknown): Failure => ({ query, reason: oneLine(messageOf(e), 2 * REASON) ?? '問い合わせられない' })

class QueryFailed extends Error {
  constructor(readonly failure: Failure) {
    super(failure.reason)
  }
}

// task-list is the base of the board, so when it fails the whole board stays as it was. Other failures are added to failures and treated as empty answers
const step = ($: EngineInterface, name: Failure['query'], command: string) =>
  query($, command).catch((e: unknown) => {
    throw new QueryFailed(failureOf(name, e))
  })

const partial = async ($: EngineInterface, name: Failure['query'], command: string, failures: Failure[]): Promise<Record<string, unknown>> => {
  try {
    return await query($, command)
  } catch (e) {
    failures.push(failureOf(name, e))

    return {}
  }
}

// A dispatch's followUpOf never changes, so answers are remembered and not asked again. The value is the parent dispatch, or null for a head
let parents = new Map<string, string | null>()

// A merged or closed PR is not queried again once confirmed (a reopened PR stays CLOSED for the rest of the session)
let settled = new Map<string, 'MERGED' | 'CLOSED'>()

const PR_PARTS = /^https:\/\/github\.com\/([\w.-]+\/[\w.-]+)\/pull\/(\d+)$/
const COMMIT_SHA = /^[0-9a-f]{40}$/

const stateOfPull = (pull: Record<string, unknown>): string | undefined =>
  pull.state === 'closed' ? (pull.merged === true ? 'MERGED' : 'CLOSED') : pull.state === 'open' ? (pull.draft === true ? 'DRAFT' : 'OPEN') : undefined

// For a PR that could not be read, do not keep showing the old value; put the failure and its reason in the CI field
const prStatus = async ($: EngineInterface, url: string): Promise<{ state?: string; ci?: string }> => {
  const done = settled.get(url)
  if (done !== undefined) return { state: done }
  let state: string | undefined
  try {
    const [, repo, n] = PR_PARTS.exec(url) ?? []
    if (repo === undefined || n === undefined) throw new Error('PR の URL を読めません')
    const pull = await run($, pullCommand(repo, n), PR_TIMEOUT_MS)
    state = stateOfPull(pull)
    if (state === undefined) throw new Error('PR の状態を読めません')
    if (state === 'MERGED' || state === 'CLOSED') {
      settled.set(url, state)

      return { state }
    }
    const sha = pull.sha
    if (typeof sha !== 'string' || !COMMIT_SHA.test(sha)) throw new Error('head の commit を読めません')
    const runs = await run($, runsCommand(repo, sha), PR_TIMEOUT_MS)
    const statuses = await run($, statusCommand(repo, sha), PR_TIMEOUT_MS)
    if (!Array.isArray(runs.checks) || !Array.isArray(statuses.checks)) throw new Error('CI を読めません')

    return { state, ci: ciOf([...runs.checks, ...statuses.checks]) }
  } catch (e) {
    return { ...(state === undefined ? {} : { state }), ci: `CI 取得失敗(${oneLine(messageOf(e), 60) ?? '理由不明'})` }
  }
}

const list = (v: unknown): unknown[] => (Array.isArray(v) ? v : [])

type Worker = { dispatchId?: string; state: string; outcome?: string; terminal?: string; live: boolean }

const workersOf = (result: Record<string, unknown>): Map<string, Worker> => {
  const byTask = new Map<string, Worker>()
  for (const w of list(result.workers)) {
    const r = record(w)
    const taskId = oneLine(r.taskId, 40)
    const state = oneLine(r.state, 30)
    if (taskId === undefined || state === undefined) continue
    const dispatchId = typeof r.dispatchId === 'string' && DISPATCH_ID.test(r.dispatchId) ? r.dispatchId : undefined
    // worker-list is newest first. If a task has several workers, take the first (latest)
    if (!byTask.has(taskId)) byTask.set(taskId, { dispatchId, state, outcome: oneLine(r.outcome, 20), terminal: oneLine(r.terminalState, 20), live: r.liveness === 'live' && r.outcome === 'in_progress' })
  }

  return byTask
}

const dispatchesOf = (result: Record<string, unknown>): { taskId: string; dispatchId: string }[] =>
  list(result.workers).flatMap(w => {
    const r = record(w)
    const taskId = oneLine(r.taskId, 40)

    return taskId !== undefined && typeof r.dispatchId === 'string' && DISPATCH_ID.test(r.dispatchId) ? [{ taskId, dispatchId: r.dispatchId }] : []
  })

// worker-list is newest first. Ask about up to MAX_FOLLOW_PROBES dispatches not asked yet, newest first. Failures and answers whose parent is not dispatch-shaped are not remembered and are asked again next refresh
const probeParents = async ($: EngineInterface, all: { dispatchId: string }[]): Promise<void> => {
  for (const { dispatchId } of all.filter(d => !parents.has(d.dispatchId)).slice(0, MAX_FOLLOW_PROBES)) {
    try {
      const parent = (await query($, followCommand(dispatchId))).followUpOf
      if (parent === null || parent === undefined) parents.set(dispatchId, null)
      else if (typeof parent === 'string' && DISPATCH_ID.test(parent)) parents.set(dispatchId, parent)
    } catch {
      // One worker's failed query does not break the whole board (its tasks stay one card each, unmerged)
    }
  }
}

type Gate = { gate?: GateInfo; questionLines?: string[] }

// Any gate not resolved still awaits a human decision, so it shows as needing a decision even with an unknown status. The question shows whatever the id looks like; answer buttons only for ids shaped gate_<hex>
const gatesOf = (result: Record<string, unknown>): Map<string, Gate> => {
  const byTask = new Map<string, Gate>()
  for (const g of list(result.gates)) {
    const r = record(g)
    const taskId = oneLine(r.taskId ?? r.task_id, 40)
    const status = oneLine(r.status, 20)
    if (taskId === undefined || status?.toLowerCase() === 'resolved' || byTask.get(taskId)?.gate !== undefined) continue
    const question = typeof r.question === 'string' ? r.question : ''
    const listed = r.questionCut === true && typeof r.tail === 'string' ? r.tail : question
    const options = list(r.options).filter((o): o is string => typeof o === 'string')
    const choices = r.optionsCut === true ? [] : choicesOf(listed, options, r.choicesCut === true)
    byTask.set(taskId, { gate: typeof r.id === 'string' && GATE_ID.test(r.id) ? { id: r.id, choices } : undefined, questionLines: paragraphsOf(question, MAX_QUESTION, r.questionCut === true) })
  }

  return byTask
}

// Read only the type of unanswered mail asking for a human decision (ask / question / escalation), per task in payload.taskId. Bodies and subjects are not read
const mailsOf = (result: Record<string, unknown>): Map<string, string> => {
  const byTask = new Map<string, string>()
  for (const m of list(result.messages)) {
    const r = record(m)
    const taskId = oneLine(record(r.payload).taskId, 40)
    if (typeof r.type === 'string' && ASKS.has(r.type) && r.handled !== true && taskId !== undefined && !byTask.has(taskId)) byTask.set(taskId, mailWaitOf(r.type))
  }

  return byTask
}

const tasksOf = (result: Record<string, unknown>, workers: Map<string, Worker>, gates: Map<string, Gate>, mails: Map<string, string>, waits: Map<string, string>, unchecked: Set<string>): ChiefTask[] =>
  list(result.tasks).flatMap(t => {
    const r = record(t)
    const id = oneLine(r.id, 40)
    const status = oneLine(r.status, 20)
    if (id === undefined || status === undefined) return []
    const title = cutLine(r.title, MAX_TITLE, r.titleCut === true) ?? id
    const subject = typeof r.subject === 'string' ? r.subject : ''
    const body = typeof r.body === 'string' ? r.body : ''
    const worker = workers.get(id)
    const url = prOf(subject, body)

    return [
      {
        id,
        title,
        status,
        role: roleOf(title),
        dispatchId: worker?.dispatchId,
        outcome: oneLine(r.outcome, 20),
        workerState: worker?.state,
        workerOutcome: worker?.outcome,
        workerTerminal: worker?.terminal,
        waitUnchecked: unchecked.has(id) ? true : undefined,
        waitingFor: status === 'completed' ? undefined : gates.has(id) ? GATE_WAIT : (mails.get(id) ?? waits.get(id)),
        gate: status === 'completed' ? undefined : gates.get(id)?.gate,
        questionLines: status === 'completed' ? undefined : gates.get(id)?.questionLines,
        result: cutLine(subject, MAX_RESULT, r.subjectCut === true) ?? cutLine(r.result, MAX_RESULT, r.resultCut === true),
        unresolved: unresolvedOf(subject, body, roleOf(title)),
        pr: url === undefined ? undefined : { url },
      } satisfies ChiefTask,
    ]
  })

const save = async ($: EngineInterface, b: Board): Promise<void> => {
  try {
    await $.store.set(STORE_KEY, snapshotOf(b))
  } catch (error) {
    $.ui.toast((await textOf($)).saveFailed(error instanceof Error ? error.message : String(error)))
  }
}

// Reading the saved board does not fix the Run. When it cannot be read, return the reason it is discarded
const saved = async ($: EngineInterface) => {
  const raw = await $.store.get(STORE_KEY)

  return raw === undefined ? undefined : parseSnapshot(await textOf($), raw)
}

// A failed read is not remembered; the next Close or refresh reads again (once the store is fixed, closing works without reloading the plugin)
const loadClosed = async ($: EngineInterface): Promise<void> => {
  const current = await read($, closed)
  if (current.loaded && current.reason === undefined) return
  try {
    const raw = await $.store.get(CLOSED_KEY)
    const found = raw === undefined ? { entries: [] } : parseClosed(await textOf($), raw)
    await update($, closed, (): Closed => ('reason' in found ? { loaded: true, entries: [], reason: found.reason } : { loaded: true, entries: found.entries }))
  } catch (error) {
    await update($, closed, (): Closed => ({ loaded: true, entries: [], reason: error instanceof Error ? error.message : String(error) }))
  }
}

const saveClosed = async ($: EngineInterface, entries: Closed['entries']): Promise<void> => {
  await update($, closed, (x): Closed => ({ loaded: true, entries }))
  try {
    await $.store.set(CLOSED_KEY, closedOf(entries))
  } catch (error) {
    $.ui.toast((await textOf($)).saveClosedFailed(error instanceof Error ? error.message : String(error)))
  }
}

const close = async ($: EngineInterface, runId: string, t: ChiefTask): Promise<void> => {
  await loadClosed($)
  const { entries, reason } = await read($, closed)
  // An unreadable store may be from a newer version (after a plugin downgrade) and hold records of other Runs. Do not overwrite it
  if (reason !== undefined) {
    $.ui.toast((await textOf($)).cannotClose(reason))

    return
  }
  await saveClosed($, [...entries.filter(e => !(e.runId === runId && e.taskId === t.id)), { runId, taskId: t.id, state: stateKeyOf(t) }])
}

const textOf = async ($: EngineInterface): Promise<Strings> => TEXT[await read($, language)]

let busy = false
let again = false

const refreshOnce = async ($: EngineInterface, runId: string): Promise<void> => {
  const failures: Failure[] = []
  try {
    const workerResult = await partial($, 'worker-list', workerCommand(runId), failures)
    const workers = workersOf(workerResult)
    const dispatches = dispatchesOf(workerResult)
    await probeParents($, dispatches)
    const chains = Object.fromEntries(Object.entries(chainsOf(dispatches, parents)).filter(([id, head]) => SAFE_ID.test(id) && SAFE_ID.test(head)).sort(([a], [b]) => a.localeCompare(b)))
    const taskResult = await step($, 'task-list', taskCommand(runId, chains))
    const gateResult = await partial($, 'gate-list', gateCommand(runId), failures)
    const gates = gatesOf(gateResult)
    const mailResult = await partial($, 'inbox', inboxCommand(runId), failures)
    const mails = mailsOf(mailResult)
    const count = (r: Record<string, unknown>) => (typeof r.omitted === 'number' && r.omitted > 0 ? r.omitted : 0)
    const unshown = { workers: count(workerResult), gates: count(gateResult), mails: count(mailResult) }
    const waits = new Map<string, string>()
    const open = list(taskResult.tasks).flatMap(t => {
      const r = record(t)
      const w = typeof r.id === 'string' ? workers.get(r.id) : undefined

      return r.status !== 'completed' && w?.live === true && w.dispatchId !== undefined ? [{ id: String(r.id), dispatchId: w.dispatchId }] : []
    })
    for (const { id, dispatchId } of open.slice(0, MAX_WAIT_PROBES)) {
      try {
        const wait = (await query($, waitCommand(dispatchId))).wait
        if (wait !== null && wait !== undefined) waits.set(id, HUMAN_WAIT)
      } catch {
        // One worker's failed observation does not break the whole board
      }
    }
    const unchecked = new Set(open.slice(MAX_WAIT_PROBES).map(o => o.id))
    const tasks = collapse(tasksOf(taskResult, workers, gates, mails, waits, unchecked), chains)
    const states = new Map<string, { state?: string; ci?: string }>()
    for (const url of [...new Set(tasks.flatMap(t => (t.pr === undefined ? [] : [t.pr.url])))].slice(-MAX_PRS)) states.set(url, await prStatus($, url))
    const withState = tasks.map(t => (t.pr === undefined ? t : { ...t, pr: { url: t.pr.url, ...states.get(t.pr.url) } }))
    const omitted = typeof taskResult.omitted === 'number' ? taskResult.omitted : 0
    const omittedOpen = typeof taskResult.omittedOpen === 'number' ? taskResult.omittedOpen : 0
    const omittedFailed = typeof taskResult.omittedFailed === 'number' ? taskResult.omittedFailed : 0
    // If the Run switched during the queries, drop the old Run's results (check and write in one update)
    await update($, board, x => (x.runId === runId ? { ...x, tasks: withState, omitted, omittedOpen, omittedFailed, failures, unshown, loaded: true } : x))
    const current = await read($, board)
    if (current.runId === runId) {
      if (failures.length === 0) await save($, current)
      await loadClosed($)
      const { entries, reason } = await read($, closed)
      const kept = pruneClosed(entries, runId, current.tasks)
      if (reason === undefined && kept.length !== entries.length) await saveClosed($, kept)
    }
  } catch (e) {
    const failed = e instanceof QueryFailed ? e.failure : failureOf('task-list', e)
    await update($, board, x => (x.runId === runId ? { ...x, failures: [...failures, failed] } : x))
  }
}

const refresh = async ($: EngineInterface): Promise<void> => {
  if (busy) {
    again = true

    return
  }
  busy = true
  try {
    do {
      again = false
      const { runId } = await read($, board)
      if (runId === null) return
      await refreshOnce($, runId)
    } while (again)
  } finally {
    busy = false
  }
}

// Ask orca which Run is bound to this terminal. Not bound (runId null) and a failed query are kept as different states
const discover = async ($: EngineInterface): Promise<void> => {
  // If a hook fixed another Run during the query, do not overwrite it with the old result
  const unpinned = (change: (x: Board) => Board) => update($, board, (x): Board => (x.runId === null ? change(x) : x))
  try {
    const body = await run($, RUN_CURRENT)
    if (body.ok !== true || typeof body.result !== 'object' || body.result === null || !('runId' in body.result)) throw new Error('run-current answered in an unexpected shape')
    const id = (body.result as Record<string, unknown>).runId
    if (typeof id === 'string' && RUN_ID.test(id)) await unpinned(x => ({ ...EMPTY, runId: id, hookSeen: x.hookSeen, timerDown: x.timerDown, tickAt: x.tickAt }))
    else if (id === null || (typeof id === 'string' && id.startsWith('run_legacy'))) await unpinned(x => ({ ...x, runLookup: 'unbound', failures: [] }))
    else throw new Error('run-current answered a runId that is not a Run id')
  } catch (e) {
    await update($, board, (x): Board => (x.runId === null ? { ...x, runLookup: 'failed', failures: [failureOf('run-current', e)] } : x))
  }
}

const pin = ($: EngineInterface, runId: string) => update($, board, x => ({ ...EMPTY, runId, hookSeen: x.hookSeen, timerDown: x.timerDown, tickAt: x.tickAt }))

// To keep the board fresh where classic.PostToolUse is skipped, refetch every 2 minutes after /chief-tasks (read only; stops at session end)
let ticker: Timer | undefined

const markTick = async ($: EngineInterface): Promise<void> => {
  const now = await $.clock.now()
  await update($, board, (x): Board => ({ ...x, tickAt: now, timerDown: false }))
}

// A denied $.clock.every just returns a Timer that does nothing, so the failure is invisible. With no tick for 2 periods, show that it is not running
const checkTimer = async ($: EngineInterface): Promise<void> => {
  if (ticker === undefined) return
  try {
    const now = await $.clock.now()
    await update($, board, (x): Board => (x.tickAt !== null && now - x.tickAt > 2 * PANE_REFRESH_MS ? { ...x, timerDown: true } : x))
  } catch {
    await update($, board, (x): Board => ({ ...x, timerDown: true }))
  }
}

const startTicker = async ($: EngineInterface): Promise<void> => {
  if (ticker !== undefined) return
  try {
    ticker = await $.clock.every(PANE_REFRESH_MS, async () => {
      await markTick($)
      if ((await read($, board)).runId === null) await discover($)
      await refresh($)
    })
    await markTick($)
  } catch {
    await update($, board, (x): Board => ({ ...x, timerDown: true }))
  }
}

// A pressed gate ignores further presses until the answer comes back, and an answered one until it leaves the board (never resolve the same gate twice)
let answering = new Set<string>()

// gate-resolve does not wake the coordinator, so send one line to let the chief carry on
const tell = async ($: EngineInterface, s: Strings, t: ChiefTask, gate: GateInfo, choice: string): Promise<void> => {
  try {
    const sent = await $.prompt.submit({ text: oneLine(s.submitLine(gate.id, choice, t.title), maxSubmitOf(s)) ?? '' })
    if (sent.drop !== undefined) $.ui.toast(s.tellFailed(sent.drop))
  } catch {
    $.ui.toast(s.tellNoPrompt)
  }
}

const answer = async ($: EngineInterface, t: ChiefTask, gate: GateInfo, choice: string): Promise<void> => {
  const s = await textOf($)
  if (answering.has(gate.id)) {
    $.ui.toast(s.answeringAlready(choice))

    return
  }
  answering.add(gate.id)
  $.ui.toast(s.answering(choice))
  let error: string | undefined
  try {
    const body = await run($, resolveCommand(gate.id, choice))
    if (body.ok !== true || record(body.result).status !== 'resolved') error = oneLine(record(body.error).message, 60) ?? 'orca が resolved と答えなかった'
  } catch (e) {
    error = oneLine(e instanceof Error ? e.message : String(e), 60) ?? '問い合わせられない'
  }
  if (error !== undefined) {
    answering.delete(gate.id)
    $.ui.toast(s.answerFailed(choice, s.causeText(error)))

    return
  }
  $.ui.toast(s.answered(choice))
  // $.prompt.submit resolves when the chief's turn starts. Waiting for it would hold the refresh and the press until the chief is idle
  void tell($, s, t, gate, choice)
  drafts.delete(gate.id)
  await refresh($)
}

// Draft free answers are kept per gate and survive board redraws
let drafts = new Map<string, string>()

const answerFree = async ($: EngineInterface, t: ChiefTask, gate: GateInfo, text: string): Promise<void> => {
  const free = freeAnswerOf(await textOf($), text)
  if ('reason' in free) {
    $.ui.toast(free.reason)

    return
  }
  await answer($, t, gate, free.answer)
}

// Question, choice and needs-decision lines, and their continuation lines, are drawn bold
const promptLine = (s: Strings, t: ChiefTask, line: string) => line.startsWith('⚠') || line.startsWith(' ') || line.startsWith(s.question) || (t.gate?.choices ?? []).some((_, i) => line.startsWith(s.choice(i + 1)))

const openPane = async ($: EngineInterface) => $.ui.open({ id: PANE, title: (await textOf($)).title })

export const register: Register = on => {
  ticker = undefined
  parents = new Map()
  settled = new Map()
  answering = new Set()
  drafts = new Map()

  on('session.start', async ($, e, next) => {
    const decided = await languageOf(await $.settings.read({ key: 'language' }), async () => [await $.env.get('LC_ALL'), await $.env.get('LC_MESSAGES'), await $.env.get('LANG')])
    await update($, language, () => decided)
    await $.command.register({ name: 'chief-tasks', description: (await textOf($)).description })
    await loadClosed($)

    return next(e)
  })

  on('classic.PostToolUse', async ($, e, next) => {
    if (!(await read($, board)).hookSeen) await update($, board, x => ({ ...x, hookSeen: true }))
    const command = record(e.tool_input).command
    const orchestration = e.tool_name === 'Bash' && typeof command === 'string' ? orchestrationsOf(command) : []
    if (typeof command === 'string' && orchestration.length > 0 && !command.trimEnd().endsWith(MARKER)) {
      const before = (await read($, board)).runId
      const found = runOf(orchestration, String(record(e.tool_response).stdout ?? ''), before)
      if (found !== undefined && found !== before) {
        await pin($, found)
        void Promise.resolve(openPane($)).catch(() => undefined)
      }
      if (found === undefined && before === null) await discover($)
      await refresh($)
    }

    return next(e)
  })

  on('session.end', async ($, e, next) => {
    ticker?.cancel()
    ticker = undefined

    return next(e)
  })

  on('prompt.submit', async ($, e, next) => {
    await checkTimer($)
    await refresh($)

    return next(e)
  })

  on('command.run', { command: 'chief-tasks' }, async $ => {
    const s = await textOf($)
    await openPane($)
    if ((await read($, board)).runId === null) await discover($)
    await refresh($)
    await checkTimer($)
    await startTicker($)
    const found = await saved($)
    const { board: shown, restored } = viewOf(await read($, board), found !== undefined && 'snapshot' in found ? found.snapshot : undefined)
    const note = restored ? [`(${s.showingSaved})`] : found !== undefined && 'reason' in found && !shown.loaded ? [s.savedUnreadable(found.reason)] : []
    await loadClosed($)
    const { entries, reason } = await read($, closed)
    const closedNote = reason === undefined ? [] : [s.closedUnreadable(reason)]

    return { text: [...linesOf(s, shown.runId, applyClosed(shown.tasks, shown.runId, entries), shown.omitted, shown.showAllDone, shown.omittedOpen, shown.omittedFailed, shown.runLookup, shown.failures, shown.unshown), ...note, ...closedNote, ...hookNoteOf(s, shown.hookSeen), ...timerNoteOf(s, shown.timerDown)].join('\n') }
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Button, Input, Text } = $.ui.resolve(e)
    const s = await textOf($)
    const found = await saved($)
    const { board: shown, restored } = viewOf(await read($, board), found !== undefined && 'snapshot' in found ? found.snapshot : undefined)
    const { runId, omitted, omittedOpen, omittedFailed, showAllDone, failures } = shown
    const closedState = await read($, closed)
    const tasks = applyClosed(shown.tasks, runId, closedState.entries)
    const unreadable = found !== undefined && 'reason' in found && !shown.loaded ? found.reason : undefined
    // The width inside a card is the pane minus the frame borders and side padding (4 columns each). Text wraps only at spaces, so lines are split here by display width
    const cardWidth = Math.max(20, ((e.props as { bodyColumns?: number }).bodyColumns ?? 80) - 8)
    const COLOR = { waiting: 'magenta', failed: 'red', working: 'yellow', todo: undefined, done: 'green' } as const

    return (
      <Box flexDirection="column" borderStyle="round" borderColor="yellow" paddingX={1}>
        <Text bold color="yellow" wrap="truncate-end">{s.title}</Text>
        {runId === null && <Text dimColor wrap="truncate-end">{noRunOf(s, shown.runLookup)}</Text>}
        {runId !== null && <Text dimColor wrap="truncate-end">{`Run ${runId}`}</Text>}
        {(runId === null ? reasonsOf(s, failures) : failureLinesOf(s, failures, tasks.length > 0)).map(line => (
          <Text key={line} color="red" wrap="truncate-end">{line}</Text>
        ))}
        {[...hookNoteOf(s, shown.hookSeen), ...timerNoteOf(s, shown.timerDown)].map(n => <Text key={n} dimColor wrap="truncate-end">{n}</Text>)}
        {restored && <Text dimColor wrap="truncate-end">{s.showingSaved}</Text>}
        {unreadable !== undefined && <Text color="red" wrap="truncate-end">{s.savedUnreadable(unreadable)}</Text>}
        {closedState.reason !== undefined && <Text color="red" wrap="truncate-end">{s.closedUnreadable(closedState.reason)}</Text>}
        {tasks.length > 0 && <Text bold wrap="truncate-end">{summaryOf(s, tasks)}</Text>}
        {omittedText(s, omitted, omittedOpen, omittedFailed) !== undefined && <Text dimColor wrap="truncate-end">{omittedText(s, omitted, omittedOpen, omittedFailed)}</Text>}
        {unshownLinesOf(s, shown.unshown).map(line => (
          <Text key={line} color="magenta" wrap="truncate-end">{line}</Text>
        ))}
        {phaseOrder.flatMap(p => {
          const { shown, hidden } = groupOf(tasks, p, showAllDone)
          const total = shown.length + hidden

          return total === 0
            ? []
            : [
                <Box key={`g-${p}`} flexDirection="column" marginTop={1}>
                  <Text bold color={COLOR[p]} wrap="wrap">{`${markOf(p)} ${labelOf(s, p)} (${total})`}</Text>
                  {shown.map(t => (
                    <Box key={t.id} flexDirection="column" borderStyle="round" borderColor={t.closed === true ? 'gray' : phaseOf(t) === 'waiting' ? 'magenta' : COLOR[phaseOf(t)]} paddingX={1}>
                      {cardOf(s, t).flatMap((line, i) =>
                        rowsOf(line, cardWidth).map((row, k) => (
                          <Text key={`${i}:${k}`} bold={i === 0 || line.startsWith('⚠')} color={line.startsWith('⚠') && t.closed !== true ? 'magenta' : undefined} dimColor={t.closed === true || (i > 0 && !promptLine(s, t, line))} wrap="truncate-end">
                            {row === '' ? ' ' : row}
                          </Text>
                        )),
                      )}
                      {t.gate !== undefined && !answerable(t.gate.choices) && (
                        <Text key="gate" color="magenta" wrap="wrap">{s.choicesTooLong(MAX_CHOICE)}</Text>
                      )}
                      {t.gate !== undefined && answerable(t.gate.choices) && (
                        // A button is a one-line part that cannot wrap, so draw only the number and lay them out in a wrapping row. The full text goes in the "Choice N:" line above and in label
                        <Box key="gate" flexDirection="row" flexWrap="wrap" columnGap={2}>
                          {t.gate.choices.map((choice, i) => (
                            <Button key={`gate:${t.id}:${i}`} label={choice} onPress={() => answer($, t, t.gate as GateInfo, choice)}>
                              {String(i + 1)}
                            </Button>
                          ))}
                        </Box>
                      )}
                      {t.gate !== undefined && (
                        <Input
                          key={`free:${t.gate.id}`}
                          label={s.freeLabel}
                          placeholder={s.freePlaceholder}
                          submitLabel={s.freeSubmit}
                          value={drafts.get(t.gate.id) ?? ''}
                          onInput={value => drafts.set((t.gate as GateInfo).id, value)}
                          onSubmit={value => answerFree($, t, t.gate as GateInfo, value)}
                        />
                      )}
                      {phaseOf(t) === 'failed' && runId !== null && (
                        <Button key={`close:${t.id}`} onPress={() => close($, runId, t)}>
                          {s.close}
                        </Button>
                      )}
                    </Box>
                  ))}
                  {p === 'done' && total > DONE_SHOWN && (
                    <Button key="done-toggle" onPress={() => update($, board, x => ({ ...x, showAllDone: !x.showAllDone }))}>
                      {showAllDone ? s.showRecent(DONE_SHOWN) : s.showMore(hidden)}
                    </Button>
                  )}
                </Box>,
              ]
        })}
      </Box>
    )
  })
}
