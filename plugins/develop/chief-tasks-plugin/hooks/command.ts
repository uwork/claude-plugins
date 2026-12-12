// Find the `orca orchestration <sub> ...` that actually runs in a Bash command string.
// Text inside quotes, heredocs, comments and echo arguments is not run, so it is not picked up. This is not a full shell parser:
// it handles only separators (; | & newline ( ) `), quotes, backslashes and heredocs.

type Words = string[]

type Split = { commands: Words[]; nested: string[] }

// `$( )` inside double quotes or backquotes is run, so its content is taken out separately
const matchParen = (s: string, from: number): number => {
  let depth = 1
  let q: string | null = null
  for (let i = from; i < s.length; i++) {
    const c = s[i] as string
    if (q !== null) {
      if (c === '\\' && q === '"') i++
      else if (c === q) q = null
    } else if (c === "'" || c === '"') q = c
    else if (c === '(') depth++
    else if (c === ')' && --depth === 0) return i
  }

  return s.length
}

const splitCommands = (cmd: string): Split => {
  const nested: string[] = []
  const out: Words[] = []
  let words: Words = []
  let cur = ''
  let has = false
  let quote: '"' | "'" | null = null
  let heredoc: { tag: string; dash: boolean } | null = null
  const endWord = () => {
    if (has) words.push(cur)
    cur = ''
    has = false
  }
  const endCommand = () => {
    endWord()
    if (words.length > 0) out.push(words)
    words = []
  }
  for (let i = 0; i < cmd.length; i++) {
    const c = cmd[i] as string
    if (quote === "'") {
      if (c === "'") quote = null
      else cur += c
      continue
    }
    if (quote === '"') {
      if (c === '"') quote = null
      else if (c === '\\' && cmd[i + 1] === '\n') i++
      else if (c === '\\' && i + 1 < cmd.length) cur += cmd[++i]
      else if (c === '$' && cmd[i + 1] === '(') {
        const end = matchParen(cmd, i + 2)
        nested.push(cmd.slice(i + 2, end))
        i = end
      } else if (c === '`') {
        const end = cmd.indexOf('`', i + 1)
        nested.push(cmd.slice(i + 1, end === -1 ? cmd.length : end))
        i = end === -1 ? cmd.length : end
      } else cur += c
      continue
    }
    if (c === "'" || c === '"') {
      quote = c
      has = true
      continue
    }
    if (c === '\\' && cmd[i + 1] === '\n') {
      i++
      continue
    }
    if (c === '\\') {
      cur += cmd[++i] ?? ''
      has = true
      continue
    }
    if (c === '#' && !has) {
      while (i + 1 < cmd.length && cmd[i + 1] !== '\n') i++
      continue
    }
    if (c === '<' && cmd[i + 1] === '<' && cmd[i + 2] !== '<') {
      const m = /^<<(-?)\s*(?:'([^']*)'|"([^"]*)"|([^\s;|&()<>]+))/.exec(cmd.slice(i))
      if (m !== null) {
        heredoc = { tag: m[2] ?? m[3] ?? m[4] ?? '', dash: m[1] === '-' }
        i += m[0].length - 1
        endWord()
        continue
      }
    }
    if (c === '\n') {
      endCommand()
      if (heredoc !== null) {
        let at = i + 1
        while (at < cmd.length) {
          const end = cmd.indexOf('\n', at)
          const line = cmd.slice(at, end === -1 ? cmd.length : end)
          at = end === -1 ? cmd.length : end + 1
          if ((heredoc.dash ? line.replace(/^\t+/, '') : line) === heredoc.tag) break
        }
        i = at - 1
        heredoc = null
      }
      continue
    }
    if (c === ';' || c === '|' || c === '&' || c === '(' || c === ')' || c === '`') {
      endCommand()
      continue
    }
    if (c === ' ' || c === '\t') {
      endWord()
      continue
    }
    cur += c
    has = true
  }
  endCommand()

  return { commands: out, nested }
}

const WRAPPERS = new Set(['env', 'time', 'command', 'exec', 'sudo', 'nohup', 'nice', 'stdbuf', 'ionice', 'setsid', 'timeout', 'xargs', 'then', 'do', 'else', 'elif', 'if', 'while', 'until', '!', '{'])
const SHELLS = new Set(['bash', 'sh', 'zsh', 'dash', 'ksh'])
const base = (w: string | undefined): string => (w ?? '').split('/').pop() ?? ''

export type Orchestration = { sub: string; args: string[]; run?: string }

const fromOrca = (words: string[], at: number): Orchestration | undefined => {
  // Flags may come before orchestration, as in `orca --json orchestration ...`
  let j = at + 1
  while (j < words.length && /^-/.test(words[j] as string)) j++
  if (words[j] !== 'orchestration' || words[j + 1] === undefined) return undefined
  const args = words.slice(j + 2)
  const k = args.findIndex(a => a === '--run' || a.startsWith('--run='))
  const flag = k === -1 ? undefined : args[k]
  const run = flag === undefined ? undefined : flag.startsWith('--run=') ? flag.slice('--run='.length) : args[k + 1]

  return { sub: words[j + 1] as string, args, ...(run === undefined ? {} : { run }) }
}

const collect = (command: string, depth: number, out: Orchestration[]): void => {
  const { commands, nested } = splitCommands(command)
  for (const words of commands) {
    let i = 0
    while (i < words.length && (/^[A-Za-z_]\w*=/.test(words[i] as string) || ['then', 'do', 'else', 'elif', 'if', 'while', 'until', '!', '{'].includes(words[i] as string))) i++
    const prog = base(words[i])
    if (prog === 'orca') {
      const o = fromOrca(words, i)
      if (o !== undefined) out.push(o)
    } else if (WRAPPERS.has(prog)) {
      // sudo -u bob orca … / nice -n 5 orca … / timeout -s KILL 5 orca … / xargs -I{} orca …: skip the wrapper's arguments and read from the first orca
      let j = i + 1
      let positional = prog === 'timeout' ? 1 : 0
      while (j < words.length && base(words[j]) !== 'orca') {
        const w = words[j] as string
        const afterOption = /^-/.test(words[j - 1] as string) && j - 1 > i
        if (/^-/.test(w) || afterOption || /^[A-Za-z_]\w*=/.test(w)) j++
        else if (positional > 0) {
          positional--
          j++
        } else break
      }
      if (base(words[j]) !== 'orca') j = -1
      if (j !== -1) {
        const o = fromOrca(words, j)
        if (o !== undefined) out.push(o)
      }
    } else if ((SHELLS.has(prog) || prog === 'eval') && depth < 3) {
      const c = prog === 'eval' ? i : words.findIndex((w, k) => k > i && /^-[a-z]*c[a-z]*$/.test(w))
      const script = prog === 'eval' ? words.slice(i + 1).join(' ') : c === -1 ? undefined : words[c + 1]
      if (script !== undefined) collect(script, depth + 1, out)
    }
  }
  if (depth < 3) for (const inner of nested) collect(inner, depth + 1, out)
}

export const orchestrationsOf = (command: string): Orchestration[] => {
  const out: Orchestration[] = []
  collect(command, 0, out)

  return out
}

export const orchestrationOf = (command: string): Orchestration | undefined => orchestrationsOf(command)[0]
