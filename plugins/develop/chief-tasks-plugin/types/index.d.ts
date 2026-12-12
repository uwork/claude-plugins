export type Language = 'ja' | 'en'

export type Phase = 'done' | 'working' | 'waiting' | 'failed' | 'todo'

export type PrInfo = { url: string; state?: string; ci?: string }

export type GateInfo = { id: string; choices: string[] }

export type ChiefTask = {
  id: string
  title: string
  status: string
  role: 'impl' | 'verify'
  dispatchId?: string
  outcome?: string
  workerState?: string
  workerOutcome?: string
  workerTerminal?: string
  waitUnchecked?: boolean
  waitingFor?: string
  question?: string
  questionLines?: string[]
  result?: string
  unresolved?: string
  pr?: PrInfo
  gate?: GateInfo
  history?: ChiefTask[]
  closed?: true
}

export type ClosedEntry = { runId: string; taskId: string; state: string }
export type Closed = { loaded: boolean; entries: ClosedEntry[]; reason?: string }

export type RunLookup = 'pending' | 'unbound' | 'failed'
export type Unshown = { workers: number; gates: number; mails: number }
export type Failure = { query: 'run-current' | 'worker-list' | 'task-list' | 'gate-list' | 'inbox'; reason: string }
export type Board = { runId: string | null; tasks: ChiefTask[]; omitted: number; omittedOpen: number; omittedFailed: number; showAllDone: boolean; failures: Failure[]; unshown: Unshown; loaded: boolean; runLookup: RunLookup; hookSeen: boolean; timerDown: boolean; tickAt: number | null }

export type Snapshot = { version: 1; runId: string; tasks: ChiefTask[]; omitted: number; omittedOpen: number; omittedFailed: number }

declare module 'claude-code' {
  interface PluginState {
    'chief-tasks-plugin': { board: Shaped<Board>; closed: Shaped<Closed>; language: Shaped<Language> }
  }
}
