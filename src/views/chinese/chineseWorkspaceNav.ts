import type { Component } from 'vue'
import {
  Home,
  BookMarked,
  Quote,
  FileText,
  Target,
  Sparkles,
  ScanLine,
  Folder,
  BookOpenCheck,
  Bookmark,
  Bot,
} from '@lucide/vue'

export interface NavItem {
  id: string
  label: string
  desc: string
  icon: Component
  path: string
  query?: Record<string, string>
  children?: NavItem[]
}

export interface NavGroup {
  id?: string
  label: string
  items: NavItem[]
}

export const chineseWorkspaceNav: NavGroup[] = [
  {
    id: 'overview',
    label: '概览',
    items: [
      {
        id: 'home',
        label: '工作台',
        desc: '搜索、每日一言与书库',
        icon: Home,
        path: '/chinese',
      },
    ],
  },
  {
    id: 'writing',
    label: '写作',
    items: [
      {
        id: 'composition',
        label: '作文写作',
        desc: '审题、提纲、写作与评改',
        icon: Target,
        path: '/chinese/composition',
        query: { w: 'practice' },
        children: [
          {
            id: 'comp-home',
            label: '工作台',
            desc: '开始新作文',
            icon: Home,
            path: '/chinese/composition',
            query: { w: 'home' },
          },
          {
            id: 'comp-practice',
            label: '练习写作',
            desc: '完整写作流程',
            icon: Target,
            path: '/chinese/composition',
            query: { w: 'practice' },
          },
          {
            id: 'comp-langup',
            label: '语言升格',
            desc: '提升表达质量',
            icon: Sparkles,
            path: '/chinese/composition',
            query: { w: 'langup' },
          },
          {
            id: 'comp-recap',
            label: '写作复盘',
            desc: 'AI 体检和改写',
            icon: ScanLine,
            path: '/chinese/composition',
            query: { w: 'recap' },
          },
        ],
      },
      {
        id: 'practices',
        label: '已保存练习',
        desc: '我的写作存稿',
        icon: Bookmark,
        path: '/chinese/practices',
      },
    ],
  },
  {
    id: 'reading',
    label: '阅读',
    items: [
      {
        id: 'essays',
        label: '范文库',
        desc: '整篇精读与学习',
        icon: BookMarked,
        path: '/chinese/composition',
        query: { w: 'essays' },
      },
      {
        id: 'passages',
        label: '语段赏析',
        desc: '精彩语段的骨架',
        icon: Quote,
        path: '/chinese/composition',
        query: { w: 'passages' },
      },
    ],
  },
  {
    id: 'question-bank',
    label: '题库',
    items: [
      {
        id: 'questions',
        label: '真题库',
        desc: '历年真题与解析',
        icon: FileText,
        path: '/chinese/composition',
        query: { w: 'questions' },
      },
    ],
  },
  {
    id: 'materials',
    label: '素材库',
    items: [
      {
        id: 'materials-manage',
        label: '素材管理',
        desc: '素材卡片库',
        icon: Folder,
        path: '/chinese/materials',
        children: [
          {
            id: 'materials-public',
            label: '公开素材',
            desc: '浏览人物、名言与事例',
            icon: Folder,
            path: '/chinese/materials',
          },
          {
            id: 'materials-mine',
            label: '我的素材',
            desc: '查看已保存素材',
            icon: Folder,
            path: '/chinese/materials',
            query: { tab: 'mine' },
          },
          {
            id: 'materials-new',
            label: '新建素材',
            desc: '添加素材卡片',
            icon: Folder,
            path: '/chinese/materials/new',
          },
        ],
      },
    ],
  },
  {
    id: 'dictation',
    label: '默写',
    items: [
      {
        id: 'dictation-practice',
        label: '默写练习',
        desc: '默写与复习',
        icon: BookOpenCheck,
        path: '/chinese/dictation',
        children: [
          {
            id: 'dictation-home',
            label: '默写训练',
            desc: '选择篇目并开始默写',
            icon: BookOpenCheck,
            path: '/chinese/dictation',
          },
          {
            id: 'dictation-review',
            label: '本轮错题',
            desc: '查看本轮答错的题目',
            icon: BookOpenCheck,
            path: '/chinese/dictation/review',
          },
          {
            id: 'dictation-due',
            label: '到期复习',
            desc: '复习到期内容',
            icon: BookOpenCheck,
            path: '/chinese/dictation/due',
          },
        ],
      },
    ],
  },
  {
    id: 'saved-work',
    label: '已保存习作',
    items: [
      {
        id: 'essay-history',
        label: '习作库',
        desc: '查看历史作文',
        icon: Bookmark,
        path: '/chinese/composition/essay',
        query: { tab: 'history' },
      },
    ],
  },
  {
    id: 'coach',
    label: 'AI 助手',
    items: [
      {
        id: 'ai-coach',
        label: 'AI 辅导',
        desc: '智能写作助手',
        icon: Bot,
        path: '/chinese/coach',
      },
    ],
  },
]

export function findCurrentNavItem(path: string, query: Record<string, string>): NavItem | null {
  for (const group of chineseWorkspaceNav) {
    for (const item of group.items) {
      if (matchesNavItem(item, path, query)) {
        return item
      }

      if (item.children) {
        for (const child of item.children) {
          if (matchesNavItem(child, path, query)) {
            return child
          }
        }
      }
    }
  }

  return null
}

export function matchesNavItem(item: NavItem, path: string, query: Record<string, string>): boolean {
  if (item.path !== path) {
    return false
  }

  if (!item.query) {
    return true
  }

  return Object.entries(item.query).every(([key, value]) => query[key] === value)
}
