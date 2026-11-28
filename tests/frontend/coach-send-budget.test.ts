import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import { RECAP_PROMPT_LIMIT } from '../../src/views/chinese/wenshuAi.js'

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

test('教练发送链单条预算与后端 4000 上限对齐，复盘 prompt 不会被历史拼接截断', () => {
  const store = read('src/stores/coach.ts')
  const match = /const MAX_API_CHARS = (\d+)/.exec(store)
  assert.ok(match, 'stores/coach.ts 要有 MAX_API_CHARS')
  const maxApiChars = Number(match[1])
  assert.equal(maxApiChars, 4000, 'MAX_API_CHARS 统一到教练接口单条 4000 上限')
  assert.ok(store.includes('content.slice(0, MAX_API_CHARS)'), '历史消息仍受单条上限保护')
  assert.ok(!store.includes('slice(0, 2000)'), '不应残留 2000 的静默截断')
  assert.ok(RECAP_PROMPT_LIMIT <= maxApiChars, '复盘 prompt 预算不得超过发送链上限')
  assert.equal(RECAP_PROMPT_LIMIT, 4000)
})

test('面板输入上限仍是 2000，扩的是发送预算不是输入框', () => {
  const panel = read('src/components/coach/CoachPanel.vue')
  assert.ok(panel.includes(':max-length="2000"'), 'CoachPanel 输入上限保持 2000')
  assert.ok(panel.includes('草稿超出上限，请缩短后发送'))
})

test('会话发送把 beforeSend 后的完整 prompt 原样传出，不再拼接前先裁', () => {
  const api = read('src/api/coach.ts')
  assert.ok(/body: JSON\.stringify\(\{\s*content,/.test(api), '会话 chat 请求体直接带 content')
  const chat = api.slice(api.indexOf('streamCoachSessionChat'))
  assert.ok(!chat.includes('slice(0'), '会话发送路径不得截断 content')
})
