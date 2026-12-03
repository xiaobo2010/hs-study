import { nextTick, shallowRef } from 'vue'
import type { RouteLocationNormalized, Router } from 'vue-router'
import { isFlowStep } from '@/views/chinese/compositionFlow'
import { recapTaskFromQuery } from '@/views/chinese/recapTasks'
import { normalizeWenshuView } from '@/views/chinese/wenshuNav'
import './pageTransition.css'

export const pageLoading = shallowRef<'chinese' | 'default' | null>(null)

export function screenKey(route: RouteLocationNormalized): string {
  const { path, query } = route
  if (path === '/chinese/composition') {
    const view = normalizeWenshuView(query.w) ?? 'home'
    const detail = view === 'questions' ? query.question
      : view === 'essays' ? query.essay
        : view === 'passages' ? query.pass
          : view === 'recap' ? (recapTaskFromQuery(query) ?? 'home')
            : view === 'practice' ? (isFlowStep(query.step) ? query.step : 'topic')
              : ''
    return JSON.stringify([path, view, detail])
  }
  if (path === '/chinese/materials') return JSON.stringify([path, query.tab === 'mine', query.item, query.card])
  if (path === '/chinese/practices') return JSON.stringify([path, query.edit])
  if (path === '/chinese/coach') return JSON.stringify([path, query.from])
  if (path === '/math/mistakes') return JSON.stringify([path, query.review])
  if (path === '/math/variant') return JSON.stringify([path, query.variant])
  return path
}

export function installPageTransition(router: Router) {
  if (typeof document.startViewTransition !== 'function') {
    installSlideFallback(router)
    return
  }

  let active: ViewTransition | undefined
  let pending: {
    to: RouteLocationNormalized
    timer: number
    complete?: () => void
  } | undefined

  function slide(update: () => Promise<void>) {
    active?.skipTransition()
    const transition = document.startViewTransition(update)
    active = transition
    void transition.ready.catch(() => undefined)
    void transition.finished.catch(() => undefined).finally(() => {
      if (active === transition) active = undefined
    })
    return transition
  }

  function clear() {
    if (pending) {
      window.clearTimeout(pending.timer)
      pending.complete?.()
      pending = undefined
    }
    pageLoading.value = null
  }

  router.beforeEach((to, from) => {
    clear()
    if (!from.matched.length || screenKey(to) === screenKey(from) || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const timer = window.setTimeout(() => {
      const loading = to.meta.chineseWorkspace ? 'chinese' : 'default'
      slide(async () => {
        if (pending?.to !== to || pending.complete) return
        pageLoading.value = loading
        await nextTick()
      })
    }, 180)
    pending = { to, timer }
  })

  router.beforeResolve(async (to) => {
    const navigation = pending
    if (navigation?.to !== to) return
    window.clearTimeout(navigation.timer)
    if (pageLoading.value && active) await active.finished.catch(() => undefined)
    if (pending !== navigation) return

    // Capture the current page before Vue Router commits the next route.
    let allowNavigation!: () => void
    const ready = new Promise<void>((resolve) => { allowNavigation = resolve })
    const committed = new Promise<void>((resolve) => { navigation.complete = resolve })
    const transition = slide(async () => {
      allowNavigation()
      await committed
      await nextTick()
    })
    void transition.updateCallbackDone.catch(allowNavigation)
    await ready
  })

  router.afterEach((to) => {
    if (pending?.to === to) clear()
  })
  router.onError((_error, to) => {
    if (pending?.to === to) clear()
  })
}

function installSlideFallback(router: Router) {
  let animation: Animation | undefined
  let target: RouteLocationNormalized | undefined
  const surface = () => document.querySelector<HTMLElement>('[data-page-surface]')
    ?? document.querySelector<HTMLElement>('.study-route-content main')

  router.beforeResolve(async (to, from) => {
    animation?.cancel()
    target = undefined
    if (!from.matched.length || screenKey(to) === screenKey(from) || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
    target = to
    animation = surface()?.animate([
      { transform: 'translateX(0)', opacity: 1 },
      { transform: 'translateX(-2rem)', opacity: 0 },
    ], { duration: 150, easing: 'ease-in', fill: 'forwards' })
    await animation?.finished.catch(() => undefined)
  })

  router.afterEach(async (to, _from, failure) => {
    if (target !== to) return
    target = undefined
    animation?.cancel()
    if (failure) return
    await nextTick()
    if (router.currentRoute.value !== to) return
    animation = surface()?.animate([
      { transform: 'translateX(2rem)', opacity: 0 },
      { transform: 'translateX(0)', opacity: 1 },
    ], { duration: 230, easing: 'cubic-bezier(.23, 1, .32, 1)' })
  })

  router.onError((_error, to) => {
    if (target !== to) return
    target = undefined
    animation?.cancel()
  })
}
