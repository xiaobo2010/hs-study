import type { Component } from 'vue'
import type { RouteLocationNormalizedLoaded } from 'vue-router'
import { normalizeWenshuView, wenshuDirectory } from '../views/chinese/wenshuNav'

export interface CompositionRailItem {
  key: string
  title: string
  icon: Component
  to: string
}

export interface CompositionRailGroup {
  label: string
  items: CompositionRailItem[]
}

export function compositionActiveKey(route: RouteLocationNormalizedLoaded): string {
  const raw = typeof route.query.w === 'string' ? route.query.w : ''
  if (route.path === '/chinese/composition') return normalizeWenshuView(raw) ?? (raw ? '' : 'home')
  if (route.path === '/chinese/composition/essay') return route.query.tab === 'history' ? 'history' : 'essay'
  if (route.path === '/chinese/materials' || route.path === '/chinese/materials/new') return 'materials'
  if (route.path === '/library' && route.query.tab === 'practice') return 'mine'
  return ''
}

export const compositionRailGroups: CompositionRailGroup[] = wenshuDirectory.map((group) => ({
  label: group.label,
  items: group.items.map((item) => ({
    key: item.key,
    title: item.title,
    icon: item.icon,
    to: item.query ? `${item.path}?${new URLSearchParams(item.query).toString()}` : item.path,
  })),
}))
