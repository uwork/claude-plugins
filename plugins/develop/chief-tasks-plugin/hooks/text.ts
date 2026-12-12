import type { Failure, Language, Phase, RunLookup } from '../types'

import { GATE_WAIT, HUMAN_WAIT, MAIL_WAIT } from './board'

const UNSAFE_JA = '表示できない文字(改行・制御文字・ゼロ幅・bidi 制御)がある'

export const JA = {
  title: 'chief のタスク',
  description: 'chief が管理している Orca のタスクを表示する(右ペインを開く)',
  phase: { done: '完了', working: '作業中', waiting: '待ち', failed: '失敗', todo: '未着手' } as Record<Phase, string>,
  role: { impl: '実装', verify: '検証', decide: '判断' },
  closedFailed: '閉じた(失敗)',
  asking: '質問中',
  doneReportFailed: '終了(報告は失敗)',
  doneOk: '終了(成功)',
  doneFailed: '終了(失敗)',
  attention: '⚠ 要判断: ',
  question: '質問: ',
  choice: (n: number) => `選択肢 ${n}: `,
  waitingOn: '待ち: ',
  waitUnchecked: '人の入力待ち: 未確認(問い合わせ数の上限)',
  handedOver: (state: string) => `worker: ${state}(引き継ぎ済み)`,
  workerOutcome: (outcome: string) => `(${outcome})`,
  terminal: (state: string) => ` / 端末 ${state}`,
  reportFailed: (outcome: string) => `報告の結果: ${outcome}(Task は完了)`,
  result: '結果: ',
  earlier: (n: number, list: string) => `他 ${n} 件: ${list}`,
  chainFailed: (n: number) => `鎖の履歴に失敗 ${n}`,
  more: (n: number) => `ほか ${n} 件`,
  omittedFailed: (n: number) => `失敗 ${n} 件`,
  omittedOpen: (n: number) => `未完了 ${n} 件`,
  omittedOld: (n: number) => `古い完了 ${n} 件`,
  omitted: (parts: string[]) => `(省略: ${parts.join('・')})`,
  noRun: {
    pending: 'Run を確かめていません(/chief-tasks で確かめます)',
    unbound: 'この端末に紐づいた Orca の Run はありません',
    failed: '⚠ orca に問い合わせられません(Run を確かめられませんでした)',
  } as Record<RunLookup, string>,
  failed: '⚠ orca に問い合わせられません',
  stale: '以下は最後に読めた状況です(いまの Orca と違うことがあります)',
  // In a refresh where task-list was read, only what the failed queries cover is missing. It is not filled with old values; the board says it is missing
  missing: {
    'worker-list': 'worker の状態と follow-up のまとまりは、この更新では読めていません',
    'gate-list': '未解決の gate は、この更新では読めていません(要判断と答えるボタンが欠けていることがあります)',
    inbox: 'worker の未応答のメールは、この更新では読めていません(要判断が欠けていることがあります)',
  } as Partial<Record<Failure['query'], string>>,
  reason: '理由: ',
  unshownWorkers: (n: number) => `worker がほか ${n} 件あり、読みきれていません(古い worker の状態が欠けていることがあります)`,
  unshownGates: (n: number) => `gate がほか ${n} 件あり、表示しきれていません(要判断と答えるボタンが欠けていることがあります)`,
  unshownMails: (n: number) => `worker のメールがほか ${n} 件あり、読みきれていません(要判断が欠けていることがあります)`,
  timerDown: '2 分ごとの更新は動いていません(更新は prompt を送ったときだけ)',
  hookMissing: 'classic.PostToolUse はまだ届いていません(更新は 2 分ごとと、prompt を送ったとき)',
  freeEmpty: '自由入力が空です',
  freeTooLong: (max: number, length: number) => `自由入力は ${max} 字までです(${length} 字)`,
  savedNotObject: '保存した状況がオブジェクトではない',
  savedVersion: (found: string, readable: number) => `保存した状況の版が ${found}(読めるのは ${readable})`,
  savedRunId: '保存した状況の runId が文字列ではない',
  savedRunIdUnsafe: `保存した状況の runId に${UNSAFE_JA}`,
  savedTasks: '保存した状況の tasks が配列ではない',
  savedTaskShape: (i: number) => `保存した状況の tasks[${i}] の形が違う`,
  savedTaskUnsafe: (i: number) => `保存した状況の tasks[${i}] に${UNSAFE_JA}`,
  savedCount: (key: string) => `保存した状況の ${key} が 0 以上の整数ではない`,
  closedNotObject: '閉じた Task の保存がオブジェクトではない',
  closedVersion: (found: string, readable: number) => `閉じた Task の保存の版が ${found}(読めるのは ${readable})`,
  closedEntries: '閉じた Task の保存の entries が配列ではない',
  closedEntryShape: (i: number) => `閉じた Task の保存の entries[${i}] の形が違う`,
  closedEntryUnsafe: (i: number) => `閉じた Task の保存の entries[${i}] に${UNSAFE_JA}`,
  showingSaved: '保存した状況を表示中',
  savedUnreadable: (reason: string) => `⚠ 保存した状況を読めません: ${reason}`,
  closedUnreadable: (reason: string) => `⚠ 閉じた Task の保存を読めません: ${reason}`,
  choicesTooLong: (max: number) => `選択肢が長すぎます(${max} 字まで)。自由入力か chief の会話で答えてください`,
  freeLabel: '自由入力',
  freePlaceholder: '選択肢にない答えを書いて Enter',
  freeSubmit: '答える',
  close: '閉じる',
  showRecent: (n: number) => `直近 ${n} 件だけにする`,
  showMore: (n: number) => `ほか ${n} 件を表示`,
  saveFailed: (error: string) => `状況を保存できません: ${error}`,
  saveClosedFailed: (error: string) => `閉じた状態を保存できません: ${error}`,
  cannotClose: (reason: string) => `閉じた Task の保存を読めないので、閉じません: ${reason}`,
  tellFailed: (drop: string) => `chief に伝えられませんでした(${drop})`,
  tellNoPrompt: 'chief に伝えられませんでした(プロンプトに送れない)',
  answeringAlready: (choice: string) => `gate に答えている最中です(「${choice}」は送りません)`,
  answering: (choice: string) => `gate に「${choice}」と答えています…`,
  answerFailed: (choice: string, error: string) => `gate に「${choice}」と答えられませんでした(${error})`,
  answered: (choice: string) => `gate に「${choice}」と答えました`,
  submitLine: (gateId: string, answer: string, title: string) => `gate ${gateId} に ${answer} と答えた(Task ${title})`,
  // Stored values (what a task waits on, unresolved, CI, failure reasons) stay Japanese strings whatever the language, and are translated only when drawn
  waitText: (code: string) => code,
  unresolvedText: (code: string) => code,
  ciText: (code: string) => code,
  causeText: (code: string) => code,
}

