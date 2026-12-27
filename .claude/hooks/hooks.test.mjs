// Tests of the hooks and of what Claude Code is told: node --test .claude/hooks/hooks.test.mjs
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { existsSync, mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, posix, resolve } from 'node:path'
import { after, test } from 'node:test'
import { fileURLToPath } from 'node:url'
import { beforeFinishing, changedFiles, groups, short } from './check.mjs'
import { patterns, refusal, steps } from './guard.mjs'
import { git } from './shared.mjs'

const hooks = dirname(fileURLToPath(import.meta.url))
const project = resolve(hooks, '../..')
const read = (...path) => readFileSync(join(project, ...path), 'utf8')

const folders = []
after(() => folders.forEach((folder) => rmSync(folder, { recursive: true, force: true })))

// A small repository with a rule, on a branch that left origin/main where it is now.
function repository() {
  const folder = mkdtempSync(join(tmpdir(), 'hooks-test-'))
  folders.push(folder)
  mkdirSync(join(folder, '.claude/rules'), { recursive: true })
  mkdirSync(join(folder, 'backend/app'), { recursive: true })
  writeFileSync(join(folder, '.claude/rules/ai.md'), '---\npaths:\n  - "backend/app/{llm,prompts}.py"\n---\nAsk through llm.ask.\n')
  writeFileSync(join(folder, 'backend/app/llm.py'), 'x = 1\n')
  writeFileSync(join(folder, 'README.md'), 'Hello\n')
  git(folder, 'init', '-q', '-b', 'main')
  commit(folder)
  git(folder, 'update-ref', 'refs/remotes/origin/main', 'HEAD')
  process.env.CLAUDE_PROJECT_DIR = folder // where the hooks keep their log
  return folder
}
const commit = (folder) => {
  git(folder, 'add', '-A')
  git(folder, '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q', '-m', 'x')
}
const guard = (cwd, command, session = 's1') =>
  spawnSync(process.execPath, [join(hooks, 'guard.mjs')], { input: JSON.stringify({ cwd, session_id: session, tool_input: { command } }), encoding: 'utf8' })

const live = resolve('/live')
const website = join(live, 'frontend')
const refused = (command, cwd) => steps(command, cwd).map((step) => refusal(step, live)?.rule).find(Boolean)

for (const [command, cwd] of [
  ['npm run build', website],
  ['timeout 300 npm run build', website],
  ['cd /live/frontend && npm run build 2>&1 | tail -3', live],
  ['F=/live/frontend; cd "$F"; npx vite build', live],
  ['cd /live/backend && pytest -q; cd ../frontend && npx tsc -b && npm run build', live],
  ['npm --prefix /live/frontend run build', live],
  ['npm run build -- --outDir dist', website],
  ["$F = '/live/frontend'; Set-Location $F; npm run build | Select-Object -Last 2", live],
])
  test(`refuses a build into the live folder: ${command}`, () => assert.equal(refused(command, cwd), 'build'))

for (const [command, cwd] of [
  ['npx vite build --outDir /somewhere/else --emptyOutDir', website],
  ['npm run build -- --outDir /somewhere/else', website],
  ['npm run build', join(live, '.claude/worktrees/a/frontend')],
  ['npm run lint', website],
  ['grep -rn "npm run build" README.md', website],
  ['git commit -m "Say why; npm run build is refused"', website],
  ["cat > notes.md <<'EOF'\nnpm run build\nEOF", website],
])
  test(`leaves alone: ${command.split('\n')[0]}`, () => assert.equal(refused(command, cwd), undefined))

test("refuses a branch's worktree outside .claude/worktrees", () => {
  assert.equal(refused('S=/tmp/x; git worktree add "$S/wt" -b feat/a origin/main', live), 'worktree')
  assert.equal(refused('git -C /live worktree add /tmp/wt feat/a', live), 'worktree')
  assert.equal(refused('git worktree add .claude/worktrees/a -b feat/a', live), undefined)
  assert.equal(refused('git worktree add --detach /tmp/old main', live), undefined)
  assert.equal(refused('git worktree remove --force /tmp/wt', live), undefined)
})

test('refuses a recursive grep that would read backend/.env, and no other', () => {
  for (const command of ['grep -rn KEY .', 'grep -rn KEY backend/', 'cd backend && grep -rniE "a|b" | head', 'grep -r -A 3 -e KEY /live', 'grep -rn KEY backend/*'])
    assert.equal(refused(command, live), 'search', command)
  for (const command of ['grep -rn KEY backend/app', 'grep -rn KEY backend/app backend/tests', 'grep -n KEY README.md', 'grep -rn --include=*.py KEY .', 'git grep -n KEY', 'grep -rn "backend/" frontend/src'])
    assert.equal(refused(command, live), undefined, command)
})

test('refuses git clean, however it is written', () => {
  for (const command of ['git clean -fdx', 'git -C . clean -fdx', 'cd backend && git -c x.y=z clean -n']) assert.equal(refused(command, live), 'clean', command)
  for (const command of ['git status', 'git commit -m "git clean"', 'npm run clean', 'git log --grep clean']) assert.equal(refused(command, live), undefined, command)
})

test('Claude Code gets the refusal and the reason', () => {
  const folder = repository()
  const no = guard(folder, 'git worktree add ../elsewhere -b feat/a')
  assert.equal(no.status, 2)
  assert.match(no.stderr, /EnterWorktree/)
  const yes = guard(folder, 'git status')
  assert.deepEqual([yes.status, yes.stdout, yes.stderr], [0, '', ''])
})

