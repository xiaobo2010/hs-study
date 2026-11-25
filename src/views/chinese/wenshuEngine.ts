import type {
  WenshuComposeResult,
  WenshuDiagnoseResult,
  WenshuFormMetric,
  WenshuLiteResult,
  WenshuMaterial,
  WenshuMaterialHit,
  WenshuMother,
  WenshuParseResult,
  WenshuQuestion,
  WenshuSkeletonResult,
  WenshuThemeHit,
} from './wenshuTypes'

export const THEMES: { key: string; words: string[] }[] = [
  { key: '观察与猜想', words: ['观察', '猜想', '发现', '验证', '求证', '假设', '实验', '证据', '规律', '认知', '前理解', '迭代', '循证'] },
  { key: 'AI与人的价值', words: ['人工智能', 'AI', '算法', '机器', '智能', '替代', '一键生成', '共情', '技术', '硅基', '程序', '数据'] },
  { key: '苦难与创造', words: ['苦难', '逆境', '困境', '痛苦', '残缺', '病痛', '流亡', '挫折', '折磨', '伤痕', '深渊', '勋章', '承受'] },
  { key: '偏爱与选择', words: ['偏爱', '偏好', '偏心', '珍视', '无条件', '唯一', '选择', '意义', '宝贵', '珍惜'] },
  { key: '预期与情绪', words: ['预期', '期待', '情绪', '失望', '喜怒', '落差', '降低预期', '舒适', '焦虑', '内耗', '心态'] },
  { key: '旧经验与传统', words: ['旧经验', '经验', '传统', '古典', '遗产', '重释', '古今', '古人', '经典', '古籍', '承继'] },
  { key: '自由与束缚', words: ['自由', '束缚', '囚禁', '辽阔', '枷锁', '规训', '监狱', '牢笼', '挣脱', '自在'] },
  { key: '生死与有限', words: ['生死', '死亡', '消逝', '短暂', '有限', '宇宙', '不朽', '向死而生', '永恒', '生命', '一生'] },
  { key: '想象与科技', words: ['想象', '虚构', '祛魅', '神话', '科幻', '未来', '星辰', '仰望', '诗意', '洪流'] },
  { key: '技术与时间', words: ['时间', '效率', '节奏', '赶时间', '奴役', '掌控', '加速', '忙碌', '奔忙', '碎片'] },
  { key: '青年与时代', words: ['青年', '时代', '责任', '担当', '民族', '家国', '一代人', '使命', '浪潮', '吾辈'] },
  { key: '得与失', words: ['得与失', '成功', '失败', '结果', '过程', '功利', '得失', '权衡', '取舍'] },
  { key: '表达与发声', words: ['发声', '沉默', '表达', '喉咙', '讲述', '故事', '言说', '失语', '歌唱', '呐喊'] },
  { key: '成长与自我', words: ['成长', '自我', '认知', '变化', '理解', '身份', '镜中', '回望', '少年', '青春'] },
  { key: '美与审美', words: ['美', '审美', '诗意', '艺术', '画', '诗', '音乐', '凝视', '风雅'] },
]

export const SLOTS = ['观点句', '阐释句', '事例句', '分析句', '辩证句', '总结句']

export const SLOT_HINT: Record<string, string> = {
  '观点句': '一句话亮明这一段要证明什么，能被复述、不骑墙',
  '阐释句': '说明这个判断为什么成立（机制、条件、边界）',
  '事例句': '一个可核查的例子：时间、地点、人物、做了什么',
  '分析句': '把例子拉回论点：它究竟证明了哪一句',
  '辩证句': '承认反面：什么情况下这个判断会失效',
  '总结句': '短句收束，回扣观点，不重复原话',
}

export const TYPE_NAME: Record<string, string> = { person: '人物', theory: '理论', event: '现象', quote: '名言', poem: '诗歌' }

export function typeName(t: string): string {
  return TYPE_NAME[t] || t
}

