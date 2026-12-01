#!/usr/bin/env node
import { createHash } from 'node:crypto'
import { mkdirSync, rmSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { dirname, join, resolve } from 'node:path'
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const repoRoot = resolve(here, '../..')
const require = createRequire(import.meta.url)

function fail(message) {
  console.error(`[math-figures] ${message}`)
  process.exit(1)
}

function arg(name, fallback) {
  const index = process.argv.indexOf(`--${name}`)
  if (index >= 0 && process.argv[index + 1]) return process.argv[index + 1]
  return fallback
}

const specPath = resolve(arg('spec', join(repoRoot, 'data/seeds/math/gaokao/supplements/20261201/function_figures.json')))
const outPath = resolve(arg('rendered', join(dirname(specPath), 'rendered.json')))
const spec = JSON.parse(require('node:fs').readFileSync(specPath, 'utf8'))
const figures = Array.isArray(spec.figures) ? spec.figures : []
if (!figures.length) fail('spec.figures 为空')

const tmp = join('/tmp/opencode', `math-figures-${process.pid}`)
rmSync(tmp, { recursive: true, force: true })
mkdirSync(tmp, { recursive: true })
const entry = join(here, 'entry.ts')
const tsc = join(repoRoot, 'node_modules/.bin/tsc')
const compile = spawnSync(tsc, [
  '--target', 'ES2022',
  '--module', 'CommonJS',
  '--moduleResolution', 'node',
  '--lib', 'ES2022,DOM,DOM.Iterable',
  '--esModuleInterop',
  '--skipLibCheck',
  '--strict', 'false',
  '--outDir', tmp,
  entry,
], { cwd: repoRoot, encoding: 'utf8' })
if (compile.status !== 0) {
  console.error(compile.stdout)
  console.error(compile.stderr)
  fail(`tsc 退出码 ${compile.status}`)
}
const { render } = require(join(tmp, 'scripts/math_figures/entry.js'))

const rendered = []
for (const figure of figures) {
  if (typeof figure.path !== 'string' || !figure.path.startsWith('/math/figures/')) fail(`非法 path：${figure.path}`)
  if (!Array.isArray(figure.functions) || figure.functions.length === 0) fail(`${figure.path} 缺少 functions`)
  const state = {
    functions: figure.functions.map((item, index) => ({
      expression: item.expression,
      color: item.color ?? ['#876044', '#326d76', '#a44e63', '#5b6f3d'][index % 4],
      visible: item.visible !== false,
    })),
    xRange: figure.xRange,
    yRange: figure.yRange,
  }
  const result = render(state, {
    width: figure.width ?? 640,
    height: figure.height ?? 400,
    samples: figure.samples ?? 1600,
    background: '#faf8f2',
    padding: { left: 58, right: 24, top: 28, bottom: 52 },
  })
  if (result.errors?.length) fail(`${figure.path} 渲染报错：${result.errors.join('；')}`)
  const target = join(repoRoot, 'public', figure.path.slice(1))
  mkdirSync(dirname(target), { recursive: true })
  writeFileSync(target, result.svg, 'utf8')
  rendered.push({
    path: figure.path,
    bytes: Buffer.byteLength(result.svg),
    sha256: createHash('sha256').update(result.svg).digest('hex'),
    expressions: state.functions.map((item) => item.expression),
    xRange: state.xRange,
    yRange: state.yRange,
  })
  console.log(`[math-figures] ${figure.path} <- ${state.functions.map((item) => item.expression).join(' / ')}`)
}

rmSync(tmp, { recursive: true, force: true })
writeFileSync(outPath, `${JSON.stringify({ rendered }, null, 2)}\n`, 'utf8')
console.log(`[math-figures] 写出 ${rendered.length} 张 SVG，清单 ${outPath}`)
