import assert from 'node:assert/strict'
import test from 'node:test'
import {
  addChild,
  buildMindmapSource,
  countNodes,
  createDoc,
  docFromLines,
  docFromPlainText,
  docToFrameworkInput,
  docToPlainText,
  extractThesis,
  feedbackFromApi,
  findNode,
  flattenForEdit,
  flattenText,
  isFeedbackState,
  isMindmapDoc,
  isSafeMindmapSource,
  makeBindings,
  matchFeedback,
  MINDMAP_MAX_NODES,
  moveNode,
  outlineToDoc,
  removeNode,
  sanitizeLabel,
  setText,
  snapshotOf,
  verdictTone,
  wrapLabel,
} from '../../src/views/chinese/outlineMindmap.js'
import type { MindmapDoc, MindNode } from '../../src/views/chinese/outlineMindmap.js'

const OUTLINE = {
  title: '《门内有定守，门外有天地》',
  sections: [
    { stage: '引论', content: '由现实情境切入，亮出中心论点：守界是安顿自我、走向丰盈的前提。' },
    { stage: '分论点一', content: '守时间之界。' },
    { stage: '结论', content: '回扣收束。' },
  ],
}

test('AI 结构化大纲在本地转成可编辑树：标题、中心、分支与子节点各就各位', () => {
  const doc = outlineToDoc(OUTLINE)
  assert.equal(doc.title, '《门内有定守，门外有天地》')
  assert.equal(doc.root.text, '守界是安顿自我、走向丰盈的前提。')
  assert.equal(doc.root.children.length, 3)
  assert.equal(doc.root.children[0].text, '引论')
  assert.equal(doc.root.children[0].children[0].text, '由现实情境切入，亮出中心论点：守界是安顿自我、走向丰盈的前提。')
  assert.equal(doc.root.children[1].children[0].text, '守时间之界。')
  assert.equal(doc.root.children[2].children.length, 1)
  assert.equal(countNodes(doc), 7)
  const ids: string[] = []
  const walk = (node: MindNode) => {
    ids.push(node.id)
    node.children.forEach(walk)
  }
  walk(doc.root)
  assert.equal(new Set(ids).size, ids.length)
  for (const id of ids) assert.match(id, /^n\d+$/)
})

test('中心论点从引论本地摘取，摘不到就退回整段，无引论就取第一段', () => {
  assert.equal(extractThesis(OUTLINE), '守界是安顿自我、走向丰盈的前提。')
  assert.equal(
    extractThesis({ title: 't', sections: [{ stage: '引论', content: '只有一句开场。' }] }),
    '只有一句开场。',
  )
  assert.equal(
    extractThesis({ title: 't', sections: [{ stage: '开头', content: '先谈现象：技术让边界消失。' }, { stage: '结论', content: '收。' }] }),
    '技术让边界消失。',
  )
})

test('自然语言草稿在本地整理成图：首行中心，其余成分支', () => {
  const doc = docFromLines('中心论点\n分论点一\n\n分论点二\n')
  assert.equal(doc.root.text, '中心论点')
  assert.deepEqual(doc.root.children.map((child) => child.text), ['分论点一', '分论点二'])
})

test('节点编辑是纯函数：改字不动编号，删节点连子删，中心删不掉', () => {
  let doc = docFromLines('中心\n甲\n乙')
  const branchId = doc.root.children[0].id
  const edited = setText(doc, branchId, '甲改')
  assert.ok(edited)
  assert.equal(edited.root.children[0].text, '甲改')
  assert.equal(edited.root.children[0].id, branchId)
  assert.equal(doc.root.children[0].text, '甲')

  const added = addChild(edited, branchId, '甲的子节点')
  assert.ok(added)
  assert.equal(added.node.id, `n${countNodes(doc)}`)
  assert.equal(countNodes(added.doc), 4)

  const dropped = removeNode(added.doc, branchId)
  assert.ok(dropped)
  assert.equal(countNodes(dropped), 2)
  assert.equal(dropped.root.children.length, 1)
  assert.equal(removeNode(dropped, dropped.root.id), null)
  assert.equal(setText(doc, 'n99', 'x'), null)
  assert.equal(addChild(doc, 'n99'), null)
})

