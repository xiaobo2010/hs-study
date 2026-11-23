import { idbClear, idbDelete, idbGet, idbSet } from './idb'

export interface LocalCacheEntry<T> {
  value: T
  storedAt: number
}

let scope = 'anonymous'

export function setCacheScope(next: string): void {
  scope = next || 'anonymous'
}

export function getCacheScope(): string {
  return scope
}

export function localCacheKey(path: string): string {
  return `${scope}::${path}`
}

export async function readLocalCache<T>(path: string): Promise<LocalCacheEntry<T> | undefined> {
  const entry = await idbGet<LocalCacheEntry<T>>(localCacheKey(path))
  if (!entry || typeof entry.storedAt !== 'number') return undefined
  return entry
}

export async function writeLocalCache<T>(path: string, value: T): Promise<void> {
  await idbSet(localCacheKey(path), { value, storedAt: Date.now() } satisfies LocalCacheEntry<T>)
}

export async function clearLocalCache(): Promise<void> {
  await idbClear()
}

export async function dropLocalCache(path: string): Promise<void> {
  await idbDelete(localCacheKey(path))
}
