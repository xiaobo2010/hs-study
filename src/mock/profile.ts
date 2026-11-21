import type { CalendarDay, MasteryGroup, StudyStats } from './types'

export const masteryGroups: MasteryGroup[] = [
  {
    key: 'chinese',
    name: '语文',
    items: [
      { name: '名篇默写', mastery: 76 },
      { name: '议论文结构', mastery: 62 },
      { name: '文言文实词推断', mastery: 58 },
    ],
  },
  {
    key: 'math',
    name: '数学',
    items: [
      { name: '立体几何建系', mastery: 66 },
      { name: '圆锥曲线联立', mastery: 48 },
      { name: '导数与恒成立', mastery: 41 },
    ],
  },
  {
    key: 'english',
    name: '英语',
    items: [
      { name: '语法填空', mastery: 71 },
      { name: '完形填空线索意识', mastery: 57 },
      { name: '读后续写情节', mastery: 54 },
    ],
  },
]

export const studyStats: StudyStats = {
  mistakesTotal: 47,
  mistakesMastered: 21,
  essayTotal: 12,
  essayAvgScore: 43,
  wordsMastered: 1268,
  wordsTarget: 3500,
  streak: 12,
}

const counts = [3, 4, 0, 2, 3, 1, 0, 4, 3, 2, 5, 1, 0, 3, 4, 2, 0, 3, 4]

export const calendarDays: CalendarDay[] = Array.from({ length: 30 }, (_, i) => {
  const date = i + 1
  if (date > 19) {
    return { date, count: 0, state: 'future' as const }
  }
  const count = counts[i]
  const state = count >= 3 ? ('done' as const) : count > 0 ? ('partial' as const) : ('none' as const)
  return { date, count, state }
})

export const monthlySummary = '本月已学习 17 天，完成 51 项任务，出勤率 89%。默写正确率提升最明显。'
