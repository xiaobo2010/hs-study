import { idbClear, idbDelete, idbGet, idbKeys, idbSet } from './idb'

export const CACHE_SCHEMA_VERSION = 2
export const DEFAULT_MAX_AGE_MS = 7 * 24 * 60 * 60 * 1000
export const MAX_ENTRIES_PER_SCOPE = 200

const MAX_CLOCK_SKEW_MS = 5 * 60 * 1000
const PRUNE_INTERVAL_MS = 30 * 1000

export interface LocalCacheEntry<T> {
  value: T
  storedAt: number
  version: number
  epoch?: number
}

export interface CacheScopeToken {
  scope: string
  generation: number
}

export type CacheScopeStatus = 'current' | 'promoted' | 'stale'

export interface LocalCacheReadOptions {
  maxAgeMs?: number
  now?: number
}

export interface LocalCachePruneOptions extends LocalCacheReadOptions {
  maxEntries?: number
}

let scope = 'anonymous'
let generation = 0
let promotionGeneration: number | null = null
const scopeEpochs = new Map<string, number>()
const pruneDue = new Map<string, number>()
const pendingWrites = new Set<PendingWrite>()
const clearingScopes = new Set<string>()
const CLEAR_ALL = '*'

interface PendingWrite {
  scope: string
  promise: Promise<void>
}

export function setCacheScope(next: string): void {
  const normalized = next || 'anonymous'
  if (normalized === scope) return
  const previousGeneration = generation
  const wasAnonymous = scope === 'anonymous'
  scope = normalized
  generation += 1
  promotionGeneration = wasAnonymous && normalized !== 'anonymous' ? previousGeneration : null
}

export function bumpCacheGeneration(): void {
  generation += 1
  promotionGeneration = null
  scopeEpochs.set(scope, cacheEpoch(scope) + 1)
}

export function cacheEpoch(scopeName: string): number {
  return scopeEpochs.get(scopeName) ?? 0
}

export function getCacheScope(): string {
  return scope
}

export function getCacheGeneration(): number {
  return generation
}

export function captureCacheScope(): CacheScopeToken {
  return { scope, generation }
}

export function isCacheScopeCurrent(token: CacheScopeToken): boolean {
  return token.scope === scope && token.generation === generation
}

export function isPendingAnonymousPromotion(token: CacheScopeToken): boolean {
  return token.scope === 'anonymous' && promotionGeneration === token.generation
}

export function cacheScopeStatus(token: CacheScopeToken): CacheScopeStatus {
  if (isCacheScopeCurrent(token)) return 'current'
  return isPendingAnonymousPromotion(token) ? 'promoted' : 'stale'
}

export function localCacheKeyFor(scopeName: string, path: string): string {
  return `${scopeName}::${path}`
}

export function localCacheKeyPrefix(scopeName: string): string {
  return `${scopeName}::`
}

export function localCacheKey(path: string): string {
  return localCacheKeyFor(scope, path)
}

export function isCacheEntryUsable<T>(
  entry: LocalCacheEntry<T> | undefined,
  now = Date.now(),
  maxAgeMs = DEFAULT_MAX_AGE_MS,
): entry is LocalCacheEntry<T> {
  if (!entry || typeof entry !== 'object') return false
  if (entry.version !== CACHE_SCHEMA_VERSION) return false
  const { storedAt } = entry
  if (typeof storedAt !== 'number' || !Number.isFinite(storedAt)) return false
  if (storedAt - now > MAX_CLOCK_SKEW_MS) return false
  return now - storedAt <= maxAgeMs
}

export async function readLocalCacheAt<T>(
  key: string,
  options: LocalCacheReadOptions = {},
): Promise<LocalCacheEntry<T> | undefined> {
  const entry = await idbGet<LocalCacheEntry<T>>(key)
  if (!isCacheEntryUsable(entry, options.now ?? Date.now(), options.maxAgeMs ?? DEFAULT_MAX_AGE_MS)) {
    if (entry !== undefined) await idbDelete(key)
    return undefined
  }
  if ((entry.epoch ?? 0) !== cacheEpoch(scopeOfKey(key))) {
    await idbDelete(key)
    return undefined
  }
  return entry
}

