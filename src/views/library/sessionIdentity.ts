import { useAuthStore } from '@/stores/auth'

let resolvedKey: string | null = null

export function sessionKey(): string {
  const auth = useAuthStore() as { user: { id: string | number } | null; loaded: boolean }
  const raw = auth.user ? `user:${auth.user.id}` : 'anonymous'
  if (resolvedKey === null && auth.loaded && auth.user) resolvedKey = raw
  return raw
}

export function sameSession(owner: string): boolean {
  const now = sessionKey()
  if (owner === now) return true
  return owner === 'anonymous' && resolvedKey !== null && now === resolvedKey
}
