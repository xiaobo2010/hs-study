import { loadRouteLocation, type Router, type RouteRecordNormalized } from 'vue-router'

const intentEvents = ['pointerover', 'focusin', 'pointerdown'] as const
const idleRoutes = ['chinese-composition', 'math-daily', 'math-solve', 'math-diagnose', 'english-words', 'profile'] as const
const preloadableLoaders = new WeakSet<object>()

export function preloadableRoute<T>(load: () => Promise<T>) {
  let pending: Promise<T> | undefined
  const loader = () => (pending ??= load().catch((error: unknown) => {
    pending = undefined
    throw error
  }))
  preloadableLoaders.add(loader)
  return loader
}

function canPreload() {
  const { connection, onLine } = navigator as Navigator & {
    connection?: { saveData?: boolean; effectiveType?: string; downlink?: number }
  }
  return onLine && !connection?.saveData && !/^(?:slow-2g|2g|3g)$/.test(connection?.effectiveType ?? '')
    && !(connection?.downlink !== undefined && connection.downlink < 1.5)
}

export function installRoutePreload(router: Router) {
  const loading = new WeakSet<RouteRecordNormalized>()
  let disposed = false
  let cancelIdle: (() => void) | undefined

  function preload(route: ReturnType<Router['resolve']>) {
    if (!canPreload() || route.matched.some((record) => record.redirect || record.meta.requiresOwner)) return
    const page = route.matched[route.matched.length - 1]
    const component = page?.components?.default
    if (!page || typeof component !== 'function' || !preloadableLoaders.has(component) || loading.has(page)) return

    loading.add(page)
    return loadRouteLocation(route)
      .catch(() => undefined)
      .finally(() => loading.delete(page))
  }

  function onIntent(event: Event) {
    if (!canPreload() || event.defaultPrevented || !(event.target instanceof Element)) return
    const link = event.target.closest('a[href]')
    if (!(link instanceof HTMLAnchorElement) || link.hasAttribute('download') || (link.target && link.target.toLowerCase() !== '_self')) return

    if (event.type === 'pointerover' || event.type === 'pointerdown') {
      const pointer = event as PointerEvent
      if (pointer.metaKey || pointer.ctrlKey || pointer.shiftKey || pointer.altKey) return
      if (event.type === 'pointerover') {
        if (pointer.pointerType === 'touch' || (pointer.relatedTarget instanceof Node && link.contains(pointer.relatedTarget))) return
      } else if (pointer.button !== 0 || pointer.isPrimary === false) return
    }

    let url: URL
    try {
      url = new URL(link.href)
    } catch {
      return
    }
    if (url.origin !== location.origin || url.protocol !== location.protocol) return

    const base = router.options.history.base
    const { pathname } = url
    if (base && pathname !== base && !pathname.startsWith(`${base}/`)) return
    const path = pathname.slice(base.length) || '/'
    void preload(router.resolve(`${path}${url.search}${url.hash}`))
  }

  for (const event of intentEvents) document.addEventListener(event, onIntent, { passive: true })

  void router.isReady().then(() => {
    let next = 0
    const schedule = () => {
      if (disposed || !canPreload() || next >= idleRoutes.length) return
      const warm = async () => {
        if (disposed || !canPreload() || document.visibilityState !== 'visible') return
        const name = idleRoutes[next++]!
        if (router.hasRoute(name)) await preload(router.resolve({ name }))
        schedule()
      }
      if (typeof window.requestIdleCallback === 'function') {
        const id = window.requestIdleCallback(warm)
        cancelIdle = () => window.cancelIdleCallback(id)
      } else {
        const id = window.setTimeout(warm, 1800)
        cancelIdle = () => window.clearTimeout(id)
      }
    }
    schedule()
  }).catch(() => undefined)

  return () => {
    disposed = true
    cancelIdle?.()
    for (const event of intentEvents) document.removeEventListener(event, onIntent)
  }
}