export type Strings = typeof JA

const CAUSES: [RegExp, (m: RegExpExecArray) => string][] = [
  [/^時間切れ\((\d+) 秒\)/, m => `timed out (${m[1]} s)`],
  [/^出力が Bash の上限\(30,000 バイト\)で切れて、JSON として読めません/, () => 'the output was cut at the Bash limit (30,000 bytes) and is not JSON'],
  [/^出力を JSON として読めません\((\d+) バイト\)/, m => `the output is not JSON (${m[1]} bytes)`],
  [/^拒否されました/, () => 'denied'],
  [/^Bash が失敗しました/, () => 'Bash failed'],
  [/^出力が空です/, () => 'the output is empty'],
  [/^orca がエラーを返しました/, () => 'orca returned an error'],
  [/^PR の URL を読めません/, () => 'cannot read the PR URL'],
  [/^PR の状態を読めません/, () => 'cannot read the PR state'],
  [/^head の commit を読めません/, () => 'cannot read the head commit'],
  [/^CI を読めません/, () => 'cannot read the CI'],
  [/^理由不明/, () => 'unknown reason'],
  [/^問い合わせられない/, () => 'cannot query'],
  [/^orca が resolved と答えなかった/, () => 'orca did not answer resolved'],
]

// Translate only the fixed phrase at the start of a reason; the following (<text from orca or Bash>) is shown as it is
const causeEn = (code: string): string => {
  for (const [pattern, en] of CAUSES) {
    const m = pattern.exec(code)
    if (m === null) continue
    const rest = code.slice(m[0].length)

    return `${en(m)}${rest.startsWith('(') ? ` ${rest}` : rest}`
  }

  return code
}

