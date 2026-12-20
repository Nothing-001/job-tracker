// Part of `npm run lint`: every link to another site goes through ExternalLink, and every new tab through
// openExternal (util.ts), so only http(s) addresses ever become something you can click. Pages inside the app use
// react-router's <Link>, so a raw <a> or window.open anywhere else is a mistake.
import { readdirSync, readFileSync } from 'node:fs'
import { join, relative, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

const src = fileURLToPath(new URL('../src', import.meta.url))
const allowed = { '<a': 'components/ExternalLink.tsx', 'window.open(': 'util.ts' }
const rules = [
  [/<a[\s>]/g, '<a', 'use <ExternalLink href=...> (components/ExternalLink.tsx) instead of a raw <a>'],
  [/window\.open\(/g, 'window.open(', 'use openExternal(url) from util.ts instead of window.open'],
]

const files = (dir) =>
  readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? files(join(dir, e.name)) : /\.(tsx?|jsx?)$/.test(e.name) ? [join(dir, e.name)] : [],
  )

const problems = []
for (const file of files(src)) {
  const rel = relative(src, file).split(sep).join('/')
  const text = readFileSync(file, 'utf8')
  for (const [rx, key, fix] of rules) {
    if (rel === allowed[key]) continue
    for (const m of text.matchAll(rx)) {
      const line = text.slice(0, m.index).split('\n').length
      problems.push(`src/${rel}:${line}: ${fix}`)
    }
  }
}
if (problems.length) {
  console.error(problems.join('\n'))
  process.exit(1)
}
console.log('check-links: every external link goes through ExternalLink or openExternal')
