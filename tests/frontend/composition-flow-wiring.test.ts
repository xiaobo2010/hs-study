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

function count(haystack: string, needle: string): number {
  return haystack.split(needle).length - 1
}

test('OcrInput 文案：删掉「可能消耗 AF」', () => {
  const src = read('src/components/OcrInput.vue')
  assert.ok(src.includes('识别时上传，按顺序追加。'))
  assert.ok(!src.includes('可能消耗 AF'))
})

test('写作页接线：导入面板、AI 助手、过渡模板', () => {
  const src = read('src/views/chinese/FlowWritePanel.vue')
  assert.ok(src.includes("import FlowImportPanel from './FlowImportPanel.vue'"))
  assert.ok(src.includes("import FlowAiAssist from './FlowAiAssist.vue'"))
  assert.ok(src.includes('<FlowImportPanel'))
  assert.ok(src.includes('<FlowAiAssist'))
  assert.ok(src.includes('applyFlowImport'))
  assert.ok(src.includes('applyFlowAdopt'))
  assert.ok(src.includes("'transition'"))
  assert.ok(src.includes('过渡句'))
  assert.ok(src.includes('必填'))
  assert.ok(count(src, 'TRANSITION_SLOTS') >= 1)
  assert.ok(src.includes('撤销'))
  assert.ok(src.includes('paraModeConversionIssue'))
  assert.ok(src.includes('v-if="importMounted"'))
  assert.ok(src.includes('v-show="importOpen"'))

  const importer = read('src/views/chinese/FlowImportPanel.vue')
  assert.ok(importer.includes('<OcrInput'))
  assert.ok(importer.includes('splitArticleParagraphs'))
  assert.ok(importer.includes('splitFlowImportItem'))
  assert.ok(importer.includes("emit('apply'"))
  assert.ok(importer.includes('取消本次导入'))
  assert.ok(importer.includes('导入到编辑区'))

  const assist = read('src/views/chinese/FlowAiAssist.vue')
  assert.ok(assist.includes('variant="embed"'))
  assert.ok(assist.includes('composeWriteAssistPrompt'))
  assert.ok(assist.includes('不会自动发送'))
  assert.ok(assist.includes('单段落'))
  assert.ok(assist.includes('多段落'))
  assert.ok(assist.includes('全文'))
  assert.ok(assist.includes('范文'))
  assert.ok(assist.includes('写作帮助'))
  assert.ok(assist.includes('恢复采纳前'))
  assert.ok(!assist.includes('stableReviewKey'))
  assert.ok(assist.includes('activeContextReady'))
  assert.ok(assist.includes('origin.mode'))
  assert.ok(assist.includes('multi:${'))
  assert.ok(assist.includes('originMatchesNow'))
  assert.ok(assist.includes('origins.clear()'))
  assert.ok(assist.includes('message.conversationId === conv.id'))
})

test('流程各阶段先展示题目，可折叠', () => {
  const src = read('src/views/chinese/WenshuPractice.vue')
  assert.ok(count(src, '<FlowTopicBanner') >= 3)
  const outlineAt = src.indexOf("v-show=\"step === 'outline'\"")
  const writeAt = src.indexOf("v-show=\"step === 'write'\"")
  const reviewAt = src.indexOf("v-show=\"step === 'review'\"")
  assert.ok(outlineAt >= 0 && writeAt > outlineAt && reviewAt > writeAt)
  for (const at of [outlineAt, writeAt, reviewAt]) {
    const banner = src.indexOf('<FlowTopicBanner', at)
    assert.ok(banner > at && banner - at < 1200, '题目卡要在每个阶段前部')
  }
  assert.ok(src.includes(':question-id="flowKey"'))
  assert.ok(src.includes('::${flowKey}::${resetEpoch}'))
  assert.ok(src.includes('resetEpoch.value += 1'))
  assert.ok(count(src, ':key="`${flowKey}-${step}`"') >= 3)

  const banner = read('src/views/chinese/FlowTopicBanner.vue')
  assert.ok(banner.includes('const open = ref(true)'))
  assert.ok(banner.includes('展开题目'))
})

test('AI 大纲风格有两句说明', () => {
  const src = read('src/views/chinese/OutlineWorkspace.vue')
  assert.ok(src.includes('引导式：给引导性提示与追问'))
  assert.ok(src.includes('参考式：给可直接参考的要点句'))
})

test('首页书库概览换成快捷入口', () => {
  const src = read('src/views/chinese/WenshuWorkbench.vue')
  assert.ok(!src.includes('书 库 概 览'))
  assert.ok(src.includes('快 捷 入 口'))
  for (const entry of ['范文库', '语段赏析', '素材库', '真题题库', '语言升格', '结构分析', '习作库']) {
    assert.ok(src.includes(entry), `缺快捷入口：${entry}`)
  }
  assert.ok(src.includes('每日一言'))
  assert.ok(src.includes('今日素材'))
})

test('范文库与语段赏析只按六大母题筛选', () => {
  for (const rel of ['src/views/chinese/WenshuEssayLibrary.vue', 'src/views/chinese/WenshuPassages.vue']) {
    const src = read(rel)
    assert.ok(src.includes("from './wenshuMothers'"), `${rel} 要用母题表`)
    assert.ok(src.includes('wenshuMothers'))
    assert.ok(src.includes('motherIdsOfThemes'))
    assert.ok(!src.includes('全部主题'))
    assert.ok(!src.includes('themeFilter'), `${rel} 细分类筛选应删掉`)
  }
})