test('节点可上下移动，越界或中心不动', () => {
  const doc = docFromLines('中心\n甲\n乙\n丙')
  const first = doc.root.children[0].id
  const second = doc.root.children[1].id
  assert.equal(moveNode(doc, first, -1), null)
  const moved = moveNode(doc, first, 1)
  assert.ok(moved)
  assert.deepEqual(moved.root.children.map((child) => child.text), ['乙', '甲', '丙'])
  assert.equal(moveNode(moved, moved.root.children[2].id, 1), null)
  assert.equal(moveNode(doc, doc.root.id, 1), null)
  assert.equal(moveNode(doc, 'n99', 1), null)
})

test('节点数量到上限后不再加，中心行的删除与位移都拒绝', () => {
  let doc = createDoc({ thesis: '中心' })
  for (let index = 1; index < MINDMAP_MAX_NODES; index += 1) {
    const added = addChild(doc, doc.root.id, `分支${index}`)
    assert.ok(added)
    doc = added.doc
  }
  assert.equal(countNodes(doc), MINDMAP_MAX_NODES)
  assert.equal(addChild(doc, doc.root.id), null)
  assert.equal(removeNode(doc, doc.root.id), null)
})

test('导图文本：压平、缩进往返、给点评的中心与分支', () => {
  let doc = docFromPlainText('中心\n  甲\n    甲子一\n    甲子二\n  乙')
  const branchTwo = doc.root.children[0].children[1].id
  const grandchild = addChild(doc, branchTwo, '甲孙')
  assert.ok(grandchild)
  doc = grandchild.doc
  assert.equal(flattenText(doc.root.children[0]), '甲：甲子一；甲子二：甲孙')
  const text = docToPlainText(doc)
  assert.equal(text, '中心\n  甲\n    甲子一\n    甲子二\n      甲孙\n  乙')
  assert.equal(docToPlainText(docFromPlainText(text, '标题')), text)
  assert.equal(docFromPlainText(text).title, '')
  const input = docToFrameworkInput(doc)
  assert.equal(input.thesis, '中心')
  assert.deepEqual(input.points, ['甲：甲子一；甲子二：甲孙', '乙'])
})

test('节点标签清洗危险符号，折行按宽度并封顶行数', () => {
  assert.equal(sanitizeLabel('a"b[c]<d>&e;f'), 'a”b【c】〈d〉＆e；f')
  assert.equal(sanitizeLabel('换\n行\t制表'), '换 行 制表')
  assert.equal(wrapLabel(''), '…')
  assert.equal(wrapLabel('一二三四五', 2), '一二<br/>三四<br/>五')
  const long = wrapLabel('字'.repeat(60), 14)
  assert.equal(long.split('<br/>').length, 4)
  assert.ok(long.endsWith('…'))
})

test('导图源码用安全编号节点渲染，点评高亮走 classDef，句子再恶也出不了行', () => {
  const doc = outlineToDoc(OUTLINE)
  const tones: Record<string, 'good' | 'ok' | 'warn' | 'bad'> = {
    [doc.root.id]: 'good',
    [doc.root.children[1].id]: 'warn',
  }
  const source = buildMindmapSource(doc, tones)
  const lines = source.split('\n')
  assert.equal(lines[0], 'flowchart LR')
  assert.ok(lines.includes(`${doc.root.id}["${wrapLabel(sanitizeLabel(doc.root.text))}"]`))
  assert.ok(lines.includes(`${doc.root.id} --> ${doc.root.children[0].id}`))
  assert.equal(lines.filter((line) => line.startsWith('classDef ')).length, 4)
  assert.ok(lines.includes(`class ${doc.root.id} a-good`))
  assert.ok(lines.includes(`class ${doc.root.children[1].id} a-warn`))
  assert.ok(isSafeMindmapSource(source))
})

