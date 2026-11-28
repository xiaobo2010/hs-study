export interface BackupConversation {
  id: string
  title?: unknown
  context?: unknown
  createdAt?: unknown
  updatedAt?: unknown
  messages?: unknown[]
}

export interface CoachBackup {
  conversations: BackupConversation[]
  activeId: string | null
  owner: string | null
}

export interface ImportedConversation {
  id: string
  hash: string
}

export interface OwnerImportRecord {
  ids: string[]
  hashes: Record<string, string>
  fingerprint: string
}

export interface ImportLedger {
  version: 2
  owners: Record<string, OwnerImportRecord>
}

export interface BackupImportResult {
  imported: number
  failed: number
  remaining: number
  ledger: ImportLedger
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function emptyBackup(): CoachBackup {
  return { conversations: [], activeId: null, owner: null }
}

function normalizeConversation(raw: unknown): BackupConversation | null {
  if (!isRecord(raw)) return null
  const id = typeof raw.id === 'string' ? raw.id : ''
  if (id === '') return null
  return { ...raw, id }
}

export function readBackup(raw: string | null): CoachBackup {
  if (raw === null) return emptyBackup()
  try {
    const parsed: unknown = JSON.parse(raw)
    if (!isRecord(parsed)) return emptyBackup()
    const seen = new Set<string>()
    const conversations: BackupConversation[] = []
    if (Array.isArray(parsed.conversations)) {
      for (const item of parsed.conversations) {
        const conversation = normalizeConversation(item)
        if (conversation === null || seen.has(conversation.id)) continue
        seen.add(conversation.id)
        conversations.push(conversation)
      }
    }
    const requestedActive = typeof parsed.activeId === 'string' ? parsed.activeId : null
    const activeId =
      requestedActive !== null && seen.has(requestedActive)
        ? requestedActive
        : conversations.length > 0
          ? conversations[0].id
          : null
    const owner = typeof parsed.owner === 'string' && parsed.owner !== '' ? parsed.owner : null
    return { conversations, activeId, owner }
  } catch {
    return emptyBackup()
  }
}

export function writeBackupPayload(
  payload: { conversations: unknown[]; activeId: string | null },
  owner: string,
): string {
  return JSON.stringify({
    conversations: payload.conversations,
    activeId: payload.activeId,
    owner,
  })
}

function hashParts(parts: string[]): string {
  let h1 = 2166136261
  let h2 = 0x9e3779b9
  for (const part of parts) {
    for (let i = 0; i < part.length; i++) {
      const code = part.charCodeAt(i)
      h1 = Math.imul(h1 ^ code, 16777619)
      h2 = Math.imul(h2 ^ code, 2246822519)
    }
    h1 = Math.imul(h1 ^ 0x1f, 16777619)
    h2 = Math.imul(h2 ^ 0x1f, 2246822519)
  }
  return `${(h1 >>> 0).toString(36)}-${(h2 >>> 0).toString(36)}`
}

export function conversationContentHash(conversation: BackupConversation): string {
  const parts: string[] = []
  if (typeof conversation.title === 'string') parts.push(`t:${conversation.title}`)
  if (Array.isArray(conversation.messages)) {
    for (const message of conversation.messages) {
      if (!isRecord(message)) continue
      const role = typeof message.role === 'string' ? message.role : ''
      const content = typeof message.content === 'string' ? message.content : ''
      parts.push(`m:${role}:${content}`)
    }
  }
  return hashParts(parts)
}

export function backupFingerprint(conversations: BackupConversation[]): string {
  const seen = new Set<string>()
  const parts: string[] = []
  for (const conversation of conversations) {
    if (seen.has(conversation.id)) continue
    seen.add(conversation.id)
    parts.push(`${conversation.id}\u001f${conversationContentHash(conversation)}`)
  }
  parts.sort()
  return hashParts(parts)
}

export function isBackupOwnedBy(backup: CoachBackup, currentOwner: string): boolean | null {
  if (backup.owner === null) return null
  return backup.owner === currentOwner
}

function normalizeIds(raw: unknown): string[] {
  if (!Array.isArray(raw)) return []
  const ids: string[] = []
  const seen = new Set<string>()
  for (const item of raw) {
    if (typeof item !== 'string' || item === '' || seen.has(item)) continue
    seen.add(item)
    ids.push(item)
  }
  return ids
}

function normalizeHashes(raw: unknown): Record<string, string> {
  const hashes: Record<string, string> = {}
  if (!isRecord(raw)) return hashes
  for (const [id, hash] of Object.entries(raw)) {
    if (id === '' || typeof hash !== 'string' || hash === '') continue
    hashes[id] = hash
  }
  return hashes
}

function normalizeOwnerRecord(raw: unknown): OwnerImportRecord | null {
  if (!isRecord(raw)) return null
  return {
    ids: normalizeIds(raw.ids),
    hashes: normalizeHashes(raw.hashes),
    fingerprint: typeof raw.fingerprint === 'string' ? raw.fingerprint : '',
  }
}

export function readImportLedger(raw: string | null): ImportLedger | null {
  if (raw === null) return null
  try {
    const parsed: unknown = JSON.parse(raw)
    if (!isRecord(parsed)) return null

    if (parsed.version === 2 && isRecord(parsed.owners)) {
      const owners: Record<string, OwnerImportRecord> = {}
      for (const [owner, value] of Object.entries(parsed.owners)) {
        const record = normalizeOwnerRecord(value)
        if (owner === '' || record === null) continue
        owners[owner] = record
      }
      return { version: 2, owners }
    }

    if (!Array.isArray(parsed.ids) || typeof parsed.fingerprint !== 'string') return null
    const owner = typeof parsed.owner === 'string' && parsed.owner !== '' ? parsed.owner : 'anonymous'
    return {
      version: 2,
      owners: {
        [owner]: {
          ids: normalizeIds(parsed.ids),
          hashes: {},
          fingerprint: parsed.fingerprint,
        },
      },
    }
  } catch {
    return null
  }
}

function ownerRecordOf(ledger: ImportLedger | null, owner: string): OwnerImportRecord | null {
  if (ledger === null) return null
  return ledger.owners[owner] ?? null
}

function uniqueIds(conversations: BackupConversation[]): string[] {
  const ids: string[] = []
  const seen = new Set<string>()
  for (const conversation of conversations) {
    if (seen.has(conversation.id)) continue
    seen.add(conversation.id)
    ids.push(conversation.id)
  }
  return ids
}

export function pendingImportIds(
  backup: CoachBackup,
  currentOwner: string,
  ledger: ImportLedger | null,
): string[] {
  const record = ownerRecordOf(ledger, currentOwner)
  const imported = new Set(record?.ids ?? [])
  return uniqueIds(backup.conversations).filter((id) => !imported.has(id))
}

export function pendingImportCount(
  backup: CoachBackup,
  currentOwner: string,
  ledger: ImportLedger | null,
): number {
  return pendingImportIds(backup, currentOwner, ledger).length
}

export function changedImportIds(
  backup: CoachBackup,
  currentOwner: string,
  ledger: ImportLedger | null,
): string[] {
  const record = ownerRecordOf(ledger, currentOwner)
  if (record === null) return []
  if (record.fingerprint !== '' && record.fingerprint === backupFingerprint(backup.conversations)) return []
  const imported = new Set(record.ids)
  return backup.conversations
    .filter((conversation) => imported.has(conversation.id))
    .filter((conversation) => {
      const hash = record.hashes[conversation.id]
      return hash !== undefined && hash !== conversationContentHash(conversation)
    })
    .map((conversation) => conversation.id)
}

function ownerRecordFingerprint(ids: string[], hashes: Record<string, string>): string {
  return hashParts(ids.map((id) => `${id}\u001f${hashes[id] ?? ''}`).sort())
}

export function nextLedger(
  ledger: ImportLedger | null,
  owner: string,
  imported: ImportedConversation[],
): ImportLedger {
  const owners: Record<string, OwnerImportRecord> = {}
  if (ledger !== null) {
    for (const [key, record] of Object.entries(ledger.owners)) {
      owners[key] = { ids: [...record.ids], hashes: { ...record.hashes }, fingerprint: record.fingerprint }
    }
  }
  const current = owners[owner] ?? { ids: [], hashes: {}, fingerprint: '' }
  const ids = [...current.ids]
  const hashes = { ...current.hashes }
  for (const item of imported) {
    if (item.id === '') continue
    if (!ids.includes(item.id)) ids.push(item.id)
    hashes[item.id] = item.hash
  }
  owners[owner] = { ids, hashes, fingerprint: ownerRecordFingerprint(ids, hashes) }
  return { version: 2, owners }
}

export interface BackupImportOptions {
  backup: CoachBackup
  owner: string
  ledger: ImportLedger | null
  importOne: (conversation: BackupConversation) => Promise<void>
  saveLedger: (ledger: ImportLedger) => void
  isFatal?: (error: unknown) => boolean
}

export async function importBackupConversations(options: BackupImportOptions): Promise<BackupImportResult> {
  const { backup, owner, importOne, saveLedger, isFatal } = options
  const importedIds = new Set(ownerRecordOf(options.ledger, owner)?.ids ?? [])
  let ledger = nextLedger(options.ledger, owner, [])
  let imported = 0
  let failed = 0

  for (const conversation of backup.conversations) {
    if (importedIds.has(conversation.id)) continue
    try {
      await importOne(conversation)
      importedIds.add(conversation.id)
      imported += 1
      ledger = nextLedger(ledger, owner, [
        { id: conversation.id, hash: conversationContentHash(conversation) },
      ])
      saveLedger(ledger)
    } catch (error) {
      failed += 1
      if (isFatal?.(error) === true) break
    }
  }

  return {
    imported,
    failed,
    remaining: pendingImportCount(backup, owner, ledger),
    ledger,
  }
}
