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

const LEARNING_TOOLS = [
  'get_learning_profile',
  'list_mistakes',
  'read_mistake',
  'calculate_math',
  'ocr_attached_asset',
  'search_math_bank',
  'read_math_bank_question',
  'search_my_library',
  'read_reference_context',
] as const

test('新增九个学习工具都有独立的中文可读名称，未知工具仍回退为学习工具', () => {
  const messages = read('src/components/coach/CoachMessageList.vue')
  const labels = messages.slice(messages.indexOf('const TOOL_LABELS'), messages.indexOf('let copiedTimer'))
  const names = new Set<string>()

  for (const name of LEARNING_TOOLS) {
    const match = new RegExp(`${name}:\\s*'([^']+)'`).exec(labels)
    assert.ok(match, `${name} 需要配置可读名称`)
    const label = match[1]
    assert.ok(label.length > 0, `${name} 的名称不能为空`)
    assert.notEqual(label, '学习工具', `${name} 不能落回兜底名称`)
    assert.ok(!label.includes(name), `${name} 不向前端展示原始工具名`)
    names.add(label)
  }
  assert.equal(names.size, LEARNING_TOOLS.length, '九个学习工具的名称不能互相重复')
  assert.ok(messages.includes("TOOL_LABELS[event.name] ?? '学习工具'"), '未知工具保留统一兜底')
})

test('流式进度继续只渲染服务器下发的工具事件与摘要', () => {
  const messages = read('src/components/coach/CoachMessageList.vue')
  assert.ok(messages.includes('m.toolEvents?.length'), '仅在服务器返回工具事件时渲染记录')
  assert.ok(messages.includes('{{ event.description }}'), '展示服务器下发的工具说明')
  assert.ok(messages.includes('{{ event.summary }}'), '展示服务器下发的进度摘要')
  assert.ok(messages.includes('event.status === \'running\''), '运行中状态保留')
  assert.ok(!messages.includes('execute_tool'), '前端不得自行执行工具')
  assert.ok(!messages.includes('streamCoachChat'), '前端不得自行创建外部工具调用链')
})
