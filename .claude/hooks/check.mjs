// Runs the checks that fit what changed, and says only what's wrong.
//
//   node .claude/hooks/check.mjs         ruff, mypy, the structure tests, the website's lint and types: a few seconds
//   node .claude/hooks/check.mjs --all   what CI runs, except Postgres, before a pull request: about 80 seconds
//   node .claude/hooks/check.mjs --log   what the hooks have done so far, to see whether they earn their place
//
// Claude Code runs it with --stop each time Claude is about to finish (settings.json, "Stop"). If a check fails, Claude
// gets the list and carries on. It hears about the same state once, so it can finish and say why it leaves something.
import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync, symlinkSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { pathToFileURL } from 'node:url'
import { git, hookInput, log, mainFolder, readLog } from './shared.mjs'

const PYTHON = /^backend\/.+\.py$|^backend\/(pyproject\.toml|constraints\.txt)$/
const WEBSITE = /^frontend\/(?!e2e\/).+\.(tsx?|mjs|json)$/
const CALLS = /^frontend\/src\/api\// // the structure tests compare these with what the server sends
const HARNESS = /^(CLAUDE\.md|\.claude\/(?!worktrees\/).+)$/

// Files changed since the branch left main, committed or not.
export function changedFiles(tree) {
  const since = git(tree, 'merge-base', 'HEAD', 'origin/main') || 'HEAD'
  const list = (...args) => git(tree, ...args).split('\n').filter(Boolean)
  return [...new Set([...list('diff', '--name-only', since), ...list('ls-files', '--others', '--exclude-standard')])]
    .filter((file) => [PYTHON, WEBSITE, HARNESS].some((kind) => kind.test(file)))
    .sort()
}

// The same as long as those files stay as they are, whether or not they get committed.
export function stateOf(tree, files) {
  const hash = createHash('sha1')
  for (const file of files) hash.update(file).update(existsSync(join(tree, file)) ? readFileSync(join(tree, file)) : 'deleted')
  return hash.digest('hex')
}

const WIN = process.platform === 'win32'
const EDGE = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'

// A worktree borrows the website's packages through a link. Removing the worktree removes only the link.
function websitePackages(tree, main) {
  const [here, there] = [tree, main].map((folder) => join(folder, 'frontend/node_modules'))
  const lock = (folder) => readFileSync(join(folder, 'frontend/package-lock.json'), 'utf8')
  if (!existsSync(here) && existsSync(there) && lock(tree) === lock(main)) symlinkSync(there, here, 'junction')
  return existsSync(here)
}

function tools(tree) {
  const main = mainFolder(tree)
  const venv = join(main, 'backend/.venv', WIN ? 'Scripts/python.exe' : 'bin/python')
  const python = existsSync(venv) ? venv : 'python'
  const backend = (name, args, env) => ({ name, cwd: join(tree, 'backend'), cmd: [python, '-m', ...args], env: { PYTHONIOENCODING: 'utf-8', ...env } })
  const website = (name, args) => ({
    name,
    cwd: join(tree, 'frontend'),
    cmd: [process.execPath, ...args],
    missing: !websitePackages(tree, main) && 'the website packages are missing or for another version: run `npm ci` in frontend',
  })
  return { python, backend, website }
}

const PYTEST = ['pytest', '-q', '--tb=short', '-p', 'no:warnings', '-p', 'no:cacheprovider']
const STRUCTURE = ['tests/test_layers.py', 'tests/test_one_row_per_source.py', 'tests/test_website_types.py']

// The quick checks. Types are checked without tsc's build cache, which a worktree would share with the live folder.
export function quickChecks(tree, files, all = false) {
  const { backend, website } = tools(tree)
  const changed = (kind) => all || files.some((file) => kind.test(file))
  return [
    ...(changed(PYTHON) ? [backend('ruff', ['ruff', 'check', '.', '--output-format', 'concise']), backend('mypy', ['mypy'])] : []),
    ...(changed(PYTHON) || changed(CALLS) ? [backend('structure tests', [...PYTEST, ...STRUCTURE])] : []),
    ...(changed(WEBSITE)
      ? [
          website('website lint', ['node_modules/oxlint/bin/oxlint']),
          website('website rules', ['scripts/check-rules.mjs']),
          website('website types', ['node_modules/typescript/bin/tsc', '-p', 'tsconfig.app.json', '--noEmit']),
        ]
      : []),
    ...(changed(HARNESS) ? [{ name: 'hooks and rules', cwd: tree, cmd: [process.execPath, '--test', '.claude/hooks/hooks.test.mjs'] }] : []),
  ]
}

