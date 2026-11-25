import type {
  CompositionOutline,
  CompositionTopic,
  DictationItem,
  DictationPhenomenonItem,
  EssayReviewData,
  EssayVersion,
  FrameworkFeedback,
  WritingMaterial,
} from './types'

export const compositionTopics: CompositionTopic[] = [
  {
    id: 'boundary',
    material:
      '现代人似乎活在各种"边界"之中：手机的推送边界、平台的算法边界、人际的社交边界。有人说，边界让人安心；也有人说，边界让人窒息。以上材料引发了你怎样的联想与思考？请写一篇文章。',
    requirements: ['选准角度，确定立意，自拟标题，写一篇议论文', '不要套作，不得抄袭，不得泄露个人信息', '不少于 800 字'],
    angleHints: ['边界与自由的关系', '数字时代的注意力边界', '人际关系中的心理边界', '守界与破界的辩证'],
  },
  {
    id: 'fast-slow',
    material:
      '高铁不断提速，外卖以分钟计算，"倍速播放"成为看剧标配。与此同时，"慢综艺""慢骑行"也悄然兴起。快有快的好处，慢有慢的道理。以上材料引发了你怎样的思考？请写一篇文章。',
    requirements: ['选准角度，确定立意，自拟标题，写一篇议论文', '不得抄袭与套作', '不少于 800 字'],
    angleHints: ['快是效率，慢是沉淀', '该快则快，该慢则慢', '被加速的生活与失速的心', '快慢背后的时代心态'],
  },
  {
    id: 'useless-use',
    material:
      '庄子说："人皆知有用之用，而莫知无用之用也。"如今，人们习惯用"有没有用"来衡量一件事：读名著有用吗？发呆有用吗？请结合材料谈谈你的看法。',
    requirements: ['选准角度，确定立意，自拟标题，写一篇议论文', '不得抄袭与套作', '不少于 800 字'],
    angleHints: ['无用之用是为大用', '急功近利时代的价值窄化', '短期功用与长期滋养', '为心灵留一块"无用"的自留地'],
  },
]

export const outline: CompositionOutline = {
  title: '《门内有定守，门外有天地》',
  sections: [
    {
      stage: '引论',
      content:
        '由"骑手困于系统、学生困于排名"等现实情境切入，指出技术时代边界正在被抹平；亮出中心论点：守界不是画地为牢，而是安顿自我、走向丰盈的前提。',
    },
    {
      stage: '分论点一 · 是什么',
      content:
        '先厘清概念：边界不是墙，而是门。把"守界"与"封闭"切割开，避免立意被误解，为后文的辩证张本。',
    },
    {
      stage: '分论点二 · 为什么（时间）',
      content:
        '守时间之界，创造才有发生的容器。素材：康德每日准时散步、村上春树的写作与跑步节奏，论证"边界之内的时间才真正属于自己"。',
    },
    {
      stage: '分论点三 · 为什么（心理）',
      content:
        '守心理之界，才能在他人目光中站稳自身。素材：陶渊明"心远地自偏"——边界不在田园，而在内心。',
    },
    {
      stage: '分论点四 · 怎么办',
      content:
        '让界为"通"服务：钱锺书闭门治学而著作通世，说明守界者反而能更开阔地走向世界，完成"守—通"的闭环。',
    },
    {
      stage: '结论',
      content: '回扣"门"的意象收束：门内有定守，门外有天地。升华：守界，正是为了更好地走向世界。',
    },
  ],
}

export const frameworkFeedback: FrameworkFeedback = {
  thesis: {
    verdict: '贴合',
    comment:
      '论点成立且贴合材料，"安顿自我"与"走向丰盈"构成递进关系，立意有辨识度。建议开篇点题时把"前提"一词说透，让第一段就立住逻辑支点。',
  },
  points: [
    {
      verdict: '待调整',
      comment:
        '"把有限的日子过成复利"表述新颖，但"复利"是金融术语，与全文"安顿自我"的语体不统一。建议改为"把有限的日子过得从容而扎实"。',
    },
    {
      verdict: '合格',
      comment:
        '"在众声喧哗中站稳自己"有画面感。但目前与分论点一同在谈"自我管理"，角度有重叠；建议把此点明确侧重"他者的目光"，两段才拉开层次。',
    },
    {
      verdict: '亮点',
      comment:
        '有辩证意识，是三个分论点中最亮的一个，"以定为基走向世界"直接回应了材料的另一面。建议前置到第二位，形成"守—守—通"的递进节奏。',
    },
  ],
  overall:
    '框架成立，接近"是什么—为什么—怎么办"的规范变体。两个改进方向：统一语体，避免术语与口语混杂；让三个分论点句式对仗，增强排布气势。',
}

