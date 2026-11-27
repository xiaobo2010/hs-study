import { delay, requestJson } from './client'
import { useMock } from '@/lib/mode'
import { memoryQuotaFacts } from '@/lib/memoryQuota'

const MEMORIES_PATH = '/api/v1/memories'

export type MemoryKind = 'personal' | 'writing_material' | 'math_note'
export type MemorySubject = 'chinese' | 'math' | 'english'
export type MemoryStatus = 'pending' | 'active' | 'failed'

export interface MemoryGraphNode {
  id: number
  title: string
  kind: MemoryKind
  subject: MemorySubject | null
  status: MemoryStatus
  updatedAt: string
  indexed: boolean
}

export interface MemoryGraphEdge {
  source: number
  target: number
  similarity: number
}

export interface MemoryGraph {
  nodes: MemoryGraphNode[]
  edges: MemoryGraphEdge[]
  total: number
  truncated: boolean
  embeddingModel: string
  minSimilarity: number
}

export interface MemoryItem {
  id: number
  kind: MemoryKind
  subject: MemorySubject | null
  title: string
  content: string
  metadata: Record<string, unknown> | null
  sourceType: string | null
  sourceId: string | null
  status: MemoryStatus
  contentHash: string | null
  latestRevision: number
  activeRevision: number | null
  embeddingModel: string | null
  lastErrorCode: string | null
  createdAt: string
  updatedAt: string
}

export interface MemoryDetail extends MemoryItem {
  chunkCount: number
}

export interface MemoryListQuery {
  kind?: MemoryKind | null
  subject?: MemorySubject | null
  limit?: number
  cursor?: string | null
}

export interface MemoryListPage {
  items: MemoryItem[]
  nextCursor: string | null
}

export interface MemoryQuota {
  plan: string
  used: number
  limit: number | null
  remaining: number | null
  canCreate: boolean
}

export interface MemoryGraphQuery {
  kind?: MemoryKind | null
  subject?: MemorySubject | null
  limit?: number
  minSimilarity?: number
  neighbors?: number
}

export interface MemoryCreateInput {
  kind: 'personal'
  title: string
  content: string
  subject?: MemorySubject | null
}

export interface MemoryUpdateInput {
  title?: string
  content?: string
}

export interface MemoryRetryAccepted {
  jobId: number
  status: MemoryStatus
  memoryId: number
}

export function fetchMemoryGraph(params: MemoryGraphQuery = {}): Promise<MemoryGraph> {
  if (useMock) return mockGraph(params)
  const search = new URLSearchParams()
  if (params.kind) search.set('kind', params.kind)
  if (params.subject) search.set('subject', params.subject)
  search.set('limit', String(params.limit ?? 120))
  search.set('minSimilarity', String(params.minSimilarity ?? 0.65))
  search.set('neighbors', String(params.neighbors ?? 3))
  return requestJson<MemoryGraph>(`${MEMORIES_PATH}/graph?${search.toString()}`)
}

export function fetchMemories(params: MemoryListQuery = {}): Promise<MemoryListPage> {
  if (useMock) return mockList(params)
  const search = new URLSearchParams()
  if (params.kind) search.set('kind', params.kind)
  if (params.subject) search.set('subject', params.subject)
  search.set('limit', String(params.limit ?? 50))
  if (params.cursor) search.set('cursor', params.cursor)
  const limit = Math.min(Math.max(params.limit ?? 50, 1), 100)
  return requestJson<MemoryItem[]>(`${MEMORIES_PATH}?${search.toString()}`).then((raw) => {
    const items = Array.isArray(raw) ? raw : []
    const last = items.length ? items[items.length - 1] : null
    return {
      items,
      nextCursor: items.length === limit && last ? String(last.id) : null,
    }
  })
}

export function fetchMemory(id: number): Promise<MemoryDetail> {
  if (useMock) return mockDetail(id)
  return requestJson<MemoryDetail>(`${MEMORIES_PATH}/${id}`)
}

export function fetchMemoryQuota(): Promise<MemoryQuota> {
  if (useMock) return mockQuota()
  return requestJson<MemoryQuota>(`${MEMORIES_PATH}/quota`)
}