export function run({ name, cwd, cmd, env, missing }) {
  if (missing) return { name, ok: false, ms: 0, says: `couldn't run: ${missing}` }
  const start = Date.now()
  return new Promise((done) => {
    let says = ''
    const child = spawn(cmd[0], cmd.slice(1), { cwd, env: { ...process.env, ...env }, windowsHide: true })
    for (const stream of [child.stdout, child.stderr]) stream.setEncoding('utf8').on('data', (text) => (says += text))
    child.on('error', (e) => done({ name, ok: false, ms: 0, says: `couldn't run: ${e.message}` }))
    child.on('close', (code) => done({ name, ok: code === 0, ms: Date.now() - start, says }))
  })
}

// What a failed check says, short enough to act on: the start and the end, without colours, dots and blank lines.
export function short(says, most = 40) {
  const lines = says
    .replace(/\x1b\[[0-9;]*m/g, '')
    .split(/\r?\n/)
    .filter((line) => line.trim() && !/^[.sFEx]+(\s+\[\s*\d+%\])?$/.test(line))
  if (lines.length <= most) return lines.join('\n')
  const half = most / 2
  return [...lines.slice(0, half), `... ${lines.length - most} more lines ...`, ...lines.slice(-half)].join('\n')
}

const listed = (failed) => failed.map((r) => `${r.name}\n${short(r.says).replace(/^/gm, '  ')}`).join('\n\n')
const note = (by, tree, state, results, start) =>
  log({ did: 'checked', by, tree, state, ms: Date.now() - start, failed: results.filter((r) => !r.ok).map((r) => r.name) })

// What to say when Claude wants to finish: to Claude what fails, or to Kush that all is well. A state is looked at once.
export async function beforeFinishing(cwd, checks = quickChecks) {
  const start = Date.now()
  const tree = git(cwd, 'rev-parse', '--show-toplevel')
  const files = tree ? changedFiles(tree) : []
  if (!files.length) return {}
  const state = stateOf(tree, files)
  if (readLog().some((l) => l.did === 'checked' && l.tree === tree && l.state === state)) return {}
  const results = await Promise.all(checks(tree, files).map(run))
  note('stop', tree, state, results, start)
  const failed = results.filter((r) => !r.ok)
  if (!failed.length) return { toKush: `Checked and passed: ${results.map((r) => r.name).join(', ')}.` }
  const toClaude =
    `What changed in ${tree} doesn't pass its checks yet. Fix the cause of each. If one can't be fixed now, or the change isn't ` +
    `yours, say so and finish: you won't be stopped again until the files change.\n\n${listed(failed)}`
  return { toClaude }
}

async function report(results, by, tree, start) {
  for (const r of results) console.log(`${r.ok ? 'ok    ' : 'FAILED'}  ${(r.ms / 1000).toFixed(1).padStart(5)} s  ${r.name}`)
  const failed = results.filter((r) => !r.ok)
  if (failed.length) console.log(`\n${listed(failed)}`)
  note(by, tree, stateOf(tree, changedFiles(tree)), results, start)
  process.exitCode = failed.length ? 1 : 0
}

// Test files in `count` groups of about the same size, to run side by side: each run has a database of its own.
export function groups(folder, count) {
  const files = readdirSync(folder).filter((f) => /^test_.*\.py$/.test(f)).map((f) => [f, statSync(join(folder, f)).size])
  const out = Array.from({ length: count }, () => ({ size: 0, files: [] }))
  for (const [file, size] of files.sort((a, b) => b[1] - a[1])) {
    const least = out.reduce((a, b) => (b.size < a.size ? b : a))
    least.files.push(`tests/${file}`)
    least.size += size
  }
  return out.map((group) => group.files)
}

const TIMED = 'motion.spec.ts' // it watches animations, and fails now and then on a busy computer, so it runs last and alone

// What CI runs: the checks and the tests on one side, the built website in a browser on the other.
async function everything(tree) {
  const { python, backend, website } = tools(tree)
  const temp = mkdtempSync(join(tmpdir(), 'jobtracker-check-')) // whatever the tests leave behind goes with it
  const own = { TEMP: temp, TMP: temp, TMPDIR: temp }
  const edge = existsSync(EDGE)
  const parts = groups(join(tree, 'backend/tests'), 5)
  const checks = [
    ...quickChecks(tree, [], true).filter((check) => check.name !== 'structure tests'), // they're in the parts below
    ...parts.map((files, i) =>
      backend(`tests, part ${i + 1} of ${parts.length}`, [...PYTEST, ...files], { ...own, ...(edge && { JT_TEST_BROWSER: EDGE }) }),
    ),
  ]

  const e2e = join(tree, 'frontend/e2e')
  const dist = join(temp, 'website')
  const specs = readdirSync(join(e2e, 'tests')).filter((name) => name.endsWith('.spec.ts'))
  const inBrowser = (spec) =>
    run({
      name: `browser tests, ${spec}`,
      cwd: e2e,
      cmd: [process.execPath, 'node_modules/@playwright/test/cli.js', 'test', spec, '--output', `test-results/${spec}`],
      env: { ...own, FRONTEND_DIST: dist, E2E_PYTHON: python, E2E_PORT: String(8771 + specs.indexOf(spec)), ...(edge && { PW_CHROME: EDGE }) },
    })
  let go = false // whether there's a website to test, and something to test it with
  const built = async () => {
    const ready = await Promise.all([
      run(website('website build', ['node_modules/vite/bin/vite.js', 'build', '--outDir', dist, '--emptyOutDir'])),
      ...(existsSync(join(e2e, 'node_modules')) ? [] : [run({ name: 'browser test packages', cwd: e2e, cmd: WIN ? ['cmd', '/c', 'npm ci'] : ['npm', 'ci'] })]),
    ])
    go = ready.every((r) => r.ok)
    return [...ready, ...(go ? await Promise.all(specs.filter((spec) => spec !== TIMED).map(inBrowser)) : [])]
  }

  try {
    const results = (await Promise.all([Promise.all(checks.map(run)), built()])).flat()
    return go ? [...results, await inBrowser(TIMED)] : results
  } finally {
    try {
      rmSync(temp, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 })
    } catch {
      console.log(`Something still uses ${temp}: delete it later.`) // the results matter more
    }
  }
}