export async function readLocalCache<T>(
  path: string,
  options?: LocalCacheReadOptions,
): Promise<LocalCacheEntry<T> | undefined> {
  return readLocalCacheAt<T>(localCacheKey(path), options)
}

function scopeOfKey(key: string): string {
  const index = key.indexOf('::')
  return index === -1 ? '' : key.slice(0, index)
}

export async function writeLocalCacheAt<T>(
  key: string,
  value: T,
  token?: CacheScopeToken,
): Promise<void> {
  const scopeName = scopeOfKey(key)
  if (clearingScopes.has(CLEAR_ALL) || clearingScopes.has(scopeName)) return
  const entry: LocalCacheEntry<T> = {
    value,
    storedAt: Date.now(),
    version: CACHE_SCHEMA_VERSION,
    epoch: cacheEpoch(scopeName),
  }
  const write: PendingWrite = { scope: scopeName, promise: Promise.resolve() }
  write.promise = idbSet(key, entry, token ? () => cacheScopeStatus(token) === 'current' : undefined)
    .then(() => {
      schedulePrune(scopeName)
    })
    .catch(() => {})
  pendingWrites.add(write)
  void write.promise.finally(() => {
    pendingWrites.delete(write)
  })
  await write.promise
}

export async function writeLocalCache<T>(path: string, value: T): Promise<void> {
  await writeLocalCacheAt(localCacheKey(path), value)
}

export async function dropLocalCacheKey(key: string): Promise<void> {
  await idbDelete(key)
}

export async function dropLocalCache(path: string): Promise<void> {
  await dropLocalCacheKey(localCacheKey(path))
}

export async function dropCacheScope(scopeName: string): Promise<void> {
  const prefix = localCacheKeyPrefix(scopeName)
  clearingScopes.add(scopeName)
  try {
    await Promise.allSettled(
      [...pendingWrites].filter((write) => write.scope === scopeName).map((write) => write.promise),
    )
    const keys = await idbKeys()
    await Promise.all(keys.filter((key) => key.startsWith(prefix)).map((key) => idbDelete(key)))
  } finally {
    clearingScopes.delete(scopeName)
  }
}

export async function pruneCacheScope(
  scopeName: string,
  options: LocalCachePruneOptions = {},
): Promise<number> {
  const prefix = localCacheKeyPrefix(scopeName)
  const now = options.now ?? Date.now()
  const maxAgeMs = options.maxAgeMs ?? DEFAULT_MAX_AGE_MS
  const maxEntries = options.maxEntries ?? MAX_ENTRIES_PER_SCOPE
  const keys = (await idbKeys()).filter((key) => key.startsWith(prefix))
  const epoch = cacheEpoch(scopeName)
  const live: Array<{ key: string; storedAt: number }> = []
  let removed = 0
  for (const key of keys) {
    const entry = await idbGet<LocalCacheEntry<unknown>>(key)
    if (!isCacheEntryUsable(entry, now, maxAgeMs) || (entry.epoch ?? 0) !== epoch) {
      await idbDelete(key)
      removed += 1
      continue
    }
    live.push({ key, storedAt: entry.storedAt })
  }
  const excess = live.length - maxEntries
  if (excess > 0) {
    live.sort((a, b) => a.storedAt - b.storedAt)
    for (const { key } of live.slice(0, excess)) {
      await idbDelete(key)
      removed += 1
    }
  }
  return removed
}

function schedulePrune(scopeName: string): void {
  if (scopeName === '') return
  const now = Date.now()
  if ((pruneDue.get(scopeName) ?? 0) > now) return
  pruneDue.set(scopeName, now + PRUNE_INTERVAL_MS)
  void pruneCacheScope(scopeName).catch(() => {})
}

export async function clearLocalCache(): Promise<void> {
  clearingScopes.add(CLEAR_ALL)
  try {
    await Promise.allSettled([...pendingWrites].map((write) => write.promise))
    await idbClear()
  } finally {
    clearingScopes.delete(CLEAR_ALL)
  }
}