const CI_EN: Record<string, string> = { 'CI なし': 'no CI', 'CI 失敗': 'CI failed', 'CI 実行中': 'CI running', 'CI 成功': 'CI passed', 'CI 不明': 'CI unknown' }
const CI_FETCH = 'CI 取得失敗('

const ciEn = (code: string): string => (code.startsWith(CI_FETCH) && code.endsWith(')') ? `CI fetch failed (${causeEn(code.slice(CI_FETCH.length, -1))})` : (CI_EN[code] ?? code))

const unresolvedEn = (code: string): string => {
  const marked = /^未解決: (.*)$/.exec(code)?.[1]
  if (marked !== undefined) return `Unresolved: ${marked === 'なし' ? 'none' : marked === 'あり' ? 'yes' : (/^(\d+) 件$/.exec(marked)?.[1] ?? marked)}`
  const n = /^指摘 (\d+) 件\(報告時点\)$/.exec(code)?.[1]

  return n === undefined ? code : `${n} finding${n === '1' ? '' : 's'} (at report time)`
}

const waitEn = (code: string): string => {
  if (code === GATE_WAIT) return 'user decision'
  if (code === HUMAN_WAIT) return 'human input'
  const mail = MAIL_WAIT.exec(code)?.[1]

  return mail === undefined ? code : `worker ${mail} (unanswered)`
}

const UNSAFE_EN = 'characters that cannot be shown (line breaks, control characters, zero-width, bidi controls)'