const PATTERN_RE: Record<string, RegExp> = {
  f01: /不是[^。；]{2,30}(而是|是)/,
  f02: /与其[^。；]{2,30}不如/,
  f03: /若[^。；]{1,20}(便|就)[^。；]{1,20}/,
  f04: /是轻[，,][^。]{0,30}是重/,
  f05: /不仅[^。；]{2,40}(更是|而且是|也是)/,
  f06: /从[「“][^」”]{2,12}[」”]走向[「“]/,
  f07: /(即便|即使|或许|纵使)[^。]{6,40}(也不会|仍然|依旧)/,
  f08: /[^。]{4,30}(吗|呢)[？?]\s*(答案)?(是否定|显然|不)/,
  f09: /不等于[^。]{2,24}[，,][^。]{0,20}(更不能|也不|不能)/,
  f10: /(倘若|如果)只有[^。]{2,30}[；;，,][^。]{0,16}(倘若|如果)(仅)?有/,
  f11: /真正(值得)?(警惕|重要|可怕|可悲)的[，,]?(不是|是)/,
  f12: /真正的[^。，]{2,10}[，,](往往)?(始于|来自|起于)/,
  f13: /[^。，]{2,8}是一种[^。，]{2,12}[。，,]/,
  f14: /(不是|从不是)[^。]{2,14}(而是|是)[^。]{0,10}(起点|起跑线|开始)/,
  f15: /(如|似|像|仿佛)[^。]{2,14}[，,][^。]{4,30}/,
  f17: /我们[^，。]{2,10}[，,]\s*我们[^，。]{2,10}[，,]\s*我们/,
  f18: /或[^，。]{2,12}[、，,][^。]{0,8}或[^，。]{2,12}[、，,][^。]{0,8}或/,
  f19: /(说|言|云)[：:]?[「“][^」”]{4,40}[」”][，,][^。]{0,20}(前提|而非|却不是|其实)/,
  f20: /(那么)?现在[，,][^。]{0,12}(轮到|我)/,
  f21: /[「“][^」”]{2,8}[」”]是[^。]{2,20}[，,][「“][^」”]{2,8}[」”]是[^。]{2,20}[，,]/,
  f26: /何为[^？]{2,14}[？?][^。]{0,24}何为/,
  f22: /(若只|如果只|倘若只)[^。]{2,30}[；;，,][^。]{0,10}(他把|她便|他却|她就)/,
  f23: /(并非|不是)[^。]{2,20}(而是|就是)/,
}

export function matchPatternIds(text: string): string[] {
  const t = String(text || '')
  return Object.keys(PATTERN_RE).filter((id) => PATTERN_RE[id]!.test(t))
}

export function strip(s: string): string {
  return String(s || '').replace(/\s+/g, '')
}

export function count(s: string): number {
  return strip(s).length
}

function clamp(n: number, a: number, b: number): number {
  return Math.max(a, Math.min(b, n))
}

export function splitSent(t: string): string[] {
  const out: string[] = []
  let buf = ''
  for (let i = 0; i < t.length; i++) {
    const ch = t[i]!
    buf += ch
    if ('。！？；\n'.indexOf(ch) >= 0) {
      if (strip(buf).length > 1) out.push(buf.trim())
      buf = ''
    }
  }
  if (strip(buf).length > 1) out.push(buf.trim())
  return out
}

export function classifyTheme(text: string): WenshuThemeHit[] {
  const t = String(text || '')
  return THEMES.map((th) => {
    let n = 0
    th.words.forEach((w) => {
      let idx = 0
      let c = 0
      while ((idx = t.indexOf(w, idx)) >= 0) {
        c++
        idx += w.length
        if (c > 6) break
      }
      n += c * (w.length >= 3 ? 2 : 1)
    })
    return { key: th.key, score: n }
  }).filter((x) => x.score > 0).sort((a, b) => b.score - a.score).slice(0, 3)
}

function aliasesOf(m: WenshuMaterial): string[] {
  const out: string[] = []
  const push = (v?: string) => {
    const t = String(v || '').trim()
    if (t.length >= 2 && out.indexOf(t) < 0) out.push(t)
  }
  push(m.title)
  ;(m.tags || []).forEach(push)
  return out
}

export function findMaterials(text: string, cards: WenshuMaterial[]): WenshuMaterialHit[] {
  const t = String(text || '')
  const out: WenshuMaterialHit[] = []
  ;(cards || []).forEach((m) => {
    let hit: WenshuMaterialHit | null = null
    aliasesOf(m).forEach((name) => {
      if (t.indexOf(name) >= 0) {
        if (!hit) hit = { id: m.id, name: m.title, word: name, type: m.type, known: true, count: 0 }
        hit.count++
      }
    })
    if (hit) out.push(hit)
  })
  return out.sort((a, b) => b.count - a.count)
}

export function extractQuotes(text: string, limit?: number): string[] {
  const sents = splitSent(String(text || '').replace(/\n/g, ''))
  const scored = sents.map((s) => {
    const s2 = strip(s)
    const n = s2.length
    let sc = 0
    if (n < 12 || n > 62) return { s: s.trim(), sc: -1 }
    if (/[「“][^」”]{4,50}[」”]/.test(s)) sc += 14
    if (/(不是|并非)[^。]{2,24}(而是|是)/.test(s)) sc += 11
    if (/(与其|不如|唯有|方能|倘若|若|才|便)/.test(s)) sc += 5
    if (/(如|似|像|仿佛|是.{1,6}的.{1,4})/.test(s)) sc += 6
    if (/(轻|重|光|骨|花|河|舟|门|井|罐|鼎|烬|火|树|影|岸)/.test(s)) sc += 3
    if (/(价值|意义|尊严|自由|生命|时间|灵魂|处境|答案|起点|终点)/.test(s)) sc += 4
    if (/[，,].*[，,]/.test(s)) sc += 2
    return { s: s.trim(), sc }
  }).filter((x) => x.sc > 0).sort((a, b) => b.sc - a.sc)
  const seen: Record<string, number> = {}
  const out: string[] = []
  for (let i = 0; i < scored.length && out.length < (limit || 6); i++) {
    const k = strip(scored[i]!.s).slice(0, 12)
    if (seen[k]) continue
    seen[k] = 1
    out.push(scored[i]!.s)
  }
  return out
}

