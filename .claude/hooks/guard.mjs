// Claude Code runs this before every shell command (settings.json, "PreToolUse").
//
// It refuses four commands, and says what to do instead:
//   build     building the website into the folder the running app serves
//   worktree  a branch's worktree outside .claude/worktrees, where Claude Code loads no CLAUDE.md or rules
//   search    a `grep -r` that would also read backend/.env
//   clean     git clean, which can delete the database, the data and the keys at once: git ignores all three
// The deny rules in settings.json cover .env and git clean too, but not `grep -r` or `git -C . clean` (tried as well).
// And once a session it names the rules for the files in a command. Claude Code loads those itself when a file is opened
// with Read, or with cat or grep alone, but not after `cd ... &&`, in a pipe or from a script (tried on 27 Dec 2026).
//
// It reads the words of a command, so it catches a slip. It isn't a lock.
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { connect } from 'node:net'
import { homedir } from 'node:os'
import { dirname, join, posix, relative, resolve, sep } from 'node:path'
import { pathToFileURL } from 'node:url'
import { hookInput, log, mainFolder, readLog } from './shared.mjs'

const windows = process.platform === 'win32'
const same = (a, b) => (windows ? a.toLowerCase() === b.toLowerCase() : a === b)
const unquoted = (text) => text.trim().replace(/^(['"])(.*)\1$/, '$2')

function place(dir, path) {
  let p = unquoted(path).replace(/^~(?=$|[\\/])/, homedir())
  if (windows) p = p.replace(/^\/([a-z])(?=\/|$)/i, '$1:') // Git Bash writes C:\ as /c/
  return resolve(dir, p)
}

// The simple commands in a shell command. Quoted text and here-documents are data, whatever they say.
function split(command) {
  const code = command
    .replace(/(<<-?\s*(['"]?)(\w+)\2[^\n]*\n)[\s\S]*?\n[ \t]*\3[ \t]*(?=\n|$)/g, '$1')
    .replace(/@(['"])\r?\n[\s\S]*?\r?\n\1@/g, "''")
  const parts = ['']
  let quote = ''
  for (let i = 0; i < code.length; i++) {
    const c = code[i]
    if (quote) quote = c === quote ? '' : quote
    else if (c === '"' || c === "'") quote = c
    else if (/[;\n|]/.test(c) || (c === '&' && code[i - 1] !== '>' && code[i + 1] !== '>')) {
      parts.push('')
      continue
    }
    parts[parts.length - 1] += c
  }
  return parts.map((part) => part.trim().replace(/^[({]\s*/, '').replace(/\s*[)}]$/, '')).filter(Boolean)
}

// Each simple command with the folder it runs in, following `cd` and variables set on the way.
export function steps(command, cwd) {
  const vars = {}
  const found = []
  let dir = cwd
  for (const part of split(command)) {
    const text = part.replace(/\$\{?(\w+)\}?/g, (whole, name) => vars[name] ?? whole)
    const set = /^(?:export\s+)?\$?(\w+)\s*=\s*("[^"]*"|'[^']*'|\S*)$/.exec(part)
    const cd = /^(?:cd|pushd|Set-Location)\s+(?:-(?:Literal)?Path\s+)?(.+)$/i.exec(text)
    if (set) vars[set[1]] = unquoted(set[2].replace(/\$\{?(\w+)\}?/g, (whole, name) => vars[name] ?? whole))
    else if (cd) dir = place(dir, cd[1])
    else found.push({ dir, text: text.replace(/^(?:\w+=("[^"]*"|'[^']*'|\S*)\s+|timeout\s+\S+\s+|time\s+)+/, '') })
  }
  return found
}

const BUILD = /^(?:npx\s+(?:-\S+\s+)*|(?:node\s+)?\S*[\\/])?vite(?:\.js|\.cmd)?\s+build\b|^npm(?:\.cmd)?\s+(?:\S+\s+)*run\s+build\b/
const inside = (path, folder) => same(path, folder) || path.toLowerCase().startsWith(folder.toLowerCase() + sep)
const option = (text, name) => new RegExp(`${name}[= ]("[^"]*"|'[^']*'|\\S+)`).exec(text)?.[1]

// The folders and files a recursive grep reads.
function searched(text, dir) {
  if (!/^grep\s/.test(text) || !/\s(-[a-zA-Z]*[rR]|--recursive)/.test(text) || /--(include|exclude)/.test(text)) return []
  const words = text.replace(/\s-([ABCm]\s*\d+|[ef]\s*("[^"]*"|'[^']*'|\S+))/g, ' -e').match(/"[^"]*"|'[^']*'|\S+/g).slice(1)
  const plain = words.filter((word) => !/^-|^\d?>/.test(word))
  const places = words.includes('-e') ? plain : plain.slice(1) // without -e, the first is what it looks for
  return (places.length ? places : ['.']).map((path) => place(dir, path.replace(/[\\/]?\*$/, '') || '.'))
}

export function refusal({ dir, text }, live) {
  if (searched(text, dir).some((path) => inside(join(live, 'backend', '.env'), path)))
    return {
      rule: 'search',
      why:
        'This search would also read backend/.env, which holds the keys. Use the Grep tool or `git grep -n`: they skip files ' +
        'that git ignores, and node_modules with them. Or name a folder below backend, such as backend/app.',
    }
  if (BUILD.test(text)) {
    const website = place(dir, option(text, '--prefix') ?? '.')
    const into = place(website, option(text, '--outDir') ?? 'dist')
    if (same(into, join(live, 'frontend', 'dist')))
      return {
        rule: 'build',
        why:
          'The running app serves frontend/dist from this folder, so a build here goes live at once, on top of older server ' +
          'code. Build somewhere else: npx vite build --outDir <another folder> --emptyOutDir. To update the app itself, ' +
          'ask Kush to run "Restart Job Tracker.cmd".',
      }
  }
  if (/^git\s+(?:-\S+\s+\S+\s+)*clean\b/.test(text))
    return {
      rule: 'clean',
      why:
        "git clean can delete what git doesn't keep: here that's also the database, backend/data and the keys. Delete the " +
        'files you mean by name.',
    }
  if (/^git\s+(?:-C\s+\S+\s+)?worktree\s+add\b/.test(text) && !/\s(--detach|-d)\s|\.claude[\\/]+worktrees[\\/]/.test(text))
    return {
      rule: 'worktree',
      why:
        "Make a branch's worktree with the EnterWorktree tool: it goes in .claude/worktrees. Elsewhere, such as in the " +
        "scratchpad, Claude Code loads no CLAUDE.md or rules, and the checks before you finish don't look there. For a copy " +
        'of an older version to compare with, add --detach.',
    }
  return null
}

// The rule files whose `paths` cover a file the command names, also inside a script it runs.
export function rulesFor(command, cwd) {
  const names = [...command.matchAll(/[\w.~:\\/-]+\.[a-z]{1,5}\b/gi)].map((m) => m[0])
  const found = new Set()
  for (const dir of new Set([cwd, ...steps(command, cwd).map((step) => step.dir)])) {
    let root = dir
    while (!existsSync(join(root, '.claude', 'rules')) && dirname(root) !== root) root = dirname(root)
    const rules = join(root, '.claude', 'rules')
    const files = names.map((name) => relative(root, place(dir, name)).replaceAll('\\', '/'))
    for (const rule of existsSync(rules) ? readdirSync(rules) : [])
      if (patterns(join(rules, rule)).some((glob) => files.some((file) => posix.matchesGlob(file, glob)))) found.add(rule)
  }
  return [...found].sort()
}

export function patterns(ruleFile) {
  const head = /^---\r?\n([\s\S]*?)\r?\n---/.exec(readFileSync(ruleFile, 'utf8'))?.[1] ?? ''
  return [...head.matchAll(/^\s*-\s*["']?(.+?)["']?\s*$/gm)].map((m) => m[1])
}

const appIsRunning = () =>
  new Promise((done) => {
    const socket = connect({ port: 8000, host: '127.0.0.1', timeout: 500 })
    const answer = (yes) => (socket.destroy(), done(yes))
    socket.on('connect', () => answer(true)).on('error', () => answer(false)).on('timeout', () => answer(false))
  })

async function main() {
  const { cwd, session_id: session, tool_input: { command = '' } = {} } = hookInput()
  const live = /\b(build|worktree|grep|clean)\b/.test(command) && mainFolder(process.env.CLAUDE_PROJECT_DIR ?? cwd)
  for (const step of live ? steps(command, cwd) : []) {
    const no = refusal(step, live)
    if (!no || !same(mainFolder(step.dir), live) || (no.rule === 'build' && !(await appIsRunning()))) continue
    log({ did: 'refused', rule: no.rule })
    process.stderr.write(no.why)
    process.exitCode = 2 // Claude Code doesn't run the command, and shows Claude the reason
    return
  }
  const named = rulesFor(command, cwd)
  const told = named.length ? readLog().filter((l) => l.did === 'reminded' && l.session === session).map((l) => l.rule) : []
  const news = named.filter((name) => !told.includes(name))
  if (!news.length) return
  for (const rule of news) log({ did: 'reminded', rule, session })
  const additionalContext =
    `There are rules for the files in this command: ${news.map((name) => `.claude/rules/${name}`).join(', ')}. ` +
    "Read them before you change those files, unless they're in your context already."
  process.stdout.write(JSON.stringify({ hookSpecificOutput: { hookEventName: 'PreToolUse', additionalContext } }))
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) await main()
