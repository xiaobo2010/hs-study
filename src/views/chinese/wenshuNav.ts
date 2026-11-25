import type { Component } from 'vue'
import type { Router } from 'vue-router'
import {
  BookMarked,
  BookOpenText,
  Brain,
  FileText,
  Layers,
  ListTree,
  PenLine,
  Quote,
  ScanLine,
  Sparkles,
  Target,
  UserRound,
} from 'lucide-vue-next'

export type WenshuViewName =
  | 'home'
  | 'cognition'
  | 'essays'
  | 'passages'
  | 'cards'
  | 'questions'
  | 'practice'
  | 'langup'
  | 'rewrite'
  | 'parse'
  | 'mine'

export function goW(router: Router, name: WenshuViewName, extra: Record<string, string> = {}): void {
  void router.push({ path: '/chinese/composition', query: { w: name, ...extra } })
}

export function goMaterials(router: Router, card?: string): void {
  void router.push({ path: '/chinese/materials', query: card ? { card } : {} })
}

export interface WenshuDirItem {
  key: string
  title: string
  desc: string
  icon: Component
  path: string
  query?: Record<string, string>
}

export interface WenshuDirGroup {
  label: string
  items: WenshuDirItem[]
}

export const wenshuDirectory: WenshuDirGroup[] = [
  {
    label: '概览',
    items: [
      { key: 'home', title: '工作台首页', desc: '搜索、每日一言与书库概览', icon: BookOpenText, path: '/chinese/composition', query: { w: 'home' } },
    ],
  },
  {
    label: '阅读借鉴',
    items: [
      { key: 'cognition', title: '写作方法', desc: '审题、立意与写作要点', icon: Brain, path: '/chinese/composition', query: { w: 'cognition' } },
      { key: 'essays', title: '范文库', desc: '整篇精读，逐段看功能', icon: BookMarked, path: '/chinese/composition', query: { w: 'essays' } },
      { key: 'passages', title: '语段赏析', desc: '精彩语段的骨架与仿写', icon: Quote, path: '/chinese/composition', query: { w: 'passages' } },
    ],
  },
  {
    label: '积累取用',
    items: [
      { key: 'materials', title: '素材库', desc: '公开素材与个人素材', icon: Layers, path: '/chinese/materials' },
      { key: 'questions', title: '真题题库', desc: '真题、关键词与角度', icon: FileText, path: '/chinese/composition', query: { w: 'questions' } },
    ],
  },
  {
    label: '写作练习',
    items: [
      { key: 'practice', title: '主题练习', desc: '写分论点、配素材、成段', icon: Target, path: '/chinese/composition', query: { w: 'practice' } },
      { key: 'langup', title: '语言升格', desc: '记叙文的细节与表达', icon: Sparkles, path: '/chinese/composition', query: { w: 'langup' } },
      { key: 'rewrite', title: '片段修改', desc: '形式体检与改写', icon: PenLine, path: '/chinese/composition', query: { w: 'rewrite' } },
      { key: 'parse', title: '结构分析', desc: '拆解段落范式与形式要素', icon: ScanLine, path: '/chinese/composition', query: { w: 'parse' } },
      { key: 'mine', title: '我的练习', desc: '存稿、批注与收藏', icon: UserRound, path: '/library', query: { tab: 'practice' } },
    ],
  },
  {
    label: '批改工具',
    items: [
      { key: 'essay', title: '作文批改', desc: '全文批注与分项评价', icon: PenLine, path: '/chinese/composition/essay' },
      { key: 'outline', title: '写作大纲', desc: '提纲与评判框架', icon: ListTree, path: '/chinese/composition/outline' },
      { key: 'history', title: '习作库', desc: '历次习作与导出', icon: BookMarked, path: '/chinese/composition/essay', query: { tab: 'history' } },
    ],
  },
]

export function findWenshuDirItem(key: string): { group: string; item: WenshuDirItem } | null {
  for (const group of wenshuDirectory) {
    const item = group.items.find((it) => it.key === key)
    if (item) return { group: group.label, item }
  }
  return null
}
