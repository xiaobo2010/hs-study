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
