import type { Router } from 'vue-router'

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