const EN: Strings = {
  title: 'chief tasks',
  description: 'Show the Orca tasks the chief manages (opens the right pane)',
  phase: { done: 'Done', working: 'Working', waiting: 'Waiting', failed: 'Failed', todo: 'Not started' },
  role: { impl: 'implement', verify: 'verify', decide: 'decide' },
  closedFailed: 'Closed (failed)',
  asking: 'Asking',
  doneReportFailed: 'Finished (report failed)',
  doneOk: 'Finished (succeeded)',
  doneFailed: 'Finished (failed)',
  attention: '⚠ Needs decision: ',
  question: 'Question: ',
  choice: n => `Choice ${n}: `,
  waitingOn: 'Waiting on: ',
  waitUnchecked: 'Waiting on human input: not checked (query limit reached)',
  handedOver: state => `worker: ${state} (handed over)`,
  workerOutcome: outcome => ` (${outcome})`,
  terminal: state => ` / terminal ${state}`,
  reportFailed: outcome => `Report outcome: ${outcome} (task completed)`,
  result: 'Result: ',
  earlier: (n, list) => `${n} earlier: ${list}`,
  chainFailed: n => `${n} failed earlier in chains`,
  more: n => `${n} more`,
  omittedFailed: n => `${n} failed`,
  omittedOpen: n => `${n} open`,
  omittedOld: n => `${n} older done`,
  omitted: parts => `(Omitted: ${parts.join(', ')})`,
  noRun: {
    pending: 'Run not checked yet (/chief-tasks checks it)',
    unbound: 'No Orca Run is bound to this terminal',
    failed: '⚠ Cannot query orca (could not check the Run)',
  },
  failed: '⚠ Cannot query orca',
  stale: 'Below is the last board that could be read (Orca may have changed since)',
  missing: {
    'worker-list': 'Worker states and follow-up chains could not be read in this refresh',
    'gate-list': 'Open gates could not be read in this refresh (decisions and answer buttons may be missing)',
    inbox: 'Unanswered worker mail could not be read in this refresh (decisions may be missing)',
  },
  reason: 'Reason: ',
  unshownWorkers: n => `${n} more workers could not be read (older worker states may be missing)`,
  unshownGates: n => `${n} more gates could not be shown (decisions and answer buttons may be missing)`,
  unshownMails: n => `${n} more worker mails could not be read (decisions may be missing)`,
  timerDown: 'The 2-minute refresh is not running (the board refreshes only when a prompt is sent)',
  hookMissing: 'classic.PostToolUse has not arrived yet (the board refreshes every 2 minutes and when a prompt is sent)',
  freeEmpty: 'The free answer is empty',
  freeTooLong: (max, length) => `A free answer can be up to ${max} characters (this one is ${length})`,
  savedNotObject: 'The saved board is not an object',
  savedVersion: (found, readable) => `The saved board is version ${found} (only version ${readable} can be read)`,
  savedRunId: "The saved board's runId is not a string",
  savedRunIdUnsafe: `The saved board's runId has ${UNSAFE_EN}`,
  savedTasks: "The saved board's tasks field is not an array",
  savedTaskShape: i => `The saved board's tasks[${i}] has the wrong shape`,
  savedTaskUnsafe: i => `The saved board's tasks[${i}] has ${UNSAFE_EN}`,
  savedCount: key => `The saved board's ${key} is not an integer of 0 or more`,
  closedNotObject: 'The closed-task store is not an object',
  closedVersion: (found, readable) => `The closed-task store is version ${found} (only version ${readable} can be read)`,
  closedEntries: "The closed-task store's entries field is not an array",
  closedEntryShape: i => `The closed-task store's entries[${i}] has the wrong shape`,
  closedEntryUnsafe: i => `The closed-task store's entries[${i}] has ${UNSAFE_EN}`,
  showingSaved: 'Showing the saved board',
  savedUnreadable: reason => `⚠ Cannot read the saved board: ${reason}`,
  closedUnreadable: reason => `⚠ Cannot read the closed-task store: ${reason}`,
  choicesTooLong: max => `The choices are too long (up to ${max} characters each). Use the free answer, or answer in the chief's conversation`,
  freeLabel: 'Free answer',
  freePlaceholder: 'Write an answer not in the choices and press Enter',
  freeSubmit: 'Answer',
  close: 'Close',
  showRecent: n => `Show only the latest ${n}`,
  showMore: n => `Show ${n} more`,
  saveFailed: error => `Cannot save the board: ${error}`,
  saveClosedFailed: error => `Cannot save the closed state: ${error}`,
  cannotClose: reason => `Cannot read the closed-task store, so not closing: ${reason}`,
  tellFailed: drop => `Could not tell the chief (${drop})`,
  tellNoPrompt: 'Could not tell the chief (cannot submit to the prompt)',
  answeringAlready: choice => `Already answering this gate ("${choice}" was not sent)`,
  answering: choice => `Answering the gate with "${choice}"…`,
  answerFailed: (choice, error) => `Could not answer the gate with "${choice}" (${error})`,
  answered: choice => `Answered the gate with "${choice}"`,
  submitLine: (gateId, answer, title) => `Answered gate ${gateId} with ${answer} (task ${title})`,
  waitText: waitEn,
  unresolvedText: unresolvedEn,
  ciText: ciEn,
  causeText: causeEn,
}

export const TEXT: Record<Language, Strings> = { ja: JA, en: EN }

// Environment variables are read in POSIX precedence (LC_ALL → LC_MESSAGES → LANG)
export const languageOf = async (setting: unknown, locales: () => Promise<(string | undefined)[]>): Promise<Language> => {
  if (typeof setting === 'string' && setting.trim() !== '') {
    const v = setting.trim().toLowerCase()

    return v.startsWith('ja') || v.includes('日本語') ? 'ja' : 'en'
  }

  return (await locales()).find(l => l !== undefined && l !== '')?.startsWith('ja') === true ? 'ja' : 'en'
}
