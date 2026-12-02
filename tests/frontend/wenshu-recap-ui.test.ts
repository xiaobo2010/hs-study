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

const source = fs.readFileSync(locate('src/views/chinese/WenshuRecap.vue'), 'utf8')
const composition = fs.readFileSync(locate('src/views/chinese/CompositionView.vue'), 'utf8')

test('复盘首页列出独立任务，进入某个 task 才显示该页操作', () => {
  assert.match(source, /data-testid="recap-task-home"/)
  assert.match(source, /v-for="item in RECAP_TASKS"/)
  assert.match(source, /:data-testid="`recap-task-\$\{item\.key\}`"/)
  for (const key of ['review', 'language', 'structure', 'materials', 'save']) {
    assert.ok(source.includes(`activeTaskKey === '${key}'`), `缺任务分支：${key}`)
  }
  assert.match(source, /recapTaskFromQuery\(route\.query\)/)
  assert.match(source, /recapTaskHref\(key, route\.query\)/)
  assert.match(source, /recapEntryHref\(route\.query\)/)
  assert.match(source, /openReviewForSource\(Boolean\(handoff\)\)/)
  assert.match(source, /recapTaskHref\('review', route\.query\)/)
  assert.match(source, /data-testid="recap-task-back"/)
  assert.match(composition, /recapTaskFromQuery\(route\.query\)/)
  assert.match(composition, /findRecapTask/)
})

test('任务切换保留原草稿、AI 请求、历史、重试与采纳链路', () => {
  assert.match(source, /:key="panelKey"/)
  assert.match(source, /sessionKey/)
  assert.match(source, /@retry="reload"/)
  assert.ok(source.includes('@click="askFramework"'))
  assert.match(source, /feedbackError/)
  assert.match(source, /@click="adopt"/)
  assert.match(source, /@click="undoAdopt"/)
  assert.match(source, /saveAiBack/)
  assert.match(source, /历史复盘在「AI 复盘」页的会话历史里/)
  assert.ok(!source.includes('@change="onTask"'), '任务切换不能重置复盘结果')
})

test('写作复盘输入和 AI 会话并排占据全屏工作区', () => {
  assert.match(source, /lg:h-\[calc\(100dvh-12rem\)\]/)
  assert.match(source, /lg:grid-cols-2/)
  assert.match(source, /aria-label="我的片段"/)
  assert.match(source, /aria-label="AI 复盘"/)
  assert.match(source, /<CoachPanel[\s\S]*?variant="embed"/)
})

test('复盘结果卡片统一双栏，规则引擎与句长判断入口已移除', () => {
  assert.match(source, /AI 语言诊断[\s\S]*?AI 修改稿[\s\S]*?AI 结构导图[\s\S]*?素材核对[\s\S]*?可摘金句/)
  assert.doesNotMatch(source, /规则引擎|句长分布|平均句长|机器整理稿|机械参考/)
  assert.match(source, /已作为 AI 上下文参考/)
  assert.match(source, /点按钮才保存，不自动入库/)
})
