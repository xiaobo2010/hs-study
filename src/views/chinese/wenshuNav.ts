import type { Component } from 'vue'
import type { LocationQuery, LocationQueryRaw, Router } from 'vue-router'
import {
  BookMarked,
  BookOpenText,
  FileText,
  Quote,
  ScanLine,
  Sparkles,
  Target,
  UserRound,
} from 'lucide-vue-next'

export type WenshuViewName =
  | 'home'
  | 'essays'
  | 'passages'
  | 'cards'
  | 'questions'
  | 'practice'
  | 'langup'
  | 'recap'
  | 'mine'

export type WenshuViewAlias = WenshuViewName | 'rewrite' | 'parse'

export const WENSHU_VIEWS: readonly WenshuViewName[] = [
  'home',
  'essays',
  'passages',
  'cards',
  'questions',
  'practice',
  'langup',
  'recap',
  'mine',
]

const LEGACY_VIEWS: Record<string, WenshuViewName> = {
  rewrite: 'recap',
  parse: 'recap',
}

export function normalizeWenshuView(value: unknown): WenshuViewName | null {
  if (typeof value !== 'string' || !value) return null
  const legacy = LEGACY_VIEWS[value]
  if (legacy) return legacy
  return (WENSHU_VIEWS as readonly string[]).includes(value) ? (value as WenshuViewName) : null
}

export function goW(router: Router, name: WenshuViewAlias, extra: Record<string, string> = {}): void {
  void router.push({ path: '/chinese/composition', query: { w: normalizeWenshuView(name) ?? name, ...extra } })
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
      { key: 'essays', title: '范文库', desc: '整篇精读，逐段看功能', icon: BookMarked, path: '/chinese/composition', query: { w: 'essays' } },
      { key: 'passages', title: '语段赏析', desc: '精彩语段的骨架与仿写', icon: Quote, path: '/chinese/composition', query: { w: 'passages' } },
    ],
  },
  {
    label: '积累取用',
    items: [
      { key: 'questions', title: '真题题库', desc: '真题、关键词与角度', icon: FileText, path: '/chinese/composition', query: { w: 'questions' } },
    ],
  },
  {
    label: '写作练习',
    items: [
      { key: 'practice', title: '作文写作', desc: '审题、提纲、写作与评改', icon: Target, path: '/chinese/composition', query: { w: 'practice' } },
      { key: 'langup', title: '语言升格', desc: '议论文的观点与论证表达', icon: Sparkles, path: '/chinese/composition', query: { w: 'langup' } },
      { key: 'recap', title: '写作复盘', desc: '结构与语言的 AI 体检和改写', icon: ScanLine, path: '/chinese/composition', query: { w: 'recap' } },
      { key: 'mine', title: '我的练习', desc: '存稿、批注与收藏', icon: UserRound, path: '/library', query: { tab: 'practice' } },
    ],
  },
  {
    label: '习作',
    items: [
      { key: 'history', title: '习作库', desc: '历次习作与导出', icon: BookMarked, path: '/chinese/composition/essay', query: { tab: 'history' } },
    ],
  },
]

export function outlineStepRedirect(to: { query: LocationQuery }): { path: string; query: LocationQueryRaw } {
  return { path: '/chinese/composition', query: { ...to.query, w: 'practice', step: 'outline' } }
}

export function essayFlowRedirect(to: { query: LocationQuery }): { path: string; query: LocationQueryRaw } {
  return { path: '/chinese/composition', query: { ...to.query, w: 'practice' } }
}

export function findWenshuDirItem(key: string): { group: string; item: WenshuDirItem } | null {
  for (const group of wenshuDirectory) {
    const item = group.items.find((it) => it.key === key)
    if (item) return { group: group.label, item }
  }
  return null
}