export function roleOf(para: string, idx: number, total: number): string {
  const t = String(para || '')
  if (idx === 0) {
    if (/[？?]/.test(t.slice(0, 40))) return '开头（设问引入）'
    if (/[「“][^」”]{4,}[」”]/.test(t.slice(0, 60))) return '开头（引用引入）'
    return '开头'
  }
  if (idx === total - 1) return '结尾'
  const head = t.slice(0, 30)
  if (/^(由此观之|统而观之|总而言之|综上|可见|足见|所以|因此)/.test(head)) return '收束'
  if (/^(更进一步|更重要的是|更深层|进一步|从本质|从这个意义|换言之|值得关注|退一步|究其|不妨)/.test(head)) return '递进（深化）'
  if (/^(首先|其次|再次|再者|其一|其二|第一|第二|第三|另一方面|就.{1,8}而言|对.{1,6}来说)/.test(head)) return '分论点'
  if (/^(然而|但是|但|可是|不过|诚然|固然|并非|当然|坦白说)/.test(head)) return '辩证（划边界）'
  if (/^(揆诸当下|反观当下|在.{0,10}(时代|当下)|这个时代|如今|今天|当代|置身)/.test(head)) return '时代锚点'
  if (/^[^。]{4,26}[？?]/.test(head)) return '设问转段'
  if (/^(因为|由于|正因|正是)/.test(head)) return '因果分论点'
  if (/^(倘若|如果|假如|若|假使)/.test(head)) return '假设追问'
  if (/^(或许|即便|即使|纵使|就算)/.test(head)) return '让步推进'
  if (/^(自|从|在|当)/.test(head)) return '背景（现象切入）'
  if (count(t) < 40) return '过渡（短段）'
  if (count(t) < 110) return '阐释段'
  return '论证段'
}

const STRUCT_ROLES = ['分论点', '辩证（划边界）', '递进（深化）', '时代锚点', '设问转段', '收束']

const DOMAIN: Record<string, RegExp> = {
  '科学': /(科学|实验|研究|基因|物理|化学|天文|生物)/,
  '文学': /(诗|小说|散文|作家|文集|手稿|画传)/,
  '哲学': /(哲学|存在|本体|认识论|伦理|思辨)/,
  '历史': /(史记|汉代|唐代|宋代|王朝|古代|历史|世纪|年)/,
  '艺术': /(画|音乐|书法|雕塑|美术馆|交响曲)/,
}

export function formProfile(essay: { words: number; dims: Record<string, number> }): WenshuFormMetric[] {
  const d = essay.dims
  const w = essay.words
  const wordScore = w >= 900 ? 10 : w >= 800 ? 9 : w >= 700 ? 7.5 : w >= 600 ? 6 : w >= 500 ? 4 : 2
  const structure = d.paras! >= 5 && d.paras! <= 9 ? 10 : d.paras! >= 4 ? 8 : d.paras! >= 3 ? 6 : 4
  const arg = clamp(3 + Math.min(d.marked! * 1.1, 7), 0, 10)
  const lang = clamp(2 + Math.min(d.rhetoric! * 0.55, 4) + Math.min(d.quotes! * 0.8, 4), 0, 10)
  const think = clamp(2 + Math.min(d.dialectic! * 0.9, 4) + Math.min(d.upgrade! * 1.2, 4), 0, 10)
  const mat = clamp(2 + Math.min(d.matKinds! * 1.3, 4) + Math.min(d.matCount! * 0.45, 4), 0, 10)
  return [
    { k: '篇幅', v: wordScore * 10, w: wordScore },
    { k: '结构', v: structure * 10, w: structure },
    { k: '论证', v: arg * 10, w: arg },
    { k: '语言', v: lang * 10, w: lang },
    { k: '思辨', v: think * 10, w: think },
    { k: '素材', v: mat * 10, w: mat },
  ]
}

