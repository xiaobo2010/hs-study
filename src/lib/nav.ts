import {
  BookMarked,
  BookOpen,
  Camera,
  CalendarDays,
  FileText,
  GraduationCap,
  Languages,
  Library,
  LineChart,
  FolderOpen,
  Presentation,
  ListChecks,
  NotebookPen,
  PenLine,
  Repeat,
  ScrollText,
  Sigma,
  Sunrise,
  UserRound,
  Wallet,
} from 'lucide-vue-next'
import type { MobileNavItem, NavGroup } from 'xiaobo-ui'
import { Sparkles } from 'lucide-vue-next'

export const navGroups: NavGroup[] = [
  {
    label: '今日学习',
    key: 'brand',
    items: [
      { to: '/', title: '每日任务', icon: Sunrise },
      { to: '/coach', title: 'AI 学习教练', icon: Sparkles },
    ],
  },
  {
    label: '学习工具',
    key: 'brand',
    items: [
      { to: '/courseware', title: '我的课件', icon: Presentation },
      { to: '/library', title: '个人空间', icon: FolderOpen },
    ],
  },
  {
    label: '语文',
    key: 'chinese',
    items: [
      { to: '/chinese/composition', title: '作文工作台', icon: PenLine },
      { to: '/chinese/materials', title: '素材库', icon: BookMarked },
      { to: '/chinese/dictation', title: '理解性默写', icon: ScrollText },
    ],
  },
  {
    label: '数学',
    key: 'math',
    items: [
      { to: '/math/lab', title: '数学探究', icon: LineChart },
      { to: '/math/daily', title: '每日一题', icon: CalendarDays },
      { to: '/math/bank', title: '高考真题库', icon: Library },
      { to: '/math/diagnose', title: '拍题诊断与讲解', icon: Camera },
      { to: '/math/solve', title: '手写解答评分', icon: PenLine },
      { to: '/math/variant', title: '变式训练', icon: Repeat },
      { to: '/math/mistakes', title: '错题本', icon: NotebookPen },
    ],
  },
  {
    label: '英语',
    key: 'english',
    items: [
      { to: '/english/words', title: '背单词', icon: Library },
      { to: '/english/practice', title: '出题训练', icon: ListChecks },
      { to: '/english/writing', title: '读后续写与应用文', icon: FileText },
    ],
  },
  {
    label: '我的',
    key: 'brand',
    items: [
      { to: '/profile', title: '学习档案', icon: GraduationCap },
      { to: '/account/plans', title: '账户与套餐', icon: Wallet },
    ],
  },
]

export const mobileNavItems: MobileNavItem[] = [
  { to: '/', title: '今日', icon: Sunrise, key: 'brand' },
  { to: '/chinese/composition', title: '语文', icon: BookOpen, key: 'chinese' },
  { to: '/math/diagnose', title: '数学', icon: Sigma, key: 'math' },
  { to: '/english/words', title: '英语', icon: Languages, key: 'english' },
  { to: '/profile', title: '我的', icon: UserRound, key: 'brand' },
]
