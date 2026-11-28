import type { SessionUser } from '@/types/admin'

export interface SessionLifecycleDeps {
  fetchSession: () => Promise<SessionUser | null>
  currentUser: () => SessionUser | null
  setLoading: (loading: boolean) => void
  setLoaded: (loaded: boolean) => void
  applySession: (next: SessionUser | null, previous: SessionUser | null) => void | Promise<void>
}

export class SessionLifecycle {
  private pending: Promise<void> | null = null
  private loaded = false
  private epoch = 0

  constructor(private readonly deps: SessionLifecycleDeps) {}

  get inflight(): Promise<void> | null {
    return this.pending
  }

  load(force = false): Promise<void> {
    if (this.pending !== null && !force) return this.pending
    if (this.loaded && !force) return Promise.resolve()

    const epoch = this.epoch
    const previous = this.pending
    const tail = (previous === null ? Promise.resolve() : previous.catch(() => {}))
      .then(() => this.runOnce(epoch))
    this.pending = tail
    void tail.then(
      () => this.settle(tail),
      () => this.settle(tail),
    )
    return tail
  }

  invalidate(): void {
    this.epoch += 1
    this.loaded = false
    this.pending = null
    this.deps.setLoaded(false)
    this.deps.setLoading(false)
  }

  private settle(tail: Promise<void>): void {
    if (this.pending === tail) this.pending = null
  }

  private async runOnce(epoch: number): Promise<void> {
    if (epoch !== this.epoch) return
    const previous = this.deps.currentUser()
    this.deps.setLoading(true)
    let next: SessionUser | null
    try {
      next = await this.deps.fetchSession()
    } finally {
      if (epoch === this.epoch) this.deps.setLoading(false)
    }
    if (epoch !== this.epoch) return
    this.loaded = true
    this.deps.setLoaded(true)
    await this.deps.applySession(next, previous)
  }
}

export interface LogoutFinalizeDeps {
  logoutRemote: () => Promise<void>
  invalidate: () => void
  pending: () => Promise<void> | null
  cleanup: () => void | Promise<void>
  navigate: () => void
  remoteTimeoutMs?: number
}

export const DEFAULT_LOGOUT_TIMEOUT_MS = 4000

export function settleWithin(promise: Promise<void>, timeoutMs: number): Promise<void> {
  return new Promise((resolve) => {
    let settled = false
    let timer: ReturnType<typeof setTimeout> | null = null
    const finish = (): void => {
      if (settled) return
      settled = true
      if (timer !== null) clearTimeout(timer)
      resolve()
    }
    timer = setTimeout(finish, Number.isFinite(timeoutMs) ? Math.max(0, timeoutMs) : 0)
    promise.then(finish, finish)
  })
}

export async function finalizeLogout(deps: LogoutFinalizeDeps): Promise<void> {
  const pending = deps.pending()
  deps.invalidate()
  void pending?.catch(() => {})
  await settleWithin(deps.logoutRemote(), deps.remoteTimeoutMs ?? DEFAULT_LOGOUT_TIMEOUT_MS)
  try {
    await deps.cleanup()
  } finally {
    deps.navigate()
  }
}
