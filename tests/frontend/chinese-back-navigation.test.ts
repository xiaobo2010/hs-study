import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'

function locate(rel: string): string {
  for (const start of [process.cwd(), __dirname]) {
    let dir = start
    for (let i = 0; i < 10; i++) {
      const candidate = path.join(dir, rel)
      if (fs.existsSync(candidate)) return candidate
      const parent = path.dirname(dir)
      if (parent === dir) break
      dir = parent
    }
  }
  throw new Error(`找不到源文件：${rel}`)
}

function read(rel: string): string {
  return fs.readFileSync(locate(rel), 'utf8')
}

test('作文内页返回不再落到旧「作文工作台」，统一回新的语文空间', () => {
  const header = read('src/views/chinese/CompositionExitHeader.vue')
  assert.match(header, /to: '\/chinese'/)
  assert.match(header, /aria-label="返回语文空间"/)
  assert.ok(!header.includes("to: '/chinese/composition'"))

  const outline = read('src/views/chinese/OutlineWorkspace.vue')
  assert.match(outline, /<CompositionExitHeader[^>]*to="\/chinese"/)

  const practice = read('src/views/chinese/WenshuPractice.vue')
  assert.ok(!practice.includes("goW(router, 'home')"))
  assert.match(practice, /void router\.push\('\/chinese'\)/)

  const state = read('src/views/chinese/WenshuState.vue')
  assert.ok(!state.includes("goW(router, 'home')"))
  assert.match(state, /router\.push\('\/chinese'\)/)
})

test('语文外壳返回：复盘任务回到任务首页，列表详情回到原列表并保留 query', () => {
  const shell = read('src/views/chinese/ChineseWorkspaceShell.vue')
  assert.match(shell, /from '\.\/recapTasks'/)
  assert.match(shell, /isRecapTaskQuery\(query\)/)
  assert.match(shell, /recapBackTarget\(query\)/)
  assert.match(shell, /RECAP_BACK_LABEL/)
  assert.match(shell, /query\.w === 'essays' && query\.essay/)
  assert.match(shell, /query\.w === 'passages' && query\.pass/)
  assert.match(shell, /query\.card/)
})

test('页面切换 key 区分复盘 task、练习详情与教练来源，返回时能正确滚动/过渡', () => {
  const src = read('src/layouts/pageTransition.ts')
  assert.match(src, /recapTaskFromQuery/)
  assert.match(src, /view === 'recap'/)
  assert.match(src, /view === 'passages'/)
  assert.match(src, /query\.edit/)
  assert.match(src, /query\.from/)
})