export const essayReview: EssayReviewData = {
  title: '守住边界，方见天地',
  prompt: '话题作文："边界"，自拟标题，不少于 800 字。',
  paragraphs: [
    {
      text: '外卖骑手被困在系统里，学生被圈定在排名里，我们随时在线、随时被打断——技术时代的边界正在被一点点抹平。有人把边界视作束缚，急于越界；我却以为，守住边界，不是画地为牢，而是在喧嚣中为自己圈出一方能静心生长的天地。',
      comments: [
        {
          anchor: '守住边界，不是画地为牢',
          note: '开篇从现实情境切入，迅速亮出观点，"画地为牢"与"静心生长"形成张力，立意有辨识度。',
          kind: 'highlight',
        },
      ],
    },
    {
      text: '守住时间的边界，是对生活节奏的主动掌控。康德每日下午准点散步，柯尼斯堡的居民用他来校对钟表；村上春树凌晨四点起床写作，跑步与写作的边界数十年不曾移动。他们深知：唯有边界之内的时间真正属于自己，创造才可能发生。',
      comments: [
        {
          anchor: '用他来校对钟表',
          note: '康德事例经典而贴切，细节生动，与"时间边界"扣合紧密。',
          kind: 'highlight',
        },
        {
          anchor: '他们深知',
          note: '此处可以再进一层：补一句"边界恰恰给了他们自由"，把"守"与"自由"的关联点破，避免停留在例证罗列。',
          kind: 'suggestion',
        },
      ],
    },
    {
      text: '守住心理的边界，方能在众声喧哗中站稳自身。社交媒体上，点赞数成为衡量价值的标尺，热搜榜替我们决定该为什么愤怒、该为谁感动，他人的目光时刻穿透进来。陶渊明说"心远地自偏"，边界不在田园，而在内心；当他人在舆论的浪潮里随波逐流时，有边界的人始终知道自己站在哪里。',
      comments: [
        {
          anchor: '点赞数成为衡量价值的标尺，热搜榜替我们决定该为什么愤怒、该为谁感动',
          note: '现象罗列偏长，一句点到为止即可。建议压缩为"点赞与热搜正在替我们决定感受"，更凝练有力。',
          kind: 'issue',
        },
        {
          anchor: '边界不在田园，而在内心',
          note: '化用"心远地自偏"并翻出新意，是全文最见巧思的一笔。',
          kind: 'highlight',
        },
      ],
    },
    {
      text: '当然，守界绝非拒人千里的封闭。真正的边界不是一堵墙，而是一扇门：门内有所定守，门外有所往来。钱锺书闭门谢客却著作通世，恰是"守"与"通"的最好注脚。',
      comments: [
        {
          anchor: '真正的边界不是一堵墙，而是一扇门',
          note: '让步段处理成熟，"墙与门"的比喻精准，为全文提供了核心意象。',
          kind: 'highlight',
        },
      ],
    },
    {
      text: '愿我们都能在无边的喧嚣里，守好自己的一亩三分地：时间上守界，故日有所进；心理上守界，故心有所安。门内有定守，门外有天地。',
      comments: [
        {
          anchor: '一亩三分地',
          note: '口语化表达与全文典雅基调略有落差，可改为"一方自留的天地"。',
          kind: 'issue',
        },
        {
          anchor: '门内有定守，门外有天地',
          note: '结尾回扣标题意象，很好。若能再添半句点破"守界正是为了更好地走向世界"，收束会更完整。',
          kind: 'suggestion',
        },
      ],
    },
  ],
  dimensions: [
    {
      name: '内容（立意与材料）',
      score: 18,
      max: 20,
      comment: '立意准确且有层次，"守"与"通"的辩证处理见思维深度。',
    },
    {
      name: '表达（结构与语言）',
      score: 16,
      max: 20,
      comment: '五段式规范，让步段自然；个别语句冗长与口语化表达需打磨。',
    },
    {
      name: '发展等级（深刻·丰富·文采）',
      score: 12,
      max: 20,
      comment: '"墙—门—天地"的比喻系统统一，已有亮点；哲思深度还可再挖。',
    },
  ],
  totalScore: 46,
  totalMax: 60,
  grade: '二类文上',
  overall:
    '这是一篇立意清晰、结构完整的规范议论文。亮点在比喻系统的统一（墙—门—天地）与让步段的成熟处理。主要提升空间在语言的精度控制与现象描写的凝练度。按批注修改第三段并打磨结尾后，有望冲击一类文下限。',
}

