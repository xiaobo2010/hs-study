export type AdminResource = 'library' | 'words' | 'knowledge-points'
export type VerificationStatus = 'pending' | 'verified' | 'failed'
export type JsonValue = null | boolean | number | string | JsonValue[] | JsonObject
export interface JsonObject { [key: string]: JsonValue }

export interface LibraryRow {
  id: number
  subject: string
  kind: string
  sourceType: string
  sourceKey: string | null
  stem: JsonObject | null
  difficulty: 1 | 2 | 3
  knowledgePointIds: number[]
  verificationStatus: VerificationStatus
  createdBy: number | null
  createdAt: string
  updatedAt: string
  version: number
}

export interface LibraryDetail extends LibraryRow {
  answer: JsonObject | null
  explanation: JsonObject | null
}

export interface WordDetail {
  id: number
  headword: string
  phonetic: string | null
  definitions: JsonObject[] | null
  example: JsonObject | null
  collocations: string[] | null
  confusions: (string | JsonObject)[] | null
  level: string | null
}

export interface KnowledgePointDetail {
  id: number
  code: string
  subject: string
  name: string
  description: string | null
  parentId: number | null
  parentCode: string | null
}

export interface ResourceRows {
  library: LibraryRow
  words: WordDetail
  'knowledge-points': KnowledgePointDetail
}

export interface ResourceDetails extends ResourceRows {
  library: LibraryDetail
}

export interface ResourcePatches {
  library: Partial<Pick<LibraryDetail, 'stem' | 'answer' | 'explanation' | 'difficulty' | 'knowledgePointIds' | 'verificationStatus'>> & {
    expectedVersion: number
  }
  words: Partial<Omit<WordDetail, 'id'>>
  'knowledge-points': Partial<Pick<KnowledgePointDetail, 'name' | 'description' | 'parentCode'>>
}

export interface ResourceFilters {
  library: { subject?: string; kind?: string; verification?: VerificationStatus; q?: string }
  words: { level?: string; q?: string }
  'knowledge-points': { subject?: string; q?: string }
}

export interface CursorParams {
  cursor?: string
  limit?: number
}

export interface ImportIssue {
  index?: number | null
  itemId?: number | null
  code: string
  fields?: string[]
  message?: string
}

export interface ImportResult {
  created: number
  updated: number
  skipped: number
  errors: ImportIssue[]
}

export interface AuditLog {
  id: number
  actorUserId: number | null
  actorUsername: string | null
  actorRole: string | null
  action: string
  targetType: string
  targetId: string | null
  before: JsonValue
  after: JsonValue
  requestId: string | null
  createdAt: string
}

export interface AuditFilters {
  actorId?: number
  action?: string
  targetType?: string
  targetId?: string
  from?: string
  to?: string
}