function summary() {
  const lines = readLog()
  const count = (list) => Object.entries(Object.groupBy(list, (x) => x)).map(([name, all]) => `${name} ${all.length}`).join(', ')
  const stops = lines.filter((l) => l.did === 'checked' && l.by === 'stop')
  const back = stops.filter((l) => l.failed.length)
  const typical = stops.map((l) => l.ms).sort((a, b) => a - b)[Math.floor(stops.length / 2)] ?? 0
  console.log(`Since ${lines[0]?.at.slice(0, 10) ?? 'now'}:`)
  console.log(`  ${stops.length} times checked before Claude finished, typically in ${(typical / 1000).toFixed(1)} s`)
  console.log(`  ${back.length} times sent back to fix something: ${count(back.flatMap((l) => l.failed)) || '-'}`)
  for (const did of ['refused', 'reminded']) {
    const some = lines.filter((l) => l.did === did).map((l) => l.rule)
    console.log(`  ${some.length} ${did === 'refused' ? 'commands refused' : 'rules pointed out'}: ${count(some) || '-'}`)
  }
}

async function main(how) {
  if (how === '--log') return summary()
  if (how === '--stop') {
    const { toClaude, toKush } = await beforeFinishing(hookInput().cwd)
    if (toKush) process.stdout.write(JSON.stringify({ systemMessage: toKush }))
    if (toClaude) process.stderr.write(toClaude)
    process.exitCode = toClaude ? 2 : 0 // with 2, Claude Code hands Claude the text and lets it carry on
    return
  }
  const start = Date.now()
  const tree = git(process.cwd(), 'rev-parse', '--show-toplevel')
  if (how === '--all') {
    await report(await everything(tree), 'all', tree, start)
    return console.log("\nNot covered: the tests on Postgres, which only CI runs.")
  }
  const checks = quickChecks(tree, changedFiles(tree))
  if (!checks.length) return console.log('Nothing changed that these checks look at.')
  await report(await Promise.all(checks.map(run)), 'hand', tree, start)
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) await main(process.argv[2])
