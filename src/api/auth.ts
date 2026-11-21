/// <reference types="vite/client" />
import { ApiError, requestJson } from './client'
import { invalidateTodayBundle } from './today'
import { useMock } from '@/lib/mode'
import type { SessionUser } from '@/types/admin'

export const authentikAccountUrl = import.meta.env.VITE_AUTHENTIK_ACCOUNT_URL?.trim() || '/outpost.goauthentik.io/'
export const authentikLogoutUrl = '/outpost.goauthentik.io/sign_out?next=/'

export async function logoutSession(): Promise<void> {
  if (!useMock) await requestJson('/api/v1/auth/logout', { method: 'POST' })
  invalidateTodayBundle()
}

interface SessionResponseBody {
  user?: {
    id?: unknown
    username?: unknown
    name?: unknown
    email?: unknown
    authentikUid?: unknown
    role?: unknown
  }
  groups?: unknown
}

function toSessionUser(body: SessionResponseBody): SessionUser | null {
  const raw = body.user
  if (raw === null || typeof raw !== 'object') return null
  if (typeof raw.id !== 'number') return null
  const role = raw.role === 'owner' ? 'owner' : 'student'
  const username =
    typeof raw.username === 'string' && raw.username !== ''
      ? raw.username
      : typeof raw.name === 'string' && raw.name !== ''
        ? raw.name
        : typeof raw.authentikUid === 'string' && raw.authentikUid !== ''
          ? raw.authentikUid
          : `user-${raw.id}`
  const name = typeof raw.name === 'string' && raw.name !== '' ? raw.name : username
  const email = typeof raw.email === 'string' && raw.email !== '' ? raw.email : undefined
  const groups = Array.isArray(body.groups) ? body.groups.filter((g): g is string => typeof g === 'string') : []
  return { id: raw.id, username, name, email, role, groups }
}

export async function fetchSession(): Promise<SessionUser | null> {
  if (useMock) {
    const { fetchMockSession } = await import('../mock/admin')
    return fetchMockSession()
  }
  try {
    const body = await requestJson<SessionResponseBody>('/api/v1/auth/session')
    return toSessionUser(body)
  } catch (err) {
    if (err instanceof ApiError && (err.status === 401 || err.status === 403)) return null
    throw err
  }
}