export const essayVersions: EssayVersion[] = [
  {
    id: 'boundary-v1',
    title: '也说边界',
    date: '2026-10-12',
    score: 38,
    note: '初稿：立意停留在"守规矩"层面，论点句式随意，例证单薄，结尾口号化。',
    paragraphs: [
      '边界就是划分范围的线。国与国之间有边界，人与人之间也有边界。如今社会节奏快，边界越来越模糊，所以我们要守住边界。',
      '守边界很重要。康德每天准时散步，说明他有边界意识，所以成了大哲学家。我们也应该像他一样，给自己定规矩。',
      '不守边界会怎样？手机一刷就停不下来，作业写不完，成绩下滑，还会焦虑。可见不守边界危害很大。',
      '当然，边界也不能太死板。该社交时要社交，该放松时要放松，把握一个度就好。',
      '让我们守住边界，成为更好的自己！',
    ],
  },
  {
    id: 'boundary-v2',
    title: '门内有定守，门外有天地',
    date: '2026-10-26',
    score: 46,
    note: '二稿：立意升维至"守与通的辩证"，比喻系统统一，让步段成熟，结构规范。',
    paragraphs: [
      '外卖骑手被困在系统里，学生被圈定在排名里——技术时代的边界正在被一点点抹平。我却以为，守住边界，不是画地为牢，而是在喧嚣中为自己圈出一方能静心生长的天地。',
      '守住时间的边界，是对生活节奏的主动掌控。康德每日下午准点散步，柯尼斯堡的居民用他来校对钟表。他们深知：唯有边界之内的时间真正属于自己，创造才可能发生。',
      '守住心理的边界，方能在众声喧哗中站稳自身。陶渊明说"心远地自偏"，边界不在田园，而在内心；有边界的人始终知道自己站在哪里。',
      '当然，守界绝非拒人千里的封闭。真正的边界不是一堵墙，而是一扇门：门内有所定守，门外有所往来。',
      '时间上守界，故日有所进；心理上守界，故心有所安。门内有定守，门外有天地。',
    ],
  },
]

export const versionChanges: string[] = [
  '中心论点从"守规矩"升级为"安顿自我"，立意升维',
  '增加让步段，正面回应"守界即封闭"的质疑',
  '语言统一为典雅书面语，删除"可见""很重要"等口语化表达',
  '标题由直白的《也说边界》改为意象化的《门内有定守，门外有天地》',
  '结尾由口号收束改为回扣核心意象收束',
]