test('恶意节点文本被压成安全标签，注入语句到不了源码行', () => {
  const doc = createDoc({ thesis: '中心' })
  const evil = '"] --> n9\nclick n0\nclassDef hack fill:red\n<script>alert(1)</script>'
  const added = addChild(doc, doc.root.id, evil)
  assert.ok(added)
  const source = buildMindmapSource(added.doc)
  for (const line of source.split('\n')) {
    assert.ok(!/^(?:click|style|classDef hack)\b/.test(line))
    assert.ok(!line.includes('<script'))
  }
  assert.ok(isSafeMindmapSource(source))
  const poisoned = createDoc()
  ;(poisoned.root as MindNode).id = 'n0; drop'
  assert.throws(() => buildMindmapSource(poisoned))
})

test('源码白名单：自家生成的放过，夹带 init/click/style/实体/反斜杠的拦下', () => {
  assert.ok(isSafeMindmapSource(buildMindmapSource(docFromLines('中心\n甲'))))
  for (const bad of [
    '',
    'graph TD\nn0["a"]',
    'flowchart LR\n%%{init: {"x"}}\nn0["a"]',
    'flowchart LR\nclick n0 href "javascript:alert(1)"',
    'flowchart LR\nn0["a"]\nstyle n0 fill:#f00',
    'flowchart LR\nn0["a"]\nclassDef evil fill:red',
    'flowchart LR\nn0["<script>x</script>"]',
    'flowchart LR\nn0["a#quot;b"]',
    'flowchart LR\nn0["a\\nb"]',
    '---\ntitle: x\n---\nflowchart LR\nn0["a"]',
    'flowchart LR\nn0["a"] --> n1["b"]\nn1["b"] --> n0["a"]',
  ]) {
    assert.equal(isSafeMindmapSource(bad), false, bad)
  }
})

test('点评结论映射到四档语气', () => {
  assert.equal(verdictTone('亮点'), 'good')
  assert.equal(verdictTone('贴合'), 'good')
  assert.equal(verdictTone('合格'), 'ok')
  assert.equal(verdictTone('待调整'), 'warn')
  assert.equal(verdictTone('需重写'), 'bad')
  assert.equal(verdictTone('偏题'), 'bad')
  assert.equal(verdictTone('随便说说'), 'ok')
})

test('点评按提交快照绑节点：原样匹配高亮，改过的只列不贴，绝不回写学生句子', () => {
  let doc = docFromLines('中心\n甲\n乙')
  const bindings = makeBindings(doc)
  assert.deepEqual(bindings.map((binding) => binding.scope), ['thesis', 'point', 'point'])
  assert.equal(bindings[1].anchor, '甲')
  const state = feedbackFromApi(
    {
      thesis: { verdict: '贴合', comment: '中心稳。' },
      points: [
        { verdict: '待调整', comment: '甲要改。' },
        { verdict: '亮点', comment: '乙好。' },
        { verdict: '合格', comment: '多出来的。' },
      ],
      overall: '框架成立。',
    },
    bindings,
  )
  assert.equal(state.entries.length, 4)
  assert.equal(state.entries[3].nodeId, '')

  const before = docToPlainText(doc)
  const matchedAll = matchFeedback(doc, state)
  assert.equal(docToPlainText(doc), before)
  assert.deepEqual(Object.keys(matchedAll.matched).sort(), [doc.root.children[0].id, doc.root.children[1].id, doc.root.id].sort())
  assert.equal(matchedAll.matched[doc.root.children[1].id].tone, 'good')
  assert.equal(matchedAll.unmatched.length, 1)

  const edited = setText(doc, doc.root.children[0].id, '甲被我改了')
  assert.ok(edited)
  doc = edited
  const matchedLater = matchFeedback(doc, state)
  assert.ok(!(doc.root.children[0].id in matchedLater.matched))
  assert.equal(matchedLater.unmatched.length, 2)
  assert.ok(matchedLater.unmatched.some((entry) => entry.anchor === '甲'))
  assert.equal(doc.root.children[0].text, '甲被我改了')

  const trimmed = removeNode(doc, doc.root.children[1].id)
  assert.ok(trimmed)
  assert.equal(Object.keys(matchFeedback(trimmed, state).matched).length, 1)
})

