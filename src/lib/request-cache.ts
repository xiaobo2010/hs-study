export function createRequestCache<T>({
  ttlMs,
  getScope,
  isCacheable,
}: {
  ttlMs: number
  getScope: () => string
  isCacheable: (value: T, scope: string) => boolean
}) {
  let cached: { scope: string; value: T; expiresAt: number } | undefined
  let pending: { scope: string; controller: AbortController; promise: Promise<T> } | undefined

  function peek(scope = getScope()): T | undefined {
    if (cached && cached.scope === scope && performance.now() < cached.expiresAt) {
      return cached.value
    }
    cached = undefined
    return undefined
  }

  function invalidate(): void {
    const previous = pending
    pending = undefined
    cached = undefined
    previous?.controller.abort()
  }

  function load(request: (signal: AbortSignal) => Promise<T>, force = false): Promise<T> {
    const scope = getScope()
    if (!force) {
      const value = peek(scope)
      if (value !== undefined) return Promise.resolve(value)
      if (pending?.scope === scope) return pending.promise
    }

    invalidate()
    const controller = new AbortController()
    const { signal } = controller
    function checkActive() {
      if (signal.aborted) throw new DOMException('Request superseded', 'AbortError')
    }
    const promise = Promise.resolve()
      .then(() => {
        checkActive()
        return request(signal)
      })
      .then((value) => {
        checkActive()
        if (scope === getScope() && isCacheable(value, scope)) {
          cached = { scope, value, expiresAt: performance.now() + ttlMs }
        }
        return value
      })
      .finally(() => {
        if (pending?.controller === controller) pending = undefined
      })

    pending = { scope, controller, promise }
    return promise
  }

  return { peek, load, invalidate }
}