export const dictationItems: DictationItem[] = [
  {
    id: 'quanxue-1',
    source: '《劝学》荀子',
    hint: '《劝学》中，荀子以步行和水流为喻，从反面说明学习必须注重日积月累的两组句子是“________，________；________，________”。',
    answer: '故不积跬步，无以至千里；不积小流，无以成江海。',
    commonErrors: ['"跬"误作"蹊 / 硅"', '"至"误作"致"'],
  },
  {
    id: 'quanxue-2',
    source: '《劝学》荀子',
    hint: '《劝学》中，荀子以雕刻金属和石头为喻，强调学习贵在坚持不懈的两句是“________，________”。',
    answer: '锲而不舍，金石可镂。',
    commonErrors: ['"锲"误作"契 / 挈"', '"镂"误作"楼 / 漏"'],
  },
  {
    id: 'chibifu-1',
    source: '《赤壁赋》苏轼',
    hint: '《赤壁赋》中，客人以蜉蝣和大海中的一粒小米为喻，感叹个人生命短暂而渺小的两句是“________，________”。',
    answer: '寄蜉蝣于天地，渺沧海之一粟。',
    commonErrors: ['"蜉蝣"误作"浮游"', '"粟"误作"栗"'],
  },
  {
    id: 'chibifu-2',
    source: '《赤壁赋》苏轼',
    hint: '《赤壁赋》中，苏子认为江上的清风和山间的明月可以任人欣赏、永不枯竭，写它们进入耳目便成为声音和色彩的四句是“________，________，________，________”。',
    answer: '惟江上之清风，与山间之明月，耳得之而为声，目遇之而成色。',
    commonErrors: ['"惟"误作"唯 / 维"'],
  },
  {
    id: 'lisao-1',
    source: '《离骚》屈原',
    hint: '《离骚》中，屈原以驾驭骏马奔驰和在前引路为喻，表达愿做革新先驱的两句是“________，________”。',
    answer: '乘骐骥以驰骋兮，来吾道夫先路。',
    commonErrors: ['"骐骥"误写', '"道"误作"导"'],
  },
  {
    id: 'yumiren-1',
    source: '《虞美人》李煜',
    hint: '《虞美人》中，李煜把满腔愁绪比作滚滚东去的一江春水，将抽象情感写得具体可感的两句是“________，________”。',
    answer: '问君能有几多愁？恰似一江春水向东流！',
    commonErrors: ['"愁"误写作"忧"', '"似"误作"是"'],
  },
]

// 词义默写演示数据：hint=释义题面，answer=期望答词，phenomenon=文言现象类目
export const wordMeaningItems: DictationPhenomenonItem[] = [
  {
    id: 'wm-quanxue-1',
    source: '《劝学》荀子',
    phenomenon: '通假',
    hint: '"虽有槁暴，不复挺者"中的"暴"：写出其通假本字并释义',
    answer: '同"曝"，晒',
    commonErrors: ['只答"晒"，漏"同曝"', '本字误写作"爆"'],
  },
  {
    id: 'wm-quanxue-2',
    source: '《劝学》荀子',
    phenomenon: '古今异义',
    hint: '"君子博学而日参省乎己"中的"博学"，古义是什么？',
    answer: '古义：广泛地学习',
    commonErrors: ['误用今义"学问广博精深"', '漏写"广泛地"'],
  },
  {
    id: 'wm-quanxue-3',
    source: '《劝学》荀子',
    phenomenon: '词类活用',
    hint: '"假舟楫者，非能水也"中的"水"，写出其用法与含义',
    answer: '名词活用作动词，游水',
    commonErrors: ['答成名词本义"水"', '漏"活用作动词"'],
  },
  {
    id: 'wm-lisao-1',
    source: '《离骚》屈原',
    phenomenon: '古今异义',
    hint: '"怨灵修之浩荡兮"中的"浩荡"，古义是什么？',
    answer: '古义：荒唐、没有准则',
    commonErrors: ['误用今义"水势盛大"', '释义漏"没有准则"'],
  },
]