export function parseEssay(raw: string, cards: WenshuMaterial[]): WenshuParseResult | null {
  const text = String(raw || '').replace(/\r/g, '').replace(/[ \t]+/g, '').trim()
  if (!text) return null

  let paras = text.split(/\n+/).map((s) => s.trim()).filter((s) => count(s) > 1)
  let title = ''
  if (paras.length > 1 && count(paras[0]!) <= 24 && !/[。！？]/.test(paras[0]!)) {
    title = paras[0]!
    paras = paras.slice(1)
  } else {
    const m = (paras[0] || '').match(/^(?:题目|标题)[：:]\s*(.{2,30})/)
    if (m) {
      title = m[1]!
      paras = paras.slice(1)
    }
  }
  if (!paras.length) return null

  const words = count(paras.join(''))
  const marks: string[] = []
  paras.forEach((p, i) => { marks.push(roleOf(p, i, paras.length)) })

  const bodyMarks = marks.slice(1, -1)
  const named = bodyMarks.filter((r) => STRUCT_ROLES.indexOf(r) >= 0).length
  const argued = paras.slice(1, -1).filter((p) => count(p) > 120 && /(年|「|“|说|认为|指出|写下|提出)/.test(p)).length
  const marked = named + Math.min(argued, 2)
  const dialectic = (text.match(/(然而|但是|并非|不等于|局限|警惕|诚然|固然|悖论|矛盾|两难)/g) || []).length
  const upgrade = (text.match(/(循环|迭代|起点|重释|螺旋|前理解|反过来|再出发|无终点)/g) || []).length
  const quotes = (text.match(/[「“][^」”]{6,60}[」”]/g) || []).length
  const sents = splitSent(text)
  const patterns = matchPatternIds(text)

  const mats = findMaterials(text, cards)
  const kinds: Record<string, number> = {}
  mats.forEach((m) => {
    Object.keys(DOMAIN).forEach((k) => {
      if (DOMAIN[k]!.test(text) && DOMAIN[k]!.test(m.name)) kinds[k] = 1
    })
  })
  const matKinds = Object.keys(kinds).length

  const dims = {
    paras: paras.length,
    marked,
    dialectic,
    upgrade,
    quotes,
    rhetoric: patterns.length,
    matCount: mats.length,
    matKinds,
    sents: sents.length,
  }

  return {
    title: title || '（未识别标题）',
    words,
    paras,
    marks,
    themes: classifyTheme(text),
    materials: mats,
    quotes: extractQuotes(text, 6),
    patterns,
    stats: dims,
    parts: formProfile({ words, dims }),
    longest: sents.map((s) => count(s)).reduce((a, b) => Math.max(a, b), 0),
  }
}

const ORAL = ['我觉得', '我认为', '说实话', '其实吧', '非常', '特别', '特别地', '很多', '好多', '东西', '然后', '就是', '反正', '挺', '蛮', '一下', '之类', '什么的', '各种各样']
const CLICHE = ['随着社会的发展', '随着时代的发展', '众所周知', '综上所述', '不言而喻', '毋庸置疑', '在这个', '高速发展的今天', '古往今来', '自古以来']

