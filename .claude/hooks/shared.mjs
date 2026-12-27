// What the hooks share: where things are, and a log of what the hooks did.
import { spawnSync } from 'node:child_process'
import { appendFileSync, readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'

export const git = (cwd, ...args) =>
  (spawnSync('git', args, { cwd, encoding: 'utf8', windowsHide: true }).stdout ?? '').trim()

const sharedGit = (cwd) => git(cwd, 'rev-parse', '--path-format=absolute', '--git-common-dir')

// The folder the app runs from. Its worktrees use its Python and website packages.
export const mainFolder = (cwd) => {
  const dir = sharedGit(cwd)
  return dir && dirname(dir)
}

// What Claude Code tells a hook, as JSON on standard input.
export const hookInput = () => JSON.parse(readFileSync(0, 'utf8') || '{}')

// One line for each thing a hook did. It's in the .git folder, so all worktrees share it and it's never committed.
// `node .claude/hooks/check.mjs --log` sums it up.
const logFile = () => join(sharedGit(process.env.CLAUDE_PROJECT_DIR ?? process.cwd()), 'claude-hooks.jsonl')

export function readLog() {
  try {
    return readFileSync(logFile(), 'utf8').trim().split('\n').map((line) => JSON.parse(line))
  } catch {
    return [] // nothing logged yet
  }
}

export const log = (entry) => appendFileSync(logFile(), JSON.stringify({ at: new Date().toISOString(), ...entry }) + '\n')