// 文言翻译演示数据：hint=待译句面，answer=参考译句，phenomenon=考查类目
export const translationItems: DictationPhenomenonItem[] = [
  {
    id: 'tr-quanxue-1',
    source: '《劝学》荀子',
    phenomenon: '特殊句式',
    hint: '翻译：君子生非异也，善假于物也。',
    answer: '君子的天性跟一般人并没有什么差别，只是善于借助外物罢了。',
    commonErrors: ['"生"误译为"出生"', '漏译"善"与"假"'],
  },
  {
    id: 'tr-quanxue-2',
    source: '《劝学》荀子',
    phenomenon: '关键实词',
    hint: '翻译：学不可以已。',
    answer: '学习是不可以停止的。',
    commonErrors: ['"已"误译为"已经"', '译成半文半白"学习不可以已"'],
  },
  {
    id: 'tr-chibifu-1',
    source: '《赤壁赋》苏轼',
    phenomenon: '关键实词',
    hint: '翻译：浩浩乎如冯虚御风，而不知其所止。',
    answer: '浩浩荡荡就像凌空乘风飞行，不知道将停留在何处。',
    commonErrors: ['"冯虚"未落实为"凌空"', '"止"漏译'],
  },
  {
    id: 'tr-chibifu-2',
    source: '《赤壁赋》苏轼',
    phenomenon: '特殊句式',
    hint: '翻译：渺渺兮予怀，望美人兮天一方。',
    answer: '我的心怀渺远，眺望美人（思慕之人）啊，却在天的另一方。',
    commonErrors: ['"美人"径译为"美女"不点明寄托', '主客倒置，不调整语序'],
  },
]

export const writingMaterials: WritingMaterial[] = [
  {
    id: 101,
    kind: 'person',
    title: '樊锦诗：择一事，终一生',
    content:
      '樊锦诗自北大考古系毕业后扎根敦煌五十余年，主持"数字敦煌"工程，让千年壁画得以永久保存。她说："我这一辈子就做了一件事，就是守护莫高窟。"',
    themes: ['坚守', '热爱', '长期主义'],
    angles: ['择业与初心', '平凡岗位的伟大'],
    origin: 'self',
    source: '《我心归处是敦煌》',
    verification: 'verified',
    note: '引用时注意"锦"与"窟"的写法。',
    linkedWorkIds: [],
    createdAt: '2026-09-12T08:00:00Z',
  },
  {
    id: 102,
    kind: 'quote',
    title: '心远地自偏',
    content: '问君何能尔？心远地自偏。',
    themes: ['边界', '内心', '自律'],
    angles: ['心理边界', '向内求索'],
    origin: 'self',
    source: '陶渊明《饮酒·其五》',
    verification: 'verified',
    note: null,
    linkedWorkIds: [],
    createdAt: '2026-09-20T08:00:00Z',
  },
  {
    id: 103,
    kind: 'data',
    title: '国民综合阅读率（AI 生成示例）',
    content: '示例演示数据：第二十二次全国国民阅读调查显示，我国成年国民综合阅读率保持在 80% 以上，数字化阅读方式接触率持续上升。',
    themes: ['阅读', '数字时代'],
    angles: ['传统与新兴媒介'],
    origin: 'ai',
    source: '第二十二次全国国民阅读调查',
    verification: 'unverified',
    note: 'AI 生成，引用前请核对原始调查报告。',
    linkedWorkIds: [],
    createdAt: '2026-10-08T08:00:00Z',
  },
  {
    id: 104,
    kind: 'expression',
    title: '边界是门，不是墙',
    content: '真正的边界不是一堵墙，而是一扇门：门内有所定守，门外有所往来。',
    themes: ['边界', '辩证'],
    angles: ['守与通的辩证'],
    origin: 'self',
    source: null,
    verification: 'unverified',
    note: '自己拟的金句，适合做标题或收束句。',
    linkedWorkIds: [],
    createdAt: '2026-10-15T08:00:00Z',
  },
]

let nextMockMaterialId = 9001

export function addMockMaterial(input: Omit<WritingMaterial, 'id' | 'linkedWorkIds' | 'createdAt'>): WritingMaterial {
  const material: WritingMaterial = {
    ...input,
    id: nextMockMaterialId++,
    linkedWorkIds: [],
    createdAt: new Date().toISOString(),
  }
  writingMaterials.push(material)
  return material
}

export function patchMockMaterial(id: number, patch: Partial<WritingMaterial>): WritingMaterial | undefined {
  const material = writingMaterials.find((m) => m.id === id)
  if (!material) return undefined
  Object.assign(material, patch)
  return material
}

export function removeMockMaterial(id: number): boolean {
  const idx = writingMaterials.findIndex((m) => m.id === id)
  if (idx < 0) return false
  writingMaterials.splice(idx, 1)
  return true
}