export function diagnose(raw: string): WenshuDiagnoseResult | null {
  const text = String(raw || '')
  const t = text.replace(/\s/g, '')
  if (!t) return null
  const sents = splitSent(text)
  const words = count(text)
  const issues: WenshuDiagnoseResult['issues'] = []
  const hits = { long: [] as string[], oral: [] as string[], cliche: [] as string[] }

  sents.forEach((s) => {
    if (count(s) > 55) hits.long.push(s)
  })
  if (hits.long.length) {
    issues.push({
      lv: 'h',
      title: '长句失控 · ' + hits.long.length + ' 处',
      detail: '最长一句 ' + Math.max(...hits.long.map(count)) + ' 字，中间没有标点。阅卷是「扫读」，一口气读不完的句子等于没写。',
      advice: '在转折词或第二个「的」之前断句：前句给现象，后句给判断。',
    })
  }

  const oralHit: string[] = []
  ORAL.forEach((w) => {
    const m = t.match(new RegExp(w, 'g'))
    if (m) {
      oralHit.push(w + '×' + m.length)
      hits.oral.push(w)
    }
  })
  if (oralHit.length) {
    issues.push({
      lv: oralHit.length > 3 ? 'h' : 'm',
      title: '口语与弱词 · ' + oralHit.length + ' 类',
      detail: '命中：' + oralHit.slice(0, 8).join('、') + '。这类词在议论文里会泄气，把判断降级成闲聊。',
      advice: '「我觉得」直接删掉，观点自会站稳；「非常／特别」换成一个具体量级或细节；「很多东西」换成确指。',
    })
  }

  const clHit: string[] = []
  CLICHE.forEach((w) => {
    if (t.indexOf(w) >= 0) {
      clHit.push(w)
      hits.cliche.push(w)
    }
  })
  if (clHit.length) {
    issues.push({
      lv: 'm',
      title: '套话起手 · ' + clHit.length + ' 处',
      detail: '命中：' + clHit.join('、') + '。这类开头阅卷老师一天要看几百遍。',
      advice: '从材料中的具体矛盾提出一个可讨论的问题，再明确中心判断，说明判断成立的理由与条件。',
    })
  }

  const conn = (t.match(/(因为|所以|因此|然而|但是|不仅|而是|尽管|虽然|倘若|如果|由于|正因|可见|由此|换言之|进而)/g) || []).length
  if (words > 120 && conn < Math.max(2, Math.floor(words / 120))) {
    issues.push({
      lv: 'm',
      title: '逻辑连接偏少',
      detail: '约 ' + words + ' 字里只有 ' + conn + ' 处关联词，句与句之间靠「。」硬接，读起来像罗列。',
      advice: '至少补三处：一处因果（因为/正因）、一处转折（然而/但）、一处递进（更进一步/不仅）。',
    })
  }

  const hasCase = /(年|世纪|[（(]\d{4}|孔子|庄子|苏轼|鲁迅|曹雪芹|史铁生|达尔文|孟德尔|康德|尼采|海德格尔|王|李|张|司马)/.test(t)
  const hasAnalysis = /(这说明|可见|所谓|意味着|正是|恰恰|换言之|本质|说明|昭示|折射|印证)/.test(t)
  if (hasCase && !hasAnalysis) {
    issues.push({
      lv: 'h',
      title: '叙而不议',
      detail: '出现人物或事件，但没有一句「这说明什么」。例子只是材料，分析才是论证。',
      advice: '在例子后面加一句「这个例子之所以能证明 X，是因为……」，把故事拧回论点。',
    })
  }

  if (!/(不是|并非)[^。]{2,24}(而是|是)|与其|不如|唯有|方能/.test(t)) {
    issues.push({
      lv: 'l',
      title: '缺少对举句式',
      detail: '全段没有「不是……而是……」类对举。对举是议论文最省力的力量来源。',
      advice: '把一处平铺的判断改成对举：「X 很重要」→「X 不是【表层】，而是【深层】」。',
    })
  }

  const freq: Record<string, number> = {}
  const repeat: string[] = []
  const cjk = t.replace(/[^\u4e00-\u9fff]/g, '')
  for (let i = 0; i < cjk.length - 1; i++) {
    const bg = cjk.substr(i, 2)
    if (/^(我们|他们|一个|这个|可以|没有|什么|自己|时候|已经|因为|所以|但是|如果|不是|就是)$/.test(bg)) continue
    freq[bg] = (freq[bg] || 0) + 1
  }
  Object.keys(freq).forEach((k) => {
    if (freq[k]! >= 5) repeat.push(k + '×' + freq[k])
  })
  if (repeat.length > 2) {
    issues.push({
      lv: 'l',
      title: '词汇复现偏高',
      detail: '重复较多的词：' + repeat.slice(0, 5).join('、') + '。',
      advice: '换同义表达，或把重复的那个词换成具体所指。真正的用词功夫在动词，不在形容词。',
    })
  }

  if (!/[「“][^」”]{4,60}[」”]/.test(t)) {
    issues.push({
      lv: 'l',
      title: '无引证',
      detail: '没有引用任何他人语句。引证不只是加分，它让判断有「他人背书」。',
      advice: '加一句短引即可，但必须核对作者与出处——引证张冠李戴是硬伤，比不引更糟。',
    })
  }

  const lenDist = sents.map(count)
  const avg = lenDist.length ? Math.round(lenDist.reduce((a, b) => a + b, 0) / lenDist.length) : 0
  const variance = lenDist.length > 1
    ? Math.round(Math.sqrt(lenDist.reduce((a, b) => a + Math.pow(b - avg, 2), 0) / lenDist.length))
    : 0
  const rhythm = variance < 9 ? '句长过于均匀，读起来平' : variance > 26 ? '句长起伏很大，注意短句不要太多' : '长短句交错，节奏合适'

  return {
    words,
    sents: sents.length,
    avgLen: avg,
    sd: variance,
    rhythm,
    issues,
    hits,
    quotes: (text.match(/[「“][^」”]{4,60}[」”]/g) || []).length,
    patterns: matchPatternIds(text),
    lenDist,
    theme: classifyTheme(text),
  }
}

export function highlight(text: string, hits: { long?: string[]; cliche?: string[]; oral?: string[] }): string {
  const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  let out = esc(text)
  ;(hits.long || []).forEach((s) => {
    const e = esc(s)
    if (e.length > 200) return
    out = out.split(e).join('<span class="m-long">' + e + '</span>')
  })
  ;(hits.cliche || []).forEach((w) => {
    out = out.split(esc(w)).join('<span class="m-cliche">' + esc(w) + '</span>')
  })
  ;(hits.oral || []).slice(0, 6).forEach((w) => {
    out = out.split(esc(w)).join('<span class="m-oral">' + esc(w) + '</span>')
  })
  return out
}

const ORAL_MAP: [RegExp, string][] = [
  [/^然后我们可以?看到[，,]?/, ''],
  [/^然后[，,]?/, ''],
  [/^继而[，,]?/, ''],
  [/然后我们可以?看到/g, '继而'],
  [/然后/g, '继而'],
  [/我觉得|我认为|我感觉/g, ''],
  [/说实话/g, ''],
  [/大家都知道|我们知道/g, ''],
  [/其实吧/g, ''],
  [/非常的?/g, '极'],
  [/非常/g, '极'],
  [/特别的?/g, '尤'],
  [/很多/g, '许多'],
  [/好多/g, '许多'],
  [/各种各样/g, '种种'],
  [/之类|什么的/g, '等'],
  [/东西/g, '事物'],
  [/反正/g, ''],
]

const CLICHE_HEAD = /^(随着社会的发展|随着时代的发展|随着科技的发展|众所周知|古往今来|自古以来|不言而喻|毋庸置疑|在这个高速发展的(时代|今天)|在当今社会)[，,、]?\s*/

export function normSent(s: string): string {
  let t = String(s || '').trim()
  if (!t) return ''
  t = t.replace(CLICHE_HEAD, '')
  ORAL_MAP.forEach((p) => { t = t.replace(p[0], p[1]) })
  t = t.replace(/^[，,、]\s*/, '').replace(/^[，,。；、]+/, '')
  return t
}

export function endPunct(s: string): string {
  const t = String(s || '').replace(/\s+$/, '')
  if (!t) return ''
  if (/[。！？…”]$/.test(t)) return t
  if (/[，,、；；]$/.test(t)) return t.replace(/[，,、；；]+$/, '') + '。'
  return t + '。'
}

export function splitLong(s: string): string[] {
  const out: string[] = []
  let cur = String(s || '')
  let guard = 0
  while (count(cur) > 46 && guard++ < 6) {
    let cands: number[] = []
    const re = /，(?=(然而|但是|但|可是|不过|因为|由于|所以|因此|而且|并且|同时|而|却|使得|从而|于是|进而|不仅|反倒|反而))/g
    let m: RegExpExecArray | null
    while ((m = re.exec(cur))) cands.push(m.index)
    if (!cands.length) {
      const idxs: number[] = []
      let p = -1
      while ((p = cur.indexOf('，', p + 1)) >= 0) idxs.push(p)
      cands = idxs
    }
    if (!cands.length) break
    const mid = cur.length / 2
    let best = cands[0]!
    cands.forEach((i) => {
      if (Math.abs(i - mid) < Math.abs(best - mid)) best = i
    })
    if (best < 8 || cur.length - best < 10) break
    out.push(cur.slice(0, best))
    cur = cur.slice(best + 1).replace(/^(因为|由于)/, '正因').replace(/^(所以|因此)/, '故')
  }
  out.push(cur)
  return out
}

const CASE_RE = /(年|世纪|\d{4}|孔子|庄子|苏轼|鲁迅|曹雪芹|史铁生|伦勃朗|司马迁|张二棍|薇依|里尔克|顾炎武|李贽|海德格尔|钱谦益|袁枚|方孝孺|柯希莫|贝多芬|弗兰克尔|文天祥|欧阳修|卢梭|韩非|修昔底德|潘岳|曹丕|苏武|玄奘|王羲之|张衡|孟德尔)/
const ANA_RE = /(说明|意味着|因为|正是|本质|恰恰|所谓|换言之|折射|印证|昭示|可见|由此)/

export function sentRole(s: string): string {
  if (/^(然而|但是|但|可是|不过|诚然|固然)/.test(s)) return '辩证'
  if (/^(由此|可见|所以|因此|总之|综上|这说明|这就说明)/.test(s)) return '总结'
  if (CASE_RE.test(s)) return '事例'
  if (ANA_RE.test(s) && count(s) > 16) return '分析'
  if (/(应当|需要|必须|唯有|不能|不该|不是|并非)/.test(s)) return '观点'
  return '阐释'
}

const ROLE_TO_SLOT: Record<string, string> = {
  '观点': '观点句',
  '阐释': '阐释句',
  '事例': '事例句',
  '分析': '分析句',
  '辩证': '辩证句',
  '总结': '总结句',
}

export function rewriteLite(raw: string): WenshuLiteResult | null {
  const text = String(raw || '').replace(/\r/g, '')
  if (!text.trim()) return null
  const sents = splitSent(text)
  const flat: string[] = []
  sents.forEach((s) => { splitLong(s).forEach((x) => { if (count(x) > 1) flat.push(x) }) })

  const rows: WenshuLiteResult['rows'] = []
  const notes: string[] = []
  let removedOral = 0
  let removedCliche = 0
  const splitN = sents.length > flat.length ? sents.length - flat.length : 0

  flat.forEach((s) => {
    const t = normSent(s)
    if (!t) return
    if (t !== s.trim()) {
      if (CLICHE_HEAD.test(s.trim())) removedCliche++
      removedOral++
    }
    rows.push({ t: endPunct(t), role: sentRole(t) })
  })

  const before = count(text)
  const after = count(rows.map((r) => r.t).join(''))
  if (splitN > 0) notes.push('拆开了 ' + splitN + ' 处过长句，断点放在转折或因果的连接词前。')
  if (removedCliche) notes.push('删去 ' + removedCliche + ' 处套话起手（随着社会发展／众所周知一类）。')
  if (removedOral) notes.push('清理口语与弱词：我觉得、非常、很多、然后、之类换成了书面表达。')
  if (!notes.length) notes.push('原段形式已经干净，只统一了句读，句子内容原样保留。')

  const roles = new Set(rows.map((r) => r.role))
  const gaps: string[] = []
  if (!roles.has('观点')) gaps.push('观点句')
  if (!roles.has('分析') && !roles.has('总结')) gaps.push('分析句')
  if (!roles.has('辩证')) gaps.push('辩证句')

  return {
    text: rows.map((r) => r.t).join(''),
    rows,
    notes,
    stat: { before, after, split: splitN, oral: removedOral, cliche: removedCliche },
    gaps,
  }
}

export function buildSkeleton(raw: string): WenshuSkeletonResult | null {
  const lite = rewriteLite(raw)
  if (!lite) return null
  const bucket: Record<string, string[]> = {}
  lite.rows.forEach((r) => {
    const slot = ROLE_TO_SLOT[r.role]
    if (!slot) return
    ;(bucket[slot] || (bucket[slot] = [])).push(r.t)
  })
  const rest = lite.rows.filter((r) => !ROLE_TO_SLOT[r.role]).map((r) => r.t)
  const rows = SLOTS.map((slot) => ({
    slot,
    t: (bucket[slot] || []).join(''),
    filled: !!(bucket[slot] && bucket[slot]!.length),
  }))
  return { rows, rest, gaps: rows.filter((r) => !r.filled).map((r) => r.slot) }
}

export function cleanPhrase(x: string): string {
  return String(x || '')
    .replace(/（[^）]*）/g, '').replace(/\([^)]*\)/g, '')
    .replace(/[「」“”‘’"']/g, '')
    .replace(/^[的地得]|[的地得]$/g, '')
    .replace(/[。！？，、；：\s]/g, '')
    .slice(0, 16)
}

export function coreOf(claim: string): { core: string; A: string; B: string } {
  const t = String(claim || '').replace(/（[^）]*）/g, '').replace(/\([^)]*\)/g, '').replace(/[。！？\s]/g, '')
  const m = t.match(/不是([^，,；]{2,18})[，,](?:而)?是([^，,；]{2,18})/)
  if (m) return { core: cleanPhrase(m[2]!), A: cleanPhrase(m[1]!), B: cleanPhrase(m[2]!) }
  const first = (t.split(/[，,；：]/)[0] || t).replace(/^(真正的|所谓|诚然|然而|因此|所以|我们|我认为)/, '')
  return { core: cleanPhrase(first), A: '', B: '' }
}

export function matchMaterials(
  claim: string,
  cards: WenshuMaterial[],
  limit?: number,
): { m: WenshuMaterial; s: number }[] {
  const t = String(claim || '')
  const th = classifyTheme(t).map((x) => x.key)
  const set: Record<string, number> = {}
  th.forEach((k) => { set[k] = 1 })
  const out = (cards || []).map((m) => {
    let rel = 0
    ;(m.themes || []).forEach((x) => {
      if (set[x]) rel += 3.2
      if (x.length >= 2 && t.indexOf(x) >= 0) rel += 2.4
      if (x.length >= 2 && m.title && t.indexOf(m.title) >= 0) rel += 3
    })
    if (rel <= 0) return { m, s: 0 }
    let s = rel
    if (m.explain) s += 1.1
    if (m.turn) s += 0.9
    if (m.case) s += 0.7
    if (m.type === 'person') s += 1.0
    else if (m.type === 'poem') s += 0.8
    else if (m.type === 'theory') s += 0.5
    if (count(m.text) > 210) s -= 0.8
    return { m, s: Math.round(s * 10) / 10 }
  }).filter((x) => x.s > 0).sort((a, b) => b.s - a.s)
  return out.slice(0, limit || 6)
}

export function composeFrame(claim: string, mat: WenshuMaterial): WenshuComposeResult {
  const c = String(claim || '').replace(/[。！？\s]+$/, '')
  const co = coreOf(c)
  let kase: string
  if (mat.case) kase = endPunct(mat.case)
  else if (mat.type === 'poem' && mat.quote) kase = '「' + String(mat.quote).replace(/[。！？；]+$/, '') + '」——' + String(mat.title || '') + '。'
  else kase = endPunct(mat.text)

  const parts = [
    { role: '观点句', t: c ? endPunct(c) : '', filled: !!c, source: c ? ('claim' as const) : null },
    { role: '阐释句', t: mat.explain ? endPunct(mat.explain) : '', filled: !!mat.explain, source: mat.explain ? ('material' as const) : null },
    { role: '事例句', t: kase, filled: !!kase, source: kase ? ('material' as const) : null },
    { role: '分析句', t: mat.turn ? endPunct(mat.turn) : '', filled: !!mat.turn, source: mat.turn ? ('material' as const) : null },
    { role: '辩证句', t: '', filled: false, source: null },
    { role: '总结句', t: '', filled: false, source: null },
  ]
  const gaps = parts.filter((p) => !p.filled).map((p) => p.role)
  return {
    claim: c,
    mat,
    core: co.core,
    parts,
    text: parts.filter((p) => p.filled).map((p) => p.t).join(''),
    words: parts.reduce((n, p) => n + count(p.t), 0),
    gaps,
  }
}

const KW_STOP = /^(有人|人说|一个|什么|怎么|这样|那样|可以|我们|你们|他们|自己|这个|那个|不是|就是|还是|以及|因为|所以|但是|如果|虽然|而是|已经|没有|不会|不能|应该|需要|对于|关于|通过|随着|材料|以上|要求|写作|文章|不少|于是|可能|其实|或者|并且|同时|其中|一种|一些|任何|所有|每个|人们|时候|问题|方面)$/
const STOP_CH = /[的了是在和也就都而与让有对这那我你他她它们不很更最要会能说个人上下中为之所以及但如若则其可将把从由]/

let vocabCache: string[] | null = null

export function kwVocab(cards: WenshuMaterial[], questions: WenshuQuestion[], mothers: WenshuMother[]): string[] {
  if (vocabCache) return vocabCache
  const set: Record<string, number> = {}
  const add = (w: string) => {
    const t = String(w || '').trim()
    if (t.length >= 2 && t.length <= 6) set[t] = 1
  }
  cards.forEach((m) => { (m.themes || []).forEach(add) ; (m.tags || []).forEach(add) })
  questions.forEach((q) => { (q.keywords || []).forEach(add) })
  mothers.forEach((m) => { add(String(m.id).replace(/^人与/, '')) })
  ;['技术', '效率', '幸福', '孤独', '自由', '距离', '真实', '虚拟', '时间', '记忆', '选择', '责任',
    '意义', '价值', '成长', '苦难', '创新', '传统', '经验', '认知', '想象', '语言', '尊严', '边界',
    '条件', '代价', '标准', '判断', '比较', '依赖', '疏离', '连接', '算法', '注意力', '表达', '沉默',
    '焦虑', '体面', '克制', '遗憾', '乡愁', '宽容', '清醒', '敬畏', '耐心', '分寸'].forEach(add)
  vocabCache = Object.keys(set)
  return vocabCache
}

export function autoKw(text: string, cards: WenshuMaterial[], questions: WenshuQuestion[], mothers: WenshuMother[]): string[] {
  const t = String(text || '')
  const out: string[] = []
  ;(t.match(/「([^」]{2,10})」/g) || []).forEach((s) => {
    const v = s.replace(/[「」]/g, '')
    if (out.indexOf(v) < 0) out.unshift(v)
  })
  const BAD_KW = /^(写作|文章|作文|材料|要求|题目|阅读|考生|字左右|不少于|自选|角度)$/
  kwVocab(cards, questions, mothers).forEach((w) => {
    if (out.length >= 5) return
    if (out.indexOf(w) >= 0) return
    if (BAD_KW.test(w)) return
    if (t.indexOf(w) >= 0) out.push(w)
  })
  if (out.length < 2) {
    const seg = t.replace(/[^\u4e00-\u9fff]/g, ' ').split(/\s+/)
    const cnt: Record<string, number> = {}
    seg.forEach((s) => {
      for (let i = 0; i + 2 <= s.length; i++) {
        const w = s.slice(i, i + 2)
        if (KW_STOP.test(w)) continue
        if (STOP_CH.test(w.charAt(0)) || STOP_CH.test(w.charAt(1))) continue
        cnt[w] = (cnt[w] || 0) + 1
      }
    })
    Object.keys(cnt).filter((w) => cnt[w]! >= 2)
      .sort((a, b) => cnt[b]! - cnt[a]!)
      .forEach((w) => {
        if (out.length < 5 && out.indexOf(w) < 0) out.push(w)
      })
  }
  return out.slice(0, 5)
}

export function qGroup(type: string): string {
  const s = String(type || '')
  if (/真题/.test(s)) return '真题'
  if (/模拟/.test(s)) return '模拟题'
  if (/学案|练习|作业/.test(s)) return '学案练习'
  return '其他'
}

export function brief(t: string, n = 66): string {
  const s = String(t || '').replace(/\s+/g, ' ').trim()
  if (s.length <= n) return s
  const cut = s.slice(0, n)
  const k = Math.max(cut.lastIndexOf('。'), cut.lastIndexOf('；'), cut.lastIndexOf('，'))
  if (k > n * 0.45) return cut.slice(0, k) + '……'
  return cut + '……'
}
