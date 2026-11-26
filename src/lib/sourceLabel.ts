export interface SourceInfo {
  raw: string
  label: string
  detail: string
  href: string | null
  actionLabel: string | null
}

interface RouteSource {
  prefix: string
  label: string
  detail: string
  actionLabel: string
}

const ROUTE_SOURCES: RouteSource[] = [
  { prefix: '/chinese/composition/outline', label: '语文 · 大纲练习', detail: '保存在语文写作的「大纲练习」里，要调整结构去提纲步骤。', actionLabel: '打开大纲导图' },
  { prefix: '/chinese/composition/essay', label: '语文 · 作文批改', detail: '保存在语文写作的「作文批改」里，带着批注和评分参考。', actionLabel: '去作文批改' },
  { prefix: '/chinese/composition', label: '语文 · 作文工作台', detail: '保存在语文写作的「作文工作台」里。', actionLabel: '去作文工作台' },
  { prefix: '/chinese/materials/new', label: '语文 · 录入素材', detail: '保存在语文的「录入素材」页。', actionLabel: '去录入素材' },
  { prefix: '/chinese/materials', label: '语文 · 素材库', detail: '保存在语文的「素材库」里。', actionLabel: '去素材库' },
  { prefix: '/chinese/dictation/review', label: '语文 · 默写复盘', detail: '来自理解性默写的「本轮复盘」。', actionLabel: '去默写复盘' },
  { prefix: '/chinese/dictation/due', label: '语文 · 到期默写', detail: '来自理解性默写的「到期复习」。', actionLabel: '去到期默写' },
  { prefix: '/chinese/dictation', label: '语文 · 理解性默写', detail: '来自语文的「理解性默写」练习。', actionLabel: '去理解性默写' },
  { prefix: '/math/lab', label: '数学 · 数学探究', detail: '保存在「数学探究」里，可以回函数图像或计算器继续。', actionLabel: '去数学探究' },
  { prefix: '/math/diagnose', label: '数学 · 拍题诊断', detail: '来自「拍题诊断与讲解」。', actionLabel: '去拍题诊断' },
  { prefix: '/math/solve', label: '数学 · 手写解答', detail: '来自「手写解答评分」。', actionLabel: '去手写解答' },
  { prefix: '/math/daily', label: '数学 · 每日一题', detail: '来自「每日一题」。', actionLabel: '去每日一题' },
  { prefix: '/math/variant', label: '数学 · 变式训练', detail: '来自「变式训练」。', actionLabel: '去变式训练' },
  { prefix: '/math/mistakes', label: '数学 · 错题本', detail: '来自「错题本」的错题记录。', actionLabel: '去错题本' },
  { prefix: '/english/writing/continuation', label: '英语 · 读后续写', detail: '来自英语「读后续写」练习。', actionLabel: '去读后续写' },
  { prefix: '/english/writing/letter', label: '英语 · 应用文', detail: '来自英语「应用文」练习。', actionLabel: '去应用文' },
  { prefix: '/english/writing', label: '英语 · 写作训练', detail: '来自英语「写作训练」。', actionLabel: '去英语写作' },
  { prefix: '/english/words', label: '英语 · 背单词', detail: '来自「背单词」。', actionLabel: '去背单词' },
  { prefix: '/english/practice', label: '英语 · 出题训练', detail: '来自英语「出题训练」。', actionLabel: '去出题训练' },
  { prefix: '/coach', label: 'AI 学习教练', detail: '是和 AI 学习教练聊出来的示范稿。', actionLabel: '去 AI 教练' },
  { prefix: '/courseware', label: '课件库', detail: '来自「课件库」。', actionLabel: '去课件库' },
  { prefix: '/library/memories', label: '记忆图谱', detail: '来自「记忆图谱」。', actionLabel: '去记忆图谱' },
  { prefix: '/library', label: '个人空间', detail: '保存在「个人空间」。', actionLabel: '去个人空间' },
  { prefix: '/profile', label: '学习档案', detail: '来自「学习档案」。', actionLabel: '去学习档案' },
  { prefix: '/account', label: '账户与套餐', detail: '来自「账户与套餐」页。', actionLabel: '去账户页' },
  { prefix: '/today', label: '每日任务', detail: '来自「每日任务」。', actionLabel: '去每日任务' },
]

