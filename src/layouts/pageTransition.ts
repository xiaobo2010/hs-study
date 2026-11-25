import { ref } from 'vue'
import type { Router } from 'vue-router'

const RAPID_NAV_MS = 350
const SAME_ACTION_MS = 10

export const pageTransitionName = ref<'fade' | ''>('')

let lastNavAt = Number.NEGATIVE_INFINITY

export function installPageTransition(router: Router) {
  router.beforeEach((_to, from) => {
    if (from.matched.length === 0) return
    const now = performance.now()
    const gap = now - lastNavAt
    if (gap < SAME_ACTION_MS) return
    pageTransitionName.value = gap < RAPID_NAV_MS ? '' : 'fade'
    lastNavAt = now
  })
}