test('names the rules for the files in a command, once a session', () => {
  const folder = repository()
  const told = (command, session) => /ai\.md/.test(guard(folder, command, session).stdout)
  assert.equal(told('cat README.md'), false)
  assert.equal(told('cd backend && sed -n 1,3p app/llm.py | head -2'), true)
  assert.equal(told('cd backend && sed -n 1,3p app/llm.py'), false)
  assert.equal(told("python - <<'EOF'\nopen('backend/app/prompts.py')\nEOF", 's2'), true)
})

test('before finishing, Claude hears what fails, once for each state of the files', async () => {
  const folder = repository()
  const failing = () => [{ name: 'ruff', cwd: folder, cmd: [process.execPath, '-e', 'console.log("llm.py:1 unused"); process.exit(1)'] }]
  const passing = () => [{ name: 'ruff', cwd: folder, cmd: [process.execPath, '-e', ''] }]
  assert.deepEqual(await beforeFinishing(folder, failing), {}, 'nothing changed')

  writeFileSync(join(folder, 'backend/app/llm.py'), 'x = 2\n')
  assert.match((await beforeFinishing(join(folder, 'backend'), failing)).toClaude, /ruff\n {2}llm\.py:1 unused/)
  assert.deepEqual(await beforeFinishing(folder, failing), {}, 'the same state again')
  commit(folder)
  assert.deepEqual(await beforeFinishing(folder, failing), {}, 'committing changes nothing in the files')

  writeFileSync(join(folder, 'backend/app/llm.py'), 'x = 3\n')
  assert.match((await beforeFinishing(folder, failing)).toClaude, /unused/)
  writeFileSync(join(folder, 'backend/app/llm.py'), 'x = 4\n')
  assert.deepEqual(await beforeFinishing(folder, passing), { toKush: 'Checked and passed: ruff.' })
})

test('a check that cannot run counts as failed, not as passed', async () => {
  const folder = repository()
  writeFileSync(join(folder, 'backend/app/llm.py'), 'x = 2\n')
  const { toClaude } = await beforeFinishing(folder, () => [{ name: 'mypy', cwd: folder, cmd: ['no-such-program'] }])
  assert.match(toClaude, /couldn't run/)
})

test('looks at files that were changed, added, deleted or committed on the branch', () => {
  const folder = repository()
  writeFileSync(join(folder, 'backend/app/new.py'), '')
  commit(folder)
  writeFileSync(join(folder, 'backend/app/newer.py'), '')
  writeFileSync(join(folder, 'README.md'), 'Not something the checks read\n')
  rmSync(join(folder, 'backend/app/llm.py'))
  assert.deepEqual(changedFiles(folder), ['backend/app/llm.py', 'backend/app/new.py', 'backend/app/newer.py'])
})

test('every test file is in exactly one group', () => {
  const folder = join(project, 'backend/tests')
  const all = groups(folder, 4).flat().sort()
  assert.deepEqual(all, readdirSync(folder).filter((f) => /^test_.*\.py$/.test(f)).map((f) => `tests/${f}`).sort())
})

test('long output keeps its start and its end', () => {
  const says = ['....F... [ 50%]', '', ...Array.from({ length: 100 }, (_, i) => `line ${i}`)].join('\n')
  const kept = short(says, 10).split('\n')
  assert.deepEqual([kept.length, kept[0], kept.at(-1)], [11, 'line 0', 'line 99'])
})

// What Claude Code is told stays short and true.

test('CLAUDE.md is under 200 lines: it is read in full in every session', () => {
  assert.ok(read('CLAUDE.md').split('\n').length < 200, 'move what only some work needs to .claude/rules')
})

const rules = readdirSync(join(project, '.claude/rules'))
const files = git(project, 'ls-files', '--cached', '--others', '--exclude-standard').split('\n')

for (const rule of rules)
  test(`.claude/rules/${rule} is listed in CLAUDE.md, and every path in it exists`, () => {
    assert.ok(read('CLAUDE.md').includes(rule))
    const globs = patterns(join(project, '.claude/rules', rule))
    assert.ok(globs.length, 'a rule without paths loads in every session')
    for (const glob of globs)
      for (const one of alternatives(glob)) assert.ok(files.some((f) => posix.matchesGlob(f, one)), `nothing matches ${one}`)
  })

// "a/{b,c}.py" as "a/b.py" and "a/c.py", so that a renamed file is noticed.
function alternatives(glob) {
  const m = /^(.*)\{([^}]+)\}(.*)$/.exec(glob)
  return m ? m[2].split(',').map((one) => m[1] + one + m[3]) : [glob]
}

test('settings.json names hooks that exist', () => {
  const named = [...read('.claude/settings.json').matchAll(/\$\{CLAUDE_PROJECT_DIR\}\/([\w./-]+)/g)].map((m) => m[1])
  assert.deepEqual(named.filter((file) => !existsSync(join(project, file))), [])
  assert.equal(named.length, 2)
})

test('the next migration number is right', () => {
  const numbers = readdirSync(join(project, 'backend/app/migrations/versions')).map((f) => parseInt(f, 10)).filter(Boolean)
  const next = String(Math.max(...numbers) + 1).padStart(4, '0')
  assert.ok(read('.claude/rules/backend.md').includes(`(next: \`${next}\``), `the next one is ${next}`)
})