const W_VIEW_SOURCES: Record<string, RouteSource> = {
  home: { prefix: '', label: '语文 · 文枢首页', detail: '保存在文枢的首页速记里。', actionLabel: '去文枢首页' },
  essays: { prefix: '', label: '语文 · 作文库', detail: '保存在文枢的「作文库」里。', actionLabel: '去作文库' },
  passages: { prefix: '', label: '语文 · 语段赏析', detail: '保存在文枢的「语段赏析」里。', actionLabel: '去语段赏析' },
  cards: { prefix: '', label: '语文 · 素材卡书', detail: '保存在「素材卡书」里。', actionLabel: '去素材卡书' },
  questions: { prefix: '', label: '语文 · 真题练习', detail: '保存在「真题练习」里。', actionLabel: '去真题练习' },
  practice: { prefix: '', label: '语文 · 主题练习与提纲', detail: '保存在「主题练习」里，含分论点、整段和提纲步骤。', actionLabel: '去主题练习' },
  langup: { prefix: '', label: '语文 · 语言升格', detail: '保存在「语言升格」里。', actionLabel: '去语言升格' },
  rewrite: { prefix: '', label: '语文 · 片段修改', detail: '保存在「片段修改」里。', actionLabel: '去片段修改' },
  parse: { prefix: '', label: '语文 · 语段拆解', detail: '保存在「语段拆解」里。', actionLabel: '去语段拆解' },
  mine: { prefix: '', label: '语文 · 我的文枢', detail: '保存在「我的文枢」里。', actionLabel: '去我的文枢' },
}

const COACH_SUBJECT_SOURCES: Record<string, string> = {
  语文: 'chinese',
  数学: 'math',
  英语: 'english',
}

const SAFE_QUERY_KEYS = ['w', 'pass', 'essay', 'question']
const SAFE_ID = /^[A-Za-z0-9._-]{1,64}$/

export function passageJumpHref(passageId: string): string {
  return compositionHref({ w: 'passages', pass: passageId })
}

export function compositionHref(query: Record<string, string>): string {
  const search = new URLSearchParams()
  for (const key of SAFE_QUERY_KEYS) {
    const value = query[key]
    if (value !== undefined && SAFE_ID.test(value)) search.set(key, value)
  }
  const qs = search.toString()
  return qs === '' ? '/chinese/composition' : `/chinese/composition?${qs}`
}

function parseRoute(raw: string): { path: string; query: Record<string, string> } {
  const [pathPart = '', queryPart = ''] = raw.split('#')[0]!.split('?')
  const path = pathPart.replace(/\/+$/, '') || '/'
  const query: Record<string, string> = {}
  for (const [key, value] of new URLSearchParams(queryPart)) {
    if (SAFE_QUERY_KEYS.includes(key) && SAFE_ID.test(value)) query[key] = value
  }
  return { path, query }
}

function routeInfo(value: string): SourceInfo {
  const { path, query } = parseRoute(value)
  const match = ROUTE_SOURCES.filter((item) => path === item.prefix || path.startsWith(`${item.prefix}/`))
    .sort((a, b) => b.prefix.length - a.prefix.length)[0]
  const wView = path === '/chinese/composition' && query.w ? W_VIEW_SOURCES[query.w] : undefined
  if (path === '/chinese/composition') {
    const base = wView ?? match ?? ROUTE_SOURCES[2]!
    return { raw: value, label: base.label, detail: base.detail, href: compositionHref(query), actionLabel: base.actionLabel }
  }
  if (match !== undefined) {
    const search = new URLSearchParams()
    for (const key of SAFE_QUERY_KEYS) {
      const q = query[key]
      if (q !== undefined) search.set(key, q)
    }
    const qs = search.toString()
    return { raw: value, label: match.label, detail: match.detail, href: qs === '' ? path : `${path}?${qs}`, actionLabel: match.actionLabel }
  }
  return {
    raw: value,
    label: `站内页面 ${path}`,
    detail: '保存自站内一个学习页面；这类路径没法确认去处，就不给跳转按钮了。',
    href: null,
    actionLabel: null,
  }
}

