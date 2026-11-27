import { ref } from 'vue'
import { createWritingMaterial } from '@/api/chinese'
import { saveWritingPractice } from '@/api/writingPractice'
import { useAuthStore } from '@/stores/auth'

export type SourceSaveTarget = 'library' | 'material'

export interface SourceSaveItem {
  title: string
  url: string
  content: string
  query: string
  provider?: string
  searchedAt?: string
  fetchedAt?: string
  requestId?: string
  truncated?: boolean
}

export const DEFAULT_MATERIAL_KIND = 'event'

type LibrarySaveInput = Parameters<typeof saveWritingPractice>[0]
type MaterialSaveInput = Parameters<typeof createWritingMaterial>[0]

interface LibraryAttempt {
  target: 'library'
  idempotencyKey: string
  payload: LibrarySaveInput
}

interface MaterialAttempt {
  target: 'material'
  idempotencyKey: string
  payload: MaterialSaveInput
}

type SaveAttempt = LibraryAttempt | MaterialAttempt

const savedKeys = ref<Set<string>>(new Set())
const inflight = new Map<string, Promise<void>>()
const attempts = new Map<string, SaveAttempt>()

function accountScope(): string {
  const auth = useAuthStore()
  return auth.user ? `user:${auth.user.id}` : 'anonymous'
}

function assertScope(scope: string): void {
  if (accountScope() !== scope) throw new Error('账号已切换')
}

function resolveKind(target: SourceSaveTarget, kind: string): string {
  return target === 'material' ? kind : 'collection'
}

function makeKey(scope: string, target: SourceSaveTarget, item: SourceSaveItem, kind: string): string {
  return JSON.stringify([scope, target, resolveKind(target, kind), item.url, item.title, item.content])
}

function canonical(scope: string, target: SourceSaveTarget, item: SourceSaveItem, kind: string): string {
  return JSON.stringify([
    scope,
    target,
    resolveKind(target, kind),
    item.title,
    item.url,
    item.content,
    item.query,
    item.provider ?? '',
    item.searchedAt ?? '',
    item.fetchedAt ?? '',
    item.requestId ?? '',
    String(item.truncated === true),
  ])
}

export function sourceSaveKey(target: SourceSaveTarget, item: SourceSaveItem, kind = DEFAULT_MATERIAL_KIND): string {
  return makeKey(accountScope(), target, item, kind)
}

export function isSourceSaved(target: SourceSaveTarget, item: SourceSaveItem, kind = DEFAULT_MATERIAL_KIND): boolean {
  return savedKeys.value.has(sourceSaveKey(target, item, kind))
}

async function fingerprint(input: string): Promise<string> {
  const subtle = globalThis.crypto?.subtle
  if (!subtle) throw new Error('当前环境不支持安全存储')
  const digest = await subtle.digest('SHA-256', new TextEncoder().encode(input))
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('')
}

function noteDate(item: SourceSaveItem): string | null {
  const at = item.fetchedAt || item.searchedAt || ''
  const parsed = at ? new Date(at) : null
  if (!parsed || Number.isNaN(parsed.getTime())) return null
  return parsed.toISOString().slice(0, 10)
}

function retrievalNote(item: SourceSaveItem): string {
  const date = noteDate(item)
  const head = `${date ? `检索于${date}` : '检索时间未记录'}·待核实`
  return item.truncated === true
    ? `${head}·内容已截断\n来源：${item.url}\n查询：${item.query}`
    : `${head}\n来源：${item.url}\n查询：${item.query}`
}

function buildLibraryPayload(item: SourceSaveItem): LibrarySaveInput {
  return {
    title: item.title.slice(0, 60),
    kind: 'collection',
    content: item.content,
    source: item.url,
    metadata: {
      provider: item.provider || 'tavily',
      sourceUrl: item.url,
      ...(item.searchedAt ? { searchedAt: item.searchedAt } : {}),
      ...(item.fetchedAt ? { fetchedAt: item.fetchedAt } : {}),
      verification: 'unverified',
      query: item.query,
      truncated: item.truncated === true,
      ...(item.requestId ? { requestId: item.requestId } : {}),
    },
  }
}

function buildMaterialPayload(item: SourceSaveItem, kind: string): MaterialSaveInput {
  return {
    kind,
    title: item.title.slice(0, 60),
    content: item.content,
    themes: [],
    angles: [],
    source: item.url,
    note: retrievalNote(item),
    origin: 'web',
  }
}

function buildAttempt(scope: string, target: SourceSaveTarget, item: SourceSaveItem, kind: string): Promise<SaveAttempt> {
  return fingerprint(canonical(scope, target, item, kind)).then((hash) => {
    const idempotencyKey = `web-src-${target}-${hash}`
    return target === 'library'
      ? { target: 'library', idempotencyKey, payload: buildLibraryPayload(item) }
      : { target: 'material', idempotencyKey, payload: buildMaterialPayload(item, kind) }
  })
}

function pruneMap(map: Map<string, unknown>): void {
  if (map.size <= 300) return
  for (const old of map.keys()) {
    map.delete(old)
    if (map.size <= 150) break
  }
}

async function performSave(scope: string, target: SourceSaveTarget, item: SourceSaveItem, kind: string, key: string): Promise<void> {
  let attempt = attempts.get(key)
  if (!attempt) {
    attempt = await buildAttempt(scope, target, item, kind)
    pruneMap(attempts)
    attempts.set(key, attempt)
  }
  assertScope(scope)
  if (attempt.target === 'library') {
    await saveWritingPractice(attempt.payload, { idempotencyKey: attempt.idempotencyKey })
  } else {
    await createWritingMaterial(attempt.payload, { idempotencyKey: attempt.idempotencyKey })
  }
  assertScope(scope)
  if (savedKeys.value.size > 600) savedKeys.value = new Set()
  savedKeys.value = new Set(savedKeys.value).add(key)
}

export function saveSource(target: SourceSaveTarget, item: SourceSaveItem, kind = DEFAULT_MATERIAL_KIND): Promise<void> {
  const scope = accountScope()
  const key = makeKey(scope, target, item, kind)
  if (savedKeys.value.has(key)) return Promise.resolve()
  const running = inflight.get(key)
  if (running) return running
  const task = performSave(scope, target, item, kind, key).finally(() => {
    inflight.delete(key)
  })
  inflight.set(key, task)
  return task
}