test('提交快照：导图、草稿、素材、题目任一变化即失效，素材顺序不算变化', () => {
  const doc = docFromLines('中心\n甲')
  const base = { doc, draft: '草稿', materialIds: [1, 2], topicText: '题目' }
  const snapshot = snapshotOf(base)
  assert.equal(snapshotOf({ ...base, materialIds: [2, 1] }), snapshot)
  const changed = setText(doc, doc.root.id, '中心改')
  assert.ok(changed)
  assert.notEqual(snapshotOf({ ...base, doc: changed }), snapshot)
  assert.notEqual(snapshotOf({ ...base, draft: '草稿2' }), snapshot)
  assert.notEqual(snapshotOf({ ...base, materialIds: [1, 3] }), snapshot)
  assert.notEqual(snapshotOf({ ...base, topicText: '题目2' }), snapshot)
})

test('恢复校验：合法导图与点评放行，编号不对、重复、超量的挡下', () => {
  const doc = docFromLines('中心\n甲')
  assert.ok(isMindmapDoc(JSON.parse(JSON.stringify(doc))))
  assert.equal(isMindmapDoc({ title: 'x', root: { id: 'root', text: '', children: [] } }), false)
  assert.equal(isMindmapDoc({ title: 'x', root: { id: 'n0', text: '', children: [{ id: 'n0', text: '', children: [] }] } }), false)
  assert.equal(isMindmapDoc({ title: 5, root: { id: 'n0', text: '', children: [] } }), false)
  const wide: MindmapDoc = createDoc()
  let grown: MindmapDoc = wide
  for (let index = 1; index < MINDMAP_MAX_NODES; index += 1) {
    const added = addChild(grown, grown.root.id)
    assert.ok(added)
    grown = added.doc
  }
  assert.equal(isMindmapDoc(grown), true)
  grown.root.children.push({ id: 'n9999', text: 'x', children: [] })
  assert.equal(isMindmapDoc(grown), false)

  const feedback = { overall: 'ok', entries: [{ nodeId: 'n0', anchor: '中心', scope: 'thesis', verdict: '合格', comment: 'c' }] }
  assert.ok(isFeedbackState(feedback))
  assert.equal(isFeedbackState({ overall: 'ok', entries: [{ nodeId: 1 }] }), false)
  assert.equal(isFeedbackState({ overall: 1, entries: [] }), false)
})

test('编辑行拍平：中心在首行，其余按层带父编号', () => {
  const doc = docFromPlainText('中心\n  甲\n    甲子\n  乙')
  const rows = flattenForEdit(doc)
  assert.equal(rows[0].id, doc.root.id)
  assert.equal(rows[0].depth, 0)
  assert.equal(rows[1].depth, 1)
  assert.equal(rows[1].parentId, doc.root.id)
  assert.equal(rows[2].depth, 2)
  assert.equal(rows[2].parentId, rows[1].id)
  assert.deepEqual(rows.map((row) => row.text), ['中心', '甲', '甲子', '乙'])
})

test('空导图也有可用的起点', () => {
  const doc = createDoc()
  assert.equal(countNodes(doc), 1)
  assert.equal(docToPlainText(doc), '')
  assert.deepEqual(docToFrameworkInput(doc), { thesis: '', points: [] })
  assert.ok(findNode(doc, 'n0'))
  assert.equal(findNode(doc, 'n5'), null)
})
