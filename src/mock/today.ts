import type { LearningActivity, TodayTask } from './types'

export const todayActivity: LearningActivity = {
  today: { attempts: 8, words: 15, writingVersions: 1 },
  total: { attempts: 126, words: 238, writingVersions: 9 },
}

export const todayTasks: TodayTask[] = [
  {
    id: 'words-review',
    subject: 'english',
    title: '英语复习词',
    detail: '百词斩式 · 识别 / 选择 / 拼写',
    count: 15,
    doneCount: 0,
    route: '/english/words',
  },
  {
    id: 'dictation-due',
    subject: 'chinese',
    title: '语文到期默写',
    detail: '《劝学》《赤壁赋》等 6 句',
    count: 6,
    doneCount: 0,
    route: '/chinese/dictation',
  },
  {
    id: 'math-variant',
    subject: 'math',
    title: '数学错题变式',
    detail: '导数恒成立 · 1 道同构变式',
    count: 1,
    doneCount: 0,
    route: '/math/variant',
  },
  {
    id: 'writing-mini',
    subject: 'chinese',
    title: '写作小任务',
    detail: '议论文分论点打磨 · 约 15 分钟',
    count: 1,
    doneCount: 0,
    route: '/chinese/composition',
  },
]

export const streak = 12

export const streakRecent = [true, true, false, true, true, true, true]