export function describeSource(raw: string | null | undefined): SourceInfo {
  const value = (raw ?? '').trim()
  if (value === '') {
    return { raw: '', label: '没有记录出处', detail: '保存时没写来源，只留了正文。', href: null, actionLabel: null }
  }

  const colon = value.indexOf(':')
  const scheme = colon > 0 ? value.slice(0, colon) : ''
  const rest = colon > 0 ? value.slice(colon + 1) : ''
  const [rawId = '', fragment = ''] = rest.split('#')
  const id = rawId.trim()

  if (scheme === 'langup') {
    const step = fragment.trim()
    return {
      raw: value,
      label: step === '' ? '语文 · 语言升格' : `语文 · 语言升格 · 第 ${step} 组`,
      detail: '保存在「语言升格」里的升格稿或示范，回头能接着练。',
      href: compositionHref({ w: 'langup' }),
      actionLabel: '去语言升格',
    }
  }
  if (scheme === 'passages' || scheme === 'pass') {
    return {
      raw: value,
      label: '语段仿写 · 出处语段',
      detail: '这条仿写的出处语段记在来源里，去语段页能打开它对照。原文和仿写分开存，互不覆盖。',
      href: id === '' ? null : passageJumpHref(id),
      actionLabel: '去看出处语段',
    }
  }
  if (scheme === 'question') {
    return {
      raw: value,
      label: '语文 · 真题作答',
      detail: '照着一道真题写完后保存的作答。',
      href: id === '' ? compositionHref({ w: 'questions' }) : compositionHref({ w: 'questions', question: id }),
      actionLabel: '去看这道真题',
    }
  }
  if (scheme === 'practice') {
    return {
      raw: value,
      label: '语文 · 主题练习',
      detail: '在「主题练习」里围绕分论点写的整段练习。',
      href: id === '' ? compositionHref({ w: 'practice' }) : compositionHref({ w: 'practice', question: id }),
      actionLabel: '去主题练习',
    }
  }
  if (scheme === 'flow') {
    return {
      raw: value,
      label: id === 'custom' ? '语文 · 写作流程 · 自拟主题' : '语文 · 写作流程',
      detail: '在「写作流程」按提纲步骤写完整篇后归档的习作。',
      href: id === '' || id === 'custom' ? compositionHref({ w: 'practice' }) : compositionHref({ w: 'practice', question: id }),
      actionLabel: '去写作流程',
    }
  }

  if (COACH_SUBJECT_SOURCES[value] !== undefined) {
    return {
      raw: value,
      label: `AI 学习教练 · ${value}`,
      detail: '是和 AI 学习教练在这个学科场景聊出来的示范稿。',
      href: '/coach',
      actionLabel: '去 AI 教练',
    }
  }
  if (value === 'AI 学习教练') {
    return { raw: value, label: 'AI 学习教练', detail: '是和 AI 学习教练聊出来的示范稿。', href: '/coach', actionLabel: '去 AI 教练' }
  }
  if (value.startsWith('个人空间')) {
    return {
      raw: value,
      label: value,
      detail: '从个人空间的全屏编辑里存下来的 AI 示范。',
      href: '/library',
      actionLabel: '去个人空间',
    }
  }

  if (value.startsWith('/')) return routeInfo(value)

  return {
    raw: value,
    label: value,
    detail: '这是保存时手动填写的来源说明。',
    href: null,
    actionLabel: null,
  }
}
