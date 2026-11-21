import type { MathProblem, MistakeItem, VariantItem } from './types'

const dailyProblems = [
  {
    id: 91001,
    title: '等差数列的前项和',
    stem: '已知等差数列 {aₙ} 的首项 a₁ = 3，公差 d = 2。求前 8 项的和 S₈。',
    expectedAnswer: '80',
    explanation: '先算出末项 a₈ = 3 + 7 × 2 = 17。等差数列求和公式给出 S₈ = 8 × (3 + 17) ÷ 2 = 80。',
  },
  {
    id: 91002,
    title: '抛物线的最低点',
    stem: '设 f(x) = x² − 6x + 11。求 f(x) 在实数范围内的最小值。',
    expectedAnswer: '2',
    explanation: '配方得 f(x) = (x − 3)² + 2。平方项在 x = 3 时取到最小值 0，所以 f(x) 的最小值为 2。',
  },
]

export function mockDailyProblem(date: string) {
  const day = Math.floor(Date.parse(date) / 86_400_000)
  return dailyProblems[Math.abs(day) % dailyProblems.length]!
}

export const mathProblem: MathProblem = {
  stem: '已知函数 f(x) = ln x − ax + 1。若对任意 x > 0，f(x) ≤ 0 恒成立，求实数 a 的取值范围。',
  source: '人教A版 · 选择性必修第二册',
  knowledge: '导数与恒成立问题',
  levels: [
    {
      title: '先想思路',
      content:
        '这是含参恒成立问题：参数 a 和变量 x 混在一个不等式里。第一反应应该是——能不能把 a 分离出来，让问题变成"求右边那个函数的最大值"？先别往下看，自己动笔分离一次试试。',
    },
    {
      title: '再给一点提示',
      content:
        '分离参数得：a ≥ (ln x + 1) / x 对任意 x > 0 成立，即 a ≥ h(x) 的最大值，其中 h(x) = (ln x + 1) / x。现在问题变成求 h(x) 在 (0, +∞) 上的最大值。想一想：h′(x) 等于什么？分子会化简成什么？',
    },
    {
      title: '看完整解法',
      content:
        '求导：h′(x) = [(1/x) · x − (ln x + 1)] / x² = −ln x / x²。\n令 h′(x) > 0，得 0 < x < 1；令 h′(x) < 0，得 x > 1。\n故 h(x) 在 (0, 1) 上单调递增，在 (1, +∞) 上单调递减，最大值为 h(1) = 1。\n又 x → 0⁺ 时 h(x) → −∞，x → +∞ 时 h(x) → 0，最大值确为 1。\n综上 a ≥ 1，即 a 的取值范围是 [1, +∞)。\n回顾：分离参数后"求导定单调、端点极限扫尾"，这是恒成立问题的标准三步。',
    },
  ],
  finalQuestion:
    '想一想：如果不分离参数，直接对 f(x) 分类讨论求最大值，是否也可行？两种方法各适合什么场景？把你的想法记到错题本里。',
}

export const variants: VariantItem[] = [
  {
    id: 'isomorphic',
    label: '同构变式',
    stem: '已知函数 g(x) = 2ln x − ax。若对任意 x > 0，g(x) ≤ 0 恒成立，求实数 a 的取值范围。',
    hint: '与原题同构：分离得 a ≥ 2ln x / x，对 h(x) = 2ln x / x 求导，最大值出现在 x = e 处。',
  },
  {
    id: 'condition',
    label: '条件变式',
    stem: '已知函数 f(x) = ln x − ax + 1 有两个不同的零点，求实数 a 的取值范围。',
    hint: '条件从"恒成立"换成"有两个零点"。先看 a ≤ 0 的情况：f(x) 是否可能恰有两个零点？再讨论 0 < a < 1。',
  },
  {
    id: 'reverse',
    label: '逆向变式',
    stem: '已知函数 f(x) = ln x − ax + 1。若存在 x₀ > 0，使得 f(x₀) > 0，求实数 a 的取值范围。',
    hint: '逆向命题："存在"成立只需 f(x) 的最大值大于 0。对照原题结论 [1, +∞)，想一想补集是什么。',
  },
]

export const mistakeKnowledges = ['导数的应用', '导数几何意义', '圆锥曲线', '计数原理', '立体几何']

export const mistakeTypes = ['概念不清', '公式条件遗漏', '运算错误', '方法选择不当']

export const mistakes: MistakeItem[] = [
  {
    id: 'm-1',
    stem: '若函数 f(x) = x³ − 3ax + 2 在 x = 1 处取得极值，求 a 的值，并判断是极大值还是极小值。',
    knowledge: '导数的应用',
    errorType: '概念不清',
    status: 'learning',
    date: '2026-11-08',
    analysis: '把 f′(1) = 0 当作极值的充分条件直接下结论，未检验 x = 1 两侧导数是否变号。算得 a 后应列表判断单调性再作答。',
  },
  {
    id: 'm-2',
    stem: '求过点 P(1, 2) 且与曲线 y = ln x 相切的直线方程。',
    knowledge: '导数几何意义',
    errorType: '方法选择不当',
    status: 'unmastered',
    date: '2026-11-11',
    analysis: '默认 P 在曲线上，直接以 P 为切点求切线。点 P 不在 y = ln x 上，应设切点 (t, ln t) 待定，联立"切线过 P"解出 t。',
  },
  {
    id: 'm-3',
    stem: '椭圆 x²/4 + y²/3 = 1，过右焦点且斜率为 1 的直线交椭圆于 A、B 两点，求 |AB|。',
    knowledge: '圆锥曲线',
    errorType: '公式条件遗漏',
    status: 'mastered',
    date: '2026-10-28',
    analysis: '用焦点弦公式 |AB| = 2a(1 − e²)/(1 − e²cos²θ) 时记错系数，且忘记先验证直线与椭圆确实相交。联立韦达定理更稳。',
  },
  {
    id: 'm-4',
    stem: '求 (x + 2/x)⁶ 展开式中 x² 项的系数。',
    knowledge: '计数原理',
    errorType: '运算错误',
    status: 'mastered',
    date: '2026-10-21',
    analysis: '通项 C(6,k)·x^(6−k)·(2/x)^k 处理指数时算成 6 − 2k，导致整题错向。写通项时指数与系数分步标注可避免。',
  },
  {
    id: 'm-5',
    stem: '在正方体 AB CD—A₁B₁C₁D₁ 中，求异面直线 AC 与 BD₁ 所成角的大小。',
    knowledge: '立体几何',
    errorType: '概念不清',
    status: 'learning',
    date: '2026-11-15',
    analysis: '把"异面直线所成角"与"线面角"混用，平移 BD₁ 时方向也找错。规范做法：平移其中一条至相交，取锐角或直角。',
  },
]