export function createMemory(input: MemoryCreateInput): Promise<MemoryItem> {
  if (useMock) return mockCreate(input)
  return requestJson<MemoryItem>(MEMORIES_PATH, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export function updateMemory(id: number, input: MemoryUpdateInput): Promise<MemoryItem> {
  if (useMock) return mockUpdate(id, input)
  return requestJson<MemoryItem>(`${MEMORIES_PATH}/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export function deleteMemory(id: number): Promise<void> {
  if (useMock) return mockDelete(id)
  return requestJson<void>(`${MEMORIES_PATH}/${id}`, { method: 'DELETE' })
}

export function retryMemory(id: number): Promise<MemoryRetryAccepted> {
  if (useMock) return mockRetry(id)
  return requestJson<MemoryRetryAccepted>(`${MEMORIES_PATH}/${id}/retry`, { method: 'POST' })
}

const MOCK_EMBEDDING_MODEL = 'BAAI/bge-m3'

const mockItems: MemoryDetail[] = [
  {
    id: 1,
    kind: 'math_note',
    subject: 'math',
    title: '二面角要先找垂线',
    content: '求二面角时经常找不到垂线。优先用空间向量法：建系、求两个半平面的法向量，再用法向量夹角回推二面角，注意钝角锐角的判断。',
    metadata: null,
    sourceType: 'math_mistake',
    sourceId: '42',
    status: 'active',
    contentHash: 'a1',
    latestRevision: 1,
    activeRevision: 1,
    embeddingModel: MOCK_EMBEDDING_MODEL,
    lastErrorCode: null,
    createdAt: '2026-11-02T09:20:00Z',
    updatedAt: '2026-11-02T09:20:00Z',
    chunkCount: 1,
  },
  {
    id: 2,
    kind: 'math_note',
    subject: 'math',
    title: '空间向量法建系习惯',
    content: '立体几何建系优先选三条两两垂直的棱作轴，长方体直接用顶点。法向量用方程组解，别硬凑。',
    metadata: null,
    sourceType: 'math_mistake',
    sourceId: '57',
    status: 'active',
    contentHash: 'a2',
    latestRevision: 1,
    activeRevision: 1,
    embeddingModel: MOCK_EMBEDDING_MODEL,
    lastErrorCode: null,
    createdAt: '2026-11-05T14:00:00Z',
    updatedAt: '2026-11-05T14:00:00Z',
    chunkCount: 1,
  },
  {
    id: 3,
    kind: 'personal',
    subject: null,
    title: '作文素材偏好',
    content: '写议论文喜欢用历史人物素材，苏轼、王阳明这类经历曲折的人物最好用。推荐素材时优先这一类。',
    metadata: null,
    sourceType: null,
    sourceId: null,
    status: 'active',
    contentHash: 'a3',
    latestRevision: 2,
    activeRevision: 2,
    embeddingModel: MOCK_EMBEDDING_MODEL,
    lastErrorCode: null,
    createdAt: '2026-10-20T11:30:00Z',
    updatedAt: '2026-11-10T08:45:00Z',
    chunkCount: 2,
  },
  {
    id: 4,
    kind: 'writing_material',
    subject: 'chinese',
    title: '苏轼被贬后的三篇文',
    content: '《记承天寺夜游》《定风波》《赤壁赋》可以放在一起用，同一个人在低谷里的三种写法：自适、旷达、超脱。',
    metadata: null,
    sourceType: 'material',
    sourceId: '11',
    status: 'active',
    contentHash: 'a4',
    latestRevision: 1,
    activeRevision: 1,
    embeddingModel: MOCK_EMBEDDING_MODEL,
    lastErrorCode: null,
    createdAt: '2026-10-28T16:10:00Z',
    updatedAt: '2026-10-28T16:10:00Z',
    chunkCount: 1,
  },
  {
    id: 5,
    kind: 'personal',
    subject: 'english',
    title: '英语读后续写的开头套路',
    content: '开头别重复原文最后一句，用环境或动作切入更好衔接。练过三次，效果稳定。',
    metadata: null,
    sourceType: null,
    sourceId: null,
    status: 'active',
    contentHash: 'a5',
    latestRevision: 1,
    activeRevision: 1,
    embeddingModel: MOCK_EMBEDDING_MODEL,
    lastErrorCode: null,
    createdAt: '2026-11-12T19:05:00Z',
    updatedAt: '2026-11-12T19:05:00Z',
    chunkCount: 1,
  },
  {
    id: 6,
    kind: 'personal',
    subject: 'chinese',
    title: '文言文断句的两个标志',
    content: '先找虚词和对称句式，再看人名地名。断完通读一遍，别只盯标志词。',
    metadata: null,
    sourceType: null,
    sourceId: null,
    status: 'pending',
    contentHash: 'a6',
    latestRevision: 1,
    activeRevision: null,
    embeddingModel: null,
    lastErrorCode: null,
    createdAt: '2026-11-24T21:00:00Z',
    updatedAt: '2026-11-24T21:00:00Z',
    chunkCount: 0,
  },
  {
    id: 7,
    kind: 'math_note',
    subject: 'math',
    title: '概率题的条件概率陷阱',
    content: '看到「已知」先确认是不是条件概率，别把 P(AB) 和 P(A|B) 混着算。补一句：画树状图能避免大部分这类错。',
    metadata: null,
    sourceType: null,
    sourceId: null,
    status: 'failed',
    contentHash: 'a7',
    latestRevision: 2,
    activeRevision: 1,
    embeddingModel: MOCK_EMBEDDING_MODEL,
    lastErrorCode: 'embedding_timeout',
    createdAt: '2026-11-23T10:12:00Z',
    updatedAt: '2026-11-23T10:15:00Z',
    chunkCount: 1,
  },
]

const mockEdges: MemoryGraphEdge[] = [
  { source: 1, target: 2, similarity: 0.91 },
  { source: 1, target: 7, similarity: 0.72 },
  { source: 3, target: 4, similarity: 0.88 },
  { source: 3, target: 5, similarity: 0.66 },
  { source: 2, target: 7, similarity: 0.7 },
]

let mockSeq = 100

function mockNow(): string {
  return new Date().toISOString()
}

function mockNode(item: MemoryDetail): MemoryGraphNode {
  return {
    id: item.id,
    title: item.title,
    kind: item.kind,
    subject: item.subject,
    status: item.status,
    updatedAt: item.updatedAt,
    indexed: item.activeRevision !== null && item.embeddingModel !== null,
  }
}

async function mockGraph(params: MemoryGraphQuery): Promise<MemoryGraph> {
  await delay()
  const minSimilarity = params.minSimilarity ?? 0.65
  const limit = params.limit ?? 120
  const filtered = mockItems
    .filter((item) => (params.kind ? item.kind === params.kind : true))
    .filter((item) => (params.subject ? item.subject === params.subject : true))
    .sort((a, b) => (a.updatedAt < b.updatedAt ? 1 : -1))
  const visible = filtered.slice(0, limit)
  const ids = new Set(visible.map((item) => item.id))
  const edges = mockEdges.filter(
    (edge) => edge.similarity >= minSimilarity && ids.has(edge.source) && ids.has(edge.target),
  )
  return {
    nodes: visible.map(mockNode),
    edges,
    total: filtered.length,
    truncated: filtered.length > visible.length,
    embeddingModel: MOCK_EMBEDDING_MODEL,
    minSimilarity,
  }
}

async function mockList(params: MemoryListQuery): Promise<MemoryListPage> {
  await delay()
  const limit = Math.min(Math.max(params.limit ?? 50, 1), 100)
  const after = params.cursor ? Number(params.cursor) : 0
  const rows = mockItems
    .filter((item) => (params.kind ? item.kind === params.kind : true))
    .filter((item) => (params.subject ? item.subject === params.subject : true))
    .filter((item) => item.id > (Number.isFinite(after) ? after : 0))
    .sort((a, b) => a.id - b.id)
    .slice(0, limit)
    .map((item) => ({ ...item }))
  const last = rows.length ? rows[rows.length - 1] : null
  return {
    items: rows,
    nextCursor: rows.length === limit && last ? String(last.id) : null,
  }
}

async function mockDetail(id: number): Promise<MemoryDetail> {
  await delay()
  const item = mockItems.find((entry) => entry.id === id)
  if (!item) throw new Error('记忆不存在或已删除。')
  return { ...item }
}

async function mockQuota(): Promise<MemoryQuota> {
  await delay()
  const { mockSponsorStatus } = await import('../mock/sponsor')
  const status = await mockSponsorStatus()
  return memoryQuotaFacts(status.effectivePlan, mockItems.length)
}

async function mockCreate(input: MemoryCreateInput): Promise<MemoryDetail> {
  await delay()
  const now = mockNow()
  const item: MemoryDetail = {
    id: ++mockSeq,
    kind: input.kind,
    subject: input.subject ?? null,
    title: input.title,
    content: input.content,
    metadata: null,
    sourceType: null,
    sourceId: null,
    status: 'pending',
    contentHash: `mock-${mockSeq}`,
    latestRevision: 1,
    activeRevision: null,
    embeddingModel: null,
    lastErrorCode: null,
    createdAt: now,
    updatedAt: now,
    chunkCount: 0,
  }
  mockItems.unshift(item)
  return { ...item }
}

async function mockUpdate(id: number, input: MemoryUpdateInput): Promise<MemoryDetail> {
  await delay()
  const item = mockItems.find((entry) => entry.id === id)
  if (!item) throw new Error('记忆不存在或已删除。')
  if (input.title !== undefined) item.title = input.title
  if (input.content !== undefined && input.content !== item.content) {
    item.content = input.content
    item.latestRevision += 1
    item.status = 'pending'
  }
  item.updatedAt = mockNow()
  return { ...item }
}

async function mockDelete(id: number): Promise<void> {
  await delay()
  const index = mockItems.findIndex((entry) => entry.id === id)
  if (index < 0) throw new Error('记忆不存在或已删除。')
  mockItems.splice(index, 1)
  for (let i = mockEdges.length - 1; i >= 0; i--) {
    const edge = mockEdges[i]
    if (edge.source === id || edge.target === id) mockEdges.splice(i, 1)
  }
}

async function mockRetry(id: number): Promise<MemoryRetryAccepted> {
  await delay()
  const item = mockItems.find((entry) => entry.id === id)
  if (!item) throw new Error('记忆不存在或已删除。')
  item.status = 'pending'
  item.updatedAt = mockNow()
  return { jobId: ++mockSeq, status: item.status, memoryId: item.id }
}
