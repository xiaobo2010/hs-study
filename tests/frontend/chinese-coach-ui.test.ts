import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
// 让单文件运行时的 TS 公共根目录落在仓库根，与完整测试套件产物路径一致。
import '../../src/views/chinese/recapDraft.js'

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

test('中文等待灶台：无必填 props，可见文案固定，带无障碍 live status 与减弱动效', () => {
  const src = read('src/views/chinese/ChineseOvenLoader.vue')
  assert.ok(src.includes('美味需要耐心等待'), '必须显示“美味需要耐心等待”')
  assert.ok(/compact\?: boolean/.test(src), 'compact 是可选 prop')
  assert.ok(src.includes('withDefaults'), '用默认值声明，避免必填 prop')
  assert.ok(src.includes('role="status"'), '等待状态可被读屏识别')
  assert.ok(src.includes('aria-live="polite"'), '异步等待用 polite 播报')
  assert.ok(src.includes('aria-atomic="true"'), '整块状态一次播报')
  assert.ok(src.includes('@media (prefers-reduced-motion: reduce)'), '尊重系统减弱动效')
  assert.ok(/animation:\s*none\s*!important/.test(src), '减弱动效时关闭蒸汽与炉火动画')
})

test('中文独立教练页：中文上下文、页面式面板和上下文感知链接', () => {
  const src = read('src/views/chinese/ChineseCoachView.vue')
  assert.ok(src.includes("import CoachPanel from '@/components/coach/CoachPanel.vue'"))
  assert.ok(src.includes('subject: \'chinese\''), '固定中文情境')
  assert.ok(src.includes('variant="page"'), '独立页使用 page 面板')
  assert.ok(src.includes('chinese'), '显式启用中文展示')
  assert.ok(src.includes('data-testid="chinese-coach"'))
  assert.ok(src.includes('ChineseOvenLoader'), '准备会话时用中文等待灶台而不是转圈')
  assert.ok(src.includes('useRoute'));
  assert.ok(src.includes('route.query.from'), '支持从来源页面带入链接')
  assert.ok(/to="\/chinese"/.test(src), '有返回中文工作台入口')
  assert.ok(src.includes('/chinese/composition?w=practice'), '有作文练习入口')
  assert.ok(src.includes('/chinese/composition?w=recap'), '有写作复盘入口')
})

test('中文面板 opt-in：默认不改变非中文外观，中文时用灶台替换思考/加载转圈', () => {
  const panel = read('src/components/coach/CoachPanel.vue')
  assert.ok(panel.includes('chinese?: boolean'), '面板提供 chinese 可选 prop')
  assert.ok(panel.includes('chinese: false'), '默认关闭，非中文界面保持原样')
  assert.ok(panel.includes("import ChineseOvenLoader from '@/views/chinese/ChineseOvenLoader.vue'"))
  assert.ok(panel.includes('v-if="statusPill && chinese"'), '中文状态用灶台')
  assert.ok(panel.includes('<CoachThinking v-else-if="statusPill"'), '非中文仍保留原思考条')
  assert.ok(panel.includes(':chinese="chinese"'), '把中文开关传给消息列表')
  assert.match(panel, /v-if="historyLoading && chinese"[^>]*>\s*<ChineseOvenLoader compact/, '加载会话时显示 compact 灶台')
  assert.ok(panel.includes('正在加载会话…'), '不隐藏真实加载反馈')

  const messages = read('src/components/coach/CoachMessageList.vue')
  assert.ok(messages.includes('chinese?: boolean'))
  assert.match(messages, /v-if="m.status === 'pending' && chinese"[^>]*>\s*<ChineseOvenLoader compact/, '中文 pending 用灶台')
  assert.ok(messages.includes('<TypingIndicator v-else-if="m.status === \'pending\'"'), '非中文 pending 保持原样')
  assert.ok(messages.includes('event.status === \'running\''), '工具调用等待也显示灶台')
  assert.ok(messages.includes('教练正在思考'), '不丢 pending 功能文案')
})

test('抽屉可从布局父级 opt-in 中文，不主动读取路由也不产生循环依赖', () => {
  const drawer = read('src/components/coach/CoachDrawer.vue')
  assert.ok(drawer.includes('chinese?: boolean'), '抽屉暴露 chinese 可选 prop')
  assert.ok(drawer.includes('chinese: false'), '默认不改变通用抽屉')
  assert.ok(drawer.includes(':chinese="chinese"'), '把中文开关传给面板')
  assert.ok(!drawer.includes("from '@/views/chinese/ChineseCoachView.vue'"), '抽屉不反向引用中文页面')
})

test('三个中文 AI 入口都显式启用中文展示，并保留原有发送/暂存/撤销逻辑', () => {
  const recap = read('src/views/chinese/WenshuRecap.vue')
  assert.ok(recap.includes('<CoachPanel'), '复盘仍用内嵌面板')
  assert.ok(recap.includes('chinese'), '复盘启用中文展示')
  assert.ok(recap.includes('beforeSend'), '保留显式发送守卫')
  assert.ok(recap.includes('undoAdopt'), '保留采纳撤销')
  assert.ok(recap.includes('takeHandoff'), '保留 handoff 带入')
  assert.ok(recap.includes('route.query.from'), '来源变化时跟随路由')
  assert.ok(recap.includes('草稿原样保留') || recap.includes('原草稿保留'), '带入/切换不丢当前草稿')
  assert.ok(recap.includes('ChineseOvenLoader'), '结构点评等待使用灶台')

  const review = read('src/views/chinese/WenshuAiReview.vue')
  assert.ok(review.includes('chinese'), 'AI 评审启用中文展示')
  assert.ok(review.includes(':before-send="beforeSend"'), '保留评审发送前预算检查')
  assert.ok(review.includes('clearStaged'), '保留暂存清理')
  assert.ok(review.includes('可重试'), '保留失败可重试反馈')

  const assist = read('src/views/chinese/FlowAiAssist.vue')
  assert.ok(assist.includes('chinese'), '流程助手启用中文展示')
  assert.ok(assist.includes('originMatchesNow'), '保留来源匹配，避免错贴')
  assert.ok(assist.includes('恢复采纳前'), '保留撤销采纳')
  assert.ok(assist.includes('不会自动发送'))
})
