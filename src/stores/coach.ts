import { defineStore } from 'pinia'
import { ApiError } from '@/api/client'
import {
  clearCoachSessionMessages,
  createCoachSession,
  deleteCoachSession,
  fetchCoachSession,
  fetchCoachSessions,
  parseCoachArtifacts,
  streamCoachChat,
  streamCoachSessionChat,
} from '@/api/coach'
import { useMock } from '@/lib/mode'
import { isAbortError } from '@/lib/sse'
import { pickConversationByContext } from './coachContextMatch'
import {
  importBackupConversations,
  isBackupOwnedBy,
  pendingImportCount,
  readBackup,
  readImportLedger,
  writeBackupPayload,
  type BackupConversation,
  type ImportLedger,
} from './coachBackup'
import {
  captureCoachIntent,
  coachIntentRequestFields,
  COACH_RETRY_NOT_LATEST,
  COACH_RETRY_UNAVAILABLE,
  isIntentForAccount,
  type CoachIntentSnapshot,
} from './coachIntent'
import { useAuthStore } from '@/stores/auth'
import { subjectNames } from 'xiaobo-ui'
import type {
  CoachArtifact,
  CoachChatMessage,
  CoachContext,
  CoachConversation,
  CoachMessage,
  CoachMessageStatus,
  CoachSessionDetail,
  CoachSessionSummary,
  CoachContextRefKind,
  CoachToolEvent,
} from '../types/coach'

export type { CoachContext, CoachConversation, CoachMessage, CoachMessageStatus, CoachToolEvent } from '../types/coach'

function sanitizeToolEvents(raw: unknown): CoachToolEvent[] {
  if (!Array.isArray(raw)) return []
  return raw.slice(0, 12).flatMap((item): CoachToolEvent[] => {
    if (!isRecord(item) || typeof item.id !== 'string' || typeof item.name !== 'string'
      || typeof item.description !== 'string' || typeof item.summary !== 'string'
      || (item.status !== 'running' && item.status !== 'success' && item.status !== 'error')
      || typeof item.round !== 'number' || !Number.isSafeInteger(item.round) || item.round < 1) return []
    return [{
      id: item.id.slice(0, 80),
      round: item.round,
      name: item.name.slice(0, 80),
      description: item.description.slice(0, 300),
      summary: item.summary.slice(0, 500),
      status: item.status,
      ...(typeof item.code === 'string' ? { code: item.code.slice(0, 120) } : {}),
      ...(typeof item.durationMs === 'number' && Number.isFinite(item.durationMs)
        ? { durationMs: Math.max(0, Math.round(item.durationMs)) } : {}),
    }]
  })
}

const STORAGE_KEY = 'hs-study-coach'
const IMPORT_DISMISS_KEY = 'hs-study-coach-import-dismissed'
const IMPORT_LEDGER_KEY = 'hs-study-coach-imported'
const MEMORY_PREF_KEY = 'hs-study-coach-memory'
const CONTROLS_PREF_KEY = 'hs-study-coach-controls'
const DEFAULT_TITLE = '新的对话'
const MAX_CONVERSATIONS = 30
const MAX_MESSAGES = 60
const PERSIST_MESSAGES = 40
const MAX_API_HISTORY = 12
const MAX_API_CHARS = 4000
const MAX_CONTEXT_CONTENT = 2000

const SYSTEM_PROMPT = [
  '你是一名面向高中生的学习教练，擅长用苏格拉底式提问引导学生自己得出答案。',
  '要求：',
  '1. 默认不直接给出完整答案，每次回复只推进一步。',
  '2. 回复结尾附一个具体、可回答的问题，让学生继续思考。',
  '3. 学生答错时，先定位错在哪一步，再给更小的提示。',
  '4. 学生明确要求答案、或连续多步仍无法推进时，才给完整解析并总结方法。',
  '5. 使用中文，语气简洁、鼓励，不堆砌客套话。',
].join('\n')

const SUBJECT_KEYS = ['brand', 'chinese', 'math', 'english'] as const

interface StreamHandle {
  controller: AbortController
  messageId: string
  buffer: string
  rafId: number | null
  epoch: number
}

interface PrefillDraft {
  conversationId: string
  text: string
}

const activeStreams = new Map<string, StreamHandle>()
const intentSnapshots = new Map<string, CoachIntentSnapshot>()
let accountEpoch = 0
let sessionsPending: Promise<void> | null = null
let sessionsPendingEpoch = -1
const hydratePending = new Map<string, { epoch: number; promise: Promise<void> }>()

function nowISO(): string {
  return new Date().toISOString()
}

function uid(prefix: string): string {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`
}

function coachOwnerKey(): string {
  try {
    const auth = useAuthStore() as { user: { id: string | number } | null }
    return auth.user ? `user:${auth.user.id}` : 'anonymous'
  } catch {
    return 'unknown'
  }
}

function intentMessageKey(conversationId: string, messageId: string): string {
  return `${conversationId}:${messageId}`
}

function clearConversationIntents(conversationId: string): void {
  const prefix = `${conversationId}:`
  for (const key of [...intentSnapshots.keys()]) {
    if (key.startsWith(prefix)) intentSnapshots.delete(key)
  }
}

function failureText(err: unknown): string {
  if (err instanceof ApiError) return err.code !== '' ? err.code : `http_${err.status}`
  if (err instanceof Error && err.message !== '') return err.message
  return 'unknown'
}

function scheduleFrame(cb: () => void): number {
  if (typeof requestAnimationFrame === 'function') return requestAnimationFrame(cb)
  return setTimeout(cb, 16) as unknown as number
}

function cancelFrame(id: number | null): void {
  if (id === null) return
  if (typeof cancelAnimationFrame === 'function') cancelAnimationFrame(id)
  else clearTimeout(id)
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null
}

function sanitizeMessage(raw: unknown): CoachMessage | null {
  if (!isRecord(raw)) return null
  const id = typeof raw.id === 'string' ? raw.id : ''
  const role = raw.role === 'assistant' ? 'assistant' : raw.role === 'user' ? 'user' : null
  if (id === '' || role === null) return null
  const content = typeof raw.content === 'string' ? raw.content : ''
  let status: CoachMessageStatus
  if (raw.status === 'pending' || raw.status === 'streaming') {
    status = 'aborted'
  } else if (raw.status === 'done' || raw.status === 'error' || raw.status === 'aborted') {
    status = raw.status
  } else {
    status = 'done'
  }
  const message: CoachMessage = {
    id,
    role,
    content,
    status,
    createdAt: typeof raw.createdAt === 'string' ? raw.createdAt : nowISO(),
  }
  if (typeof raw.errorCode === 'string' && raw.errorCode !== '') message.errorCode = raw.errorCode
  if (typeof raw.requestId === 'string' && raw.requestId !== '') message.requestId = raw.requestId
  if (status === 'error' && message.errorCode === undefined) message.errorCode = 'unknown'
  if (role === 'assistant') {
    const artifacts = parseCoachArtifacts(raw.artifacts)
    if (artifacts.length) message.artifacts = artifacts
    const toolEvents = sanitizeToolEvents(raw.toolEvents)
    if (toolEvents.length) message.toolEvents = toolEvents
    if (raw.progressPhase === 'analysis') message.progressPhase = 'analysis'
  }
  return message
}

function sanitizeContext(raw: unknown): CoachContext | null {
  if (!isRecord(raw)) return null
  const subject = SUBJECT_KEYS.find((key) => key === raw.subject)
  if (subject === undefined || typeof raw.title !== 'string' || raw.title === '') return null
  const context: CoachContext = { subject, title: raw.title }
  if (typeof raw.source === 'string' && raw.source !== '') context.source = raw.source
  if (typeof raw.content === 'string' && raw.content !== '') context.content = raw.content
  const ref = raw.ref
  if (isRecord(ref) && (ref.kind === 'composition_work' || ref.kind === 'word' || ref.kind === 'problem')
    && typeof ref.id === 'number' && Number.isSafeInteger(ref.id) && ref.id > 0) {
    context.ref = { kind: ref.kind, id: ref.id }
  }
  return context
}

function sanitizeConversation(raw: unknown): CoachConversation | null {
  if (!isRecord(raw)) return null
  const id = typeof raw.id === 'string' ? raw.id : ''
  if (id === '') return null
  const messages = Array.isArray(raw.messages)
    ? raw.messages
        .map(sanitizeMessage)
        .filter((m): m is CoachMessage => m !== null)
        .slice(-MAX_MESSAGES)
    : []
  return {
    id,
    title: typeof raw.title === 'string' && raw.title !== '' ? raw.title : '新的对话',
    context: sanitizeContext(raw.context),
    messages,
    createdAt: typeof raw.createdAt === 'string' ? raw.createdAt : nowISO(),
    updatedAt: typeof raw.updatedAt === 'string' ? raw.updatedAt : nowISO(),
  }
}

function readStorage(key: string): string | null {
  try {
    return typeof localStorage === 'undefined' ? null : localStorage.getItem(key)
  } catch {
    return null
  }
}

interface LoadedBackup {
  conversations: CoachConversation[]
  activeId: string | null
  owner: string | null
}

function loadPersisted(): LoadedBackup {
  const backup = readBackup(readStorage(STORAGE_KEY))
  const conversations = backup.conversations
    .map(sanitizeConversation)
    .filter((c): c is CoachConversation => c !== null)
    .slice(0, MAX_CONVERSATIONS)
  const activeId =
    backup.activeId !== null && conversations.some((c) => c.id === backup.activeId)
      ? backup.activeId
      : conversations.length > 0
        ? conversations[0].id
        : null
  return { conversations, activeId, owner: backup.owner }
}

function readStoredLedger(): ImportLedger | null {
  return readImportLedger(readStorage(IMPORT_LEDGER_KEY))
}

function writeStoredLedger(ledger: ImportLedger): void {
  try {
    localStorage.setItem(IMPORT_LEDGER_KEY, JSON.stringify(ledger))
  } catch {
  }
}

function detectLocalImport(): number | null {
  if (useMock) return null
  try {
    if (localStorage.getItem(IMPORT_DISMISS_KEY) === '1') return null
    return pendingImportCount(loadPersisted(), coachOwnerKey(), readStoredLedger()) || null
  } catch {
    return null
  }
}

function loadMemoryPreference(): boolean {
  if (useMock) return true
  try {
    return localStorage.getItem(MEMORY_PREF_KEY) !== '0'
  } catch {
    return true
  }
}

interface ControlsPreference {
  model: string
  reasoningEnabled: boolean
  reasoningEffort: string
  useSearch: boolean
}

function loadControlsPreference(): ControlsPreference {
  const fallback: ControlsPreference = { model: '', reasoningEnabled: false, reasoningEffort: '', useSearch: true }
  try {
    const raw = typeof localStorage === 'undefined' ? null : localStorage.getItem(CONTROLS_PREF_KEY)
    if (raw === null) return fallback
    const parsed: unknown = JSON.parse(raw)
    if (!isRecord(parsed)) return fallback
    return {
      model: typeof parsed.model === 'string' ? parsed.model : '',
      reasoningEnabled: parsed.reasoningEnabled === true,
      reasoningEffort: typeof parsed.reasoningEffort === 'string' ? parsed.reasoningEffort : '',
      useSearch: parsed.useSearch !== false,
    }
  } catch {
    return fallback
  }
}

function statusFromMeta(meta: Record<string, unknown> | null): CoachMessageStatus {
  if (meta?.aborted === true) return 'aborted'
  if (typeof meta?.errorCode === 'string' && meta.errorCode !== '') return 'error'
  return 'done'
}

function mapSummary(summary: CoachSessionSummary, context: CoachContext | null): CoachConversation {
  const summaryContext = sanitizeContext(summary.context)
  const last = summary.lastMessage
  const messages: CoachMessage[] = last
    ? [
        {
          id: `preview-${summary.id}`,
          role: last.role === 'assistant' ? 'assistant' : 'user',
          content: last.content,
          status: 'done',
          createdAt: summary.updatedAt,
        },
      ]
    : []
  return {
    id: String(summary.id),
    title: summary.title,
    context: context ?? summaryContext,
    messages,
    createdAt: summary.createdAt,
    updatedAt: summary.updatedAt,
    loaded: false,
  }
}

function mapDetail(detail: CoachSessionDetail, context: CoachContext | null): CoachConversation {
  if (!context) {
    for (const message of [...detail.messages].reverse()) {
      if (message.role !== 'user') continue
      const pageContext = sanitizeContext(message.meta?.pageContext)
      const rawRef = message.meta?.contextRef
      const refKind = rawRef !== null && typeof rawRef === 'object' && 'kind' in rawRef
        ? rawRef.kind
        : undefined
      const validRefKind: CoachContextRefKind | null = refKind === 'composition_work' || refKind === 'word' || refKind === 'problem'
        ? refKind
        : null
      const restored = pageContext && isRecord(rawRef) && validRefKind !== null
        && typeof rawRef.id === 'number' && Number.isSafeInteger(rawRef.id) && rawRef.id > 0
        ? { ...pageContext, ref: { kind: validRefKind, id: rawRef.id } }
        : pageContext
      if (restored) {
        context = restored
        break
      }
    }
  }
  const messages: CoachMessage[] = []
  for (const m of detail.messages) {
    const artifacts = m.role === 'assistant' ? parseCoachArtifacts(m.meta?.artifacts) : []
    if (m.role === 'assistant' && m.content === '' && artifacts.length === 0) continue
    const message: CoachMessage = {
      id: String(m.id),
      role: m.role,
      content: m.content,
      status: statusFromMeta(m.meta),
      createdAt: m.createdAt,
      serverId: m.id,
      ...(artifacts.length ? { artifacts } : {}),
    }
    const meta = m.meta
    const toolEvents = sanitizeToolEvents(meta?.toolEvents)
    if (toolEvents.length) message.toolEvents = toolEvents
    if (meta !== null && typeof meta.errorCode === 'string' && meta.errorCode !== '') {
      message.errorCode = meta.errorCode
    }
    if (meta !== null && typeof meta.requestId === 'string' && meta.requestId !== '') {
      message.requestId = meta.requestId
    }
    if (meta !== null && meta.memoryUsed === true) {
      message.memoryCount = typeof meta.memoryCount === 'number' ? meta.memoryCount : 0
    }
    if (message.status === 'error' && message.errorCode === undefined) message.errorCode = 'unknown'
    messages.push(message)
  }
  return {
    id: String(detail.id),
    title: detail.title,
    context,
    messages,
    createdAt: detail.createdAt,
    updatedAt: detail.updatedAt,
    loaded: true,
  }
}

function importMessages(conversation: BackupConversation): { role: 'user' | 'assistant'; content: string }[] {
  if (!Array.isArray(conversation.messages)) return []
  const messages: { role: 'user' | 'assistant'; content: string }[] = []
  for (const raw of conversation.messages) {
    if (!isRecord(raw)) continue
    const role = raw.role === 'assistant' ? 'assistant' : raw.role === 'user' ? 'user' : null
    if (role === null || typeof raw.content !== 'string' || raw.content.trim() === '') continue
    messages.push({ role, content: raw.content.slice(0, MAX_API_CHARS) })
  }
  return messages
}

function buildSystemMessage(context: CoachContext | null | undefined): CoachChatMessage {
  if (!context) return { role: 'system', content: SYSTEM_PROMPT }
  const lines = [SYSTEM_PROMPT, '', '当前学习情境：']
  lines.push(`学科：${subjectNames[context.subject]}`)
  lines.push(`主题：${context.title}`)
  if (context.source) lines.push(`来源：${context.source}`)
  if (context.content) {
    lines.push('内容：')
    lines.push(context.content.slice(0, MAX_CONTEXT_CONTENT))
  }
  return { role: 'system', content: lines.join('\n') }
}

export const useCoachStore = defineStore('coach', {
  state: () => {
    const controls = loadControlsPreference()
    if (useMock) {
      const persisted = loadPersisted()
      return {
        conversations: persisted.conversations,
        activeId: persisted.activeId,
        drawerOpen: false,
        drawerRequestId: 0,
        prefillDraft: null as PrefillDraft | null,
        sessionsLoaded: true,
        sessionsLoading: false,
        sessionsError: null as string | null,
        hydrateErrors: {} as Record<string, string>,
        importOffer: null as number | null,
        importing: false,
        memoryEnabled: true,
        model: controls.model,
        reasoningEnabled: controls.reasoningEnabled,
        reasoningEffort: controls.reasoningEffort,
        useSearch: controls.useSearch,
        libraryItemIds: [] as string[],
        prepareSeq: 0,
      }
    }
    return {
      conversations: [] as CoachConversation[],
      activeId: null as string | null,
      drawerOpen: false,
      drawerRequestId: 0,
      prefillDraft: null as PrefillDraft | null,
      sessionsLoaded: false,
      sessionsLoading: false,
      sessionsError: null as string | null,
      hydrateErrors: {} as Record<string, string>,
      importOffer: detectLocalImport(),
      importing: false,
      memoryEnabled: loadMemoryPreference(),
      model: controls.model,
      reasoningEnabled: controls.reasoningEnabled,
      reasoningEffort: controls.reasoningEffort,
      useSearch: controls.useSearch,
      libraryItemIds: [] as string[],
      prepareSeq: 0,
    }
  },
  getters: {
    activeConversation(state): CoachConversation | null {
      return state.conversations.find((c) => c.id === state.activeId) ?? null
    },
    activePrefillDraft(): PrefillDraft | null {
      const draft = this.prefillDraft
      return this.drawerOpen && draft?.conversationId === this.activeConversation?.id ? draft : null
    },
    isActiveBusy(): boolean {
      const active = this.activeConversation
      if (active === null) return false
      return active.messages.some((m) => m.status === 'pending' || m.status === 'streaming')
    },
  },
  actions: {
    persist(): void {
      if (!useMock) return
      try {
        localStorage.setItem(
          STORAGE_KEY,
          writeBackupPayload(
            {
              conversations: this.conversations.slice(0, MAX_CONVERSATIONS).map((c) => ({
                ...c,
                context: c.context === null ? null : { ...c.context },
                messages: c.messages.slice(-PERSIST_MESSAGES),
              })),
              activeId: this.activeId,
            },
            coachOwnerKey(),
          ),
        )
      } catch {
      }
    },

    hasLocalBackup(): boolean {
      try {
        return localStorage.getItem(STORAGE_KEY) !== null
      } catch {
        return false
      }
    },

    localBackupOwnership(): 'current' | 'other' | 'unknown' {
      const owned = isBackupOwnedBy(loadPersisted(), coachOwnerKey())
      if (owned === null) return 'unknown'
      return owned ? 'current' : 'other'
    },

    clearLocalBackup(): void {
      try {
        localStorage.removeItem(STORAGE_KEY)
        localStorage.removeItem(IMPORT_LEDGER_KEY)
      } catch {
      }
    },

    dismissImportOffer(): void {
      this.importOffer = null
      try {
        localStorage.setItem(IMPORT_DISMISS_KEY, '1')
      } catch {
      }
    },

    setMemoryEnabled(enabled: boolean): void {
      this.memoryEnabled = enabled
      if (useMock) return
      try {
        localStorage.setItem(MEMORY_PREF_KEY, enabled ? '1' : '0')
      } catch {
      }
    },

    persistControls(): void {
      try {
        localStorage.setItem(CONTROLS_PREF_KEY, JSON.stringify({
          model: this.model,
          reasoningEnabled: this.reasoningEnabled,
          reasoningEffort: this.reasoningEffort,
          useSearch: this.useSearch,
        }))
      } catch {
      }
    },

    setModel(value: string): void {
      this.model = value
      this.persistControls()
    },

    setReasoningEnabled(value: boolean): void {
      this.reasoningEnabled = value
      this.persistControls()
    },

    setReasoningEffort(value: string): void {
      this.reasoningEffort = value
      this.persistControls()
    },

    setUseSearch(value: boolean): void {
      this.useSearch = value
      this.persistControls()
    },

    setLibraryItemIds(value: string[]): void {
      this.libraryItemIds = [...new Set(value.filter((id) => typeof id === 'string' && id !== ''))]
    },

    resetAccountScoped(): void {
      for (const id of [...activeStreams.keys()]) {
        activeStreams.get(id)?.controller.abort()
      }
      activeStreams.clear()
      accountEpoch += 1
      intentSnapshots.clear()
      sessionsPending = null
      sessionsPendingEpoch = -1
      hydratePending.clear()
      this.$reset()
    },

    async importLocalConversations(): Promise<number> {
      if (useMock || this.importOffer === null || this.importing) return 0
      this.importing = true
      const epoch = accountEpoch
      const accountChanged = new Error('coach_account_changed')
      try {
        const backup = loadPersisted()
        const owner = coachOwnerKey()
        const result = await importBackupConversations({
          backup: { ...backup, conversations: backup.conversations.slice(0, MAX_CONVERSATIONS) },
          owner,
          ledger: readStoredLedger(),
          importOne: async (conversation) => {
            if (epoch !== accountEpoch) throw accountChanged
            const detail = await createCoachSession({
              title:
                typeof conversation.title === 'string' && conversation.title !== ''
                  ? conversation.title
                  : DEFAULT_TITLE,
              messages: importMessages(conversation),
            })
            if (epoch !== accountEpoch) throw accountChanged
            this.conversations.unshift(mapDetail(detail, sanitizeContext(conversation.context)))
          },
          saveLedger: (ledger) => {
            if (epoch === accountEpoch) writeStoredLedger(ledger)
          },
          isFatal: (err) =>
            err === accountChanged || (err instanceof ApiError && err.status >= 500),
        })
        if (epoch === accountEpoch) {
          const remaining = pendingImportCount(loadPersisted(), coachOwnerKey(), readStoredLedger())
          this.importOffer = remaining > 0 ? remaining : null
        }
        return result.imported
      } finally {
        if (epoch === accountEpoch) this.importing = false
      }
    },

    ensureLoaded(): Promise<void> {
      if (useMock || this.sessionsLoaded || this.isActiveBusy) return Promise.resolve()
      if (sessionsPending !== null && sessionsPendingEpoch === accountEpoch) return sessionsPending
      const epoch = accountEpoch
      const run = this.loadSessions(epoch)
      sessionsPending = run
      sessionsPendingEpoch = epoch
      void run.then(
        () => this.settleSessions(run),
        () => this.settleSessions(run),
      )
      return run
    },

    settleSessions(run: Promise<void>): void {
      if (sessionsPending !== run) return
      sessionsPending = null
      sessionsPendingEpoch = -1
    },

    async loadSessions(epoch: number): Promise<void> {
      this.sessionsLoading = true
      this.sessionsError = null
      try {
        const summaries = await fetchCoachSessions({ limit: 100 })
        if (epoch !== accountEpoch) return
        const byId = new Map(this.conversations.map((c) => [c.id, c]))
        this.conversations = summaries.map((summary) => {
          const current = byId.get(String(summary.id))
          if (current !== undefined && current.loaded) {
            return { ...current, title: summary.title, updatedAt: summary.updatedAt }
          }
          return mapSummary(summary, current?.context ?? null)
        })
        if (this.activeId === null || !this.conversations.some((c) => c.id === this.activeId)) {
          this.activeId = this.conversations.length > 0 ? this.conversations[0].id : null
        }
        this.sessionsLoaded = true
      } catch (err) {
        if (epoch !== accountEpoch) return
        this.sessionsError = failureText(err)
      } finally {
        if (epoch === accountEpoch) this.sessionsLoading = false
      }
    },

    retrySessions(): Promise<void> {
      if (useMock) return Promise.resolve()
      this.sessionsError = null
      return this.ensureLoaded()
    },

    hydrateConversation(id: string): Promise<void> {
      if (useMock) return Promise.resolve()
      const conversation = this.conversations.find((c) => c.id === id)
      if (conversation === undefined || conversation.loaded) return Promise.resolve()
      const existing = hydratePending.get(id)
      if (existing !== undefined && existing.epoch === accountEpoch) return existing.promise
      const epoch = accountEpoch
      const run = this.loadConversation(id, epoch)
      hydratePending.set(id, { epoch, promise: run })
      void run.then(
        () => this.settleHydrate(id, run),
        () => this.settleHydrate(id, run),
      )
      return run
    },

    settleHydrate(id: string, run: Promise<void>): void {
      if (hydratePending.get(id)?.promise !== run) return
      hydratePending.delete(id)
    },

    async loadConversation(id: string, epoch: number): Promise<void> {
      delete this.hydrateErrors[id]
      try {
        const detail = await fetchCoachSession(id)
        if (epoch !== accountEpoch) return
        const index = this.conversations.findIndex((c) => c.id === id)
        if (index < 0 || this.conversations[index].loaded) return
        this.conversations[index] = mapDetail(detail, this.conversations[index].context)
        delete this.hydrateErrors[id]
      } catch (err) {
        if (epoch !== accountEpoch) return
        if (err instanceof ApiError && err.status === 404) {
          clearConversationIntents(id)
          this.conversations = this.conversations.filter((c) => c.id !== id)
          delete this.hydrateErrors[id]
          if (this.activeId === id) {
            this.activeId = this.conversations.length > 0 ? this.conversations[0].id : null
          }
          return
        }
        this.hydrateErrors[id] = failureText(err)
      }
    },

    retryHydrate(id: string): Promise<void> {
      if (useMock) return Promise.resolve()
      delete this.hydrateErrors[id]
      return this.hydrateConversation(id)
    },

    isConversationBusy(id: string): boolean {
      const conversation = this.conversations.find((c) => c.id === id)
      if (!conversation) return false
      return conversation.messages.some((m) => m.status === 'pending' || m.status === 'streaming')
    },

    async createConversation(context?: CoachContext, requestId?: number): Promise<string> {
      const activationRequestId = requestId ?? ++this.drawerRequestId
      if (useMock) {
        const conversation: CoachConversation = {
          id: uid('chat'),
          title: context ? context.title : '新的对话',
          context: context ? { ...context } : null,
          messages: [],
          createdAt: nowISO(),
          updatedAt: nowISO(),
        }
        this.conversations.unshift(conversation)
        if (this.conversations.length > MAX_CONVERSATIONS) {
          const removed = this.conversations.splice(MAX_CONVERSATIONS)
          for (const item of removed) this.abortStream(item.id)
        }
        this.activeId = conversation.id
        this.persist()
        return conversation.id
      }
      const epoch = accountEpoch
      const detail = await createCoachSession({ title: context ? context.title : undefined })
      if (epoch !== accountEpoch) return String(detail.id)
      const conversation = mapDetail(detail, context ? { ...context } : null)
      this.conversations.unshift(conversation)
      if (activationRequestId === this.drawerRequestId) this.activeId = conversation.id
      return conversation.id
    },

    findConversationByContext(context: CoachContext): CoachConversation | null {
      return pickConversationByContext(this.conversations, context, !useMock)
    },

    selectConversation(id: string): void {
      if (!this.conversations.some((c) => c.id === id)) return
      this.drawerRequestId++
      this.activeId = id
      if (useMock) {
        this.persist()
        return
      }
      void this.hydrateConversation(id)
    },

    openDrawer(context?: CoachContext): void {
      void this.openDrawerConversation(context).catch(() => undefined)
    },

    invalidatePrepares(): void {
      this.prepareSeq++
      this.prefillDraft = null
    },

    async prepareConversation(context: CoachContext): Promise<string | null> {
      const seq = ++this.prepareSeq
      const owner = coachOwnerKey()
      const epoch = accountEpoch
      const ownerDropped = (): boolean => {
        if (epoch === accountEpoch && coachOwnerKey() === owner) return false
        this.prepareSeq++
        return true
      }
      if (!useMock) await this.ensureLoaded()
      if (ownerDropped()) return null
      if (seq !== this.prepareSeq) return null
      const existing = this.findConversationByContext(context)
      let targetId: string
      if (existing) {
        existing.context = { ...context }
        targetId = existing.id
      } else {
        targetId = await this.createConversation({ ...context })
      }
      if (ownerDropped()) return null
      if (seq !== this.prepareSeq) return null
      this.activeId = targetId
      this.persist()
      if (!useMock) await this.hydrateConversation(targetId)
      if (ownerDropped()) return null
      return targetId
    },

    async openWithContext(context: CoachContext, prompt?: string): Promise<void> {
      await this.openDrawerConversation(context, prompt).catch(() => undefined)
    },

    async openDrawerConversation(context?: CoachContext, prompt?: string): Promise<void> {
      const requestId = ++this.drawerRequestId
      this.drawerOpen = true
      if (!useMock) await this.ensureLoaded()
      if (requestId !== this.drawerRequestId) return

      let targetId: string
      if (context) {
        const existing = this.findConversationByContext(context)
        if (existing) {
          existing.context = { ...context }
          targetId = existing.id
        } else {
          targetId = await this.createConversation(context, requestId)
        }
      } else {
        targetId = this.activeConversation?.id ?? this.conversations[0]?.id
          ?? await this.createConversation(undefined, requestId)
      }
      if (requestId !== this.drawerRequestId || !this.conversations.some((c) => c.id === targetId)) return
      this.activeId = targetId
      this.persist()
      if (!useMock) await this.hydrateConversation(targetId)
      if (requestId !== this.drawerRequestId || this.activeConversation?.id !== targetId) return
      const text = prompt?.trim()
      if (text) this.prefillDraft = { conversationId: targetId, text }
    },

    takePrefillDraft(conversationId: string): string | null {
      const draft = this.activePrefillDraft
      if (draft?.conversationId !== conversationId) return null
      this.prefillDraft = null
      return draft.text
    },

    closeDrawer(): void {
      this.drawerRequestId++
      this.drawerOpen = false
      this.persist()
    },

    stop(): void {
      const active = this.activeConversation
      if (active !== null) this.abortStream(active.id)
    },

    stopConversation(id: string): void {
      this.abortStream(id)
    },

    async removeConversation(id: string): Promise<void> {
      this.abortStream(id)
      const index = this.conversations.findIndex((c) => c.id === id)
      if (index < 0) return
      if (useMock) {
        clearConversationIntents(id)
        this.conversations.splice(index, 1)
        if (this.activeId === id) {
          this.activeId = this.conversations.length > 0 ? this.conversations[0].id : null
        }
        this.persist()
        return
      }
      const epoch = accountEpoch
      try {
        await deleteCoachSession(id)
      } catch (err) {
        if (!(err instanceof ApiError) || err.status !== 404) return
      }
      if (epoch !== accountEpoch) return
      clearConversationIntents(id)
      this.conversations.splice(index, 1)
      if (this.activeId === id) {
        this.activeId = this.conversations.length > 0 ? this.conversations[0].id : null
      }
    },

    async clearConversation(id?: string): Promise<void> {
      const targetId = id ?? this.activeId
      if (targetId === null) return
      const conversation = this.conversations.find((c) => c.id === targetId)
      if (!conversation) return
      this.abortStream(targetId)
      if (useMock) {
        clearConversationIntents(targetId)
        conversation.messages = []
        conversation.updatedAt = nowISO()
        this.persist()
        return
      }
      const epoch = accountEpoch
      try {
        await clearCoachSessionMessages(targetId)
      } catch {
        return
      }
      if (epoch !== accountEpoch) return
      clearConversationIntents(targetId)
      conversation.messages = []
      conversation.updatedAt = nowISO()
    },

    async send(content: string): Promise<void> {
      const text = content.trim()
      if (text === '') return
      const epoch = accountEpoch
      let conversation = this.activeConversation
      if (conversation === null) return
      const targetId = conversation.id
      if (this.isConversationBusy(targetId)) return
      if (!useMock && !conversation.loaded) {
        await this.hydrateConversation(targetId)
        if (epoch !== accountEpoch || this.activeId !== targetId) return
        const target = this.conversations.find((c) => c.id === targetId)
        if (target === undefined || !target.loaded || this.isConversationBusy(targetId)) return
        conversation = target
      }
      const now = nowISO()
      const userMessage: CoachMessage = {
        id: uid('msg'),
        role: 'user',
        content: text,
        status: 'done',
        createdAt: now,
      }
      const assistantMessage: CoachMessage = {
        id: uid('msg'),
        role: 'assistant',
        content: '',
        status: 'pending',
        createdAt: now,
      }
      conversation.messages.push(userMessage, assistantMessage)
      if (conversation.messages.length > MAX_MESSAGES) {
        conversation.messages.splice(0, conversation.messages.length - MAX_MESSAGES)
      }
      if (conversation.title === DEFAULT_TITLE) {
        conversation.title = text.slice(0, 20)
      }
      conversation.updatedAt = now
      if (useMock) {
        this.persist()
        await this.runStream(conversation.id, assistantMessage.id)
        return
      }
      const intent = captureCoachIntent({
        content: text,
        owner: coachOwnerKey(),
        epoch,
        context: conversation.context,
        model: this.model,
        reasoningEnabled: this.reasoningEnabled,
        reasoningEffort: this.reasoningEffort,
        useMemory: this.memoryEnabled,
        useSearch: this.useSearch,
        libraryItemIds: this.libraryItemIds,
      })
      intentSnapshots.set(intentMessageKey(conversation.id, assistantMessage.id), intent)
      await this.runServerStream(conversation.id, assistantMessage.id, intent)
    },

    async retry(messageId: string): Promise<void> {
      const conversation = this.activeConversation
      if (conversation === null) return
      const message = conversation.messages.find((m) => m.id === messageId && m.role === 'assistant')
      if (!message || (message.status !== 'error' && message.status !== 'aborted')) return
      if (this.isConversationBusy(conversation.id)) return
      const index = conversation.messages.indexOf(message)
      if (index !== conversation.messages.length - 1) {
        message.errorCode = COACH_RETRY_NOT_LATEST
        return
      }
      if (useMock) {
        message.content = ''
        message.status = 'pending'
        delete message.toolEvents
        delete message.progressPhase
        delete message.errorCode
        delete message.requestId
        delete message.memoryCount
        delete message.artifacts
        conversation.updatedAt = nowISO()
        this.persist()
        await this.runStream(conversation.id, messageId)
        return
      }
      const intent = intentSnapshots.get(intentMessageKey(conversation.id, messageId))
      if (intent === undefined || !isIntentForAccount(intent, coachOwnerKey(), accountEpoch)) {
        if (intent !== undefined) intentSnapshots.delete(intentMessageKey(conversation.id, messageId))
        message.errorCode = COACH_RETRY_UNAVAILABLE
        return
      }
      message.content = ''
      message.status = 'pending'
      delete message.toolEvents
      delete message.progressPhase
      delete message.errorCode
      delete message.requestId
      delete message.memoryCount
      delete message.artifacts
      conversation.updatedAt = nowISO()
      await this.runServerStream(conversation.id, messageId, intent)
    },

    abortStream(conversationId: string): void {
      activeStreams.get(conversationId)?.controller.abort()
    },

    collectArtifact(conversationId: string, handle: StreamHandle, artifact: CoachArtifact): void {
      if (handle.epoch !== accountEpoch) return
      if (handle.controller.signal.aborted || activeStreams.get(conversationId) !== handle) return
      const conversation = this.conversations.find((c) => c.id === conversationId)
      const message = conversation?.messages.find((m) => m.id === handle.messageId)
      if (!message || message.role !== 'assistant') return
      const artifacts = message.artifacts ?? []
      if (artifacts.length >= 12 || artifacts.some((item) => JSON.stringify(item) === JSON.stringify(artifact))) return
      message.artifacts = [...artifacts, artifact]
      if (message.status === 'pending') message.status = 'streaming'
      this.persist()
    },

    setProgressPhase(conversationId: string, handle: StreamHandle, phase: 'analysis'): void {
      if (handle.epoch !== accountEpoch || handle.controller.signal.aborted || activeStreams.get(conversationId) !== handle) return
      const message = this.conversations.find((c) => c.id === conversationId)?.messages.find((m) => m.id === handle.messageId)
      if (message?.role === 'assistant') message.progressPhase = phase
    },

    collectToolEvent(conversationId: string, handle: StreamHandle, event: CoachToolEvent): void {
      if (handle.epoch !== accountEpoch || handle.controller.signal.aborted || activeStreams.get(conversationId) !== handle) return
      const message = this.conversations.find((c) => c.id === conversationId)?.messages.find((m) => m.id === handle.messageId)
      if (!message || message.role !== 'assistant') return
      const events = message.toolEvents ?? []
      const index = events.findIndex((item) => item.id === event.id)
      message.toolEvents = index < 0
        ? [...events.slice(-11), event]
        : events.map((item, itemIndex) => itemIndex === index ? event : item)
      if (message.status === 'pending') message.status = 'streaming'
    },

    flushBuffer(conversationId: string, handle: StreamHandle): void {
      if (handle.epoch !== accountEpoch) return
      if (handle.buffer === '') return
      const chunk = handle.buffer
      handle.buffer = ''
      const conversation = this.conversations.find((c) => c.id === conversationId)
      const message = conversation?.messages.find((m) => m.id === handle.messageId)
      if (!message) return
      if (message.status === 'pending') message.status = 'streaming'
      delete message.progressPhase
      message.content += chunk
    },

    finishStream(
      conversationId: string,
      handle: StreamHandle,
      patch: { status: CoachMessageStatus; errorCode?: string; requestId?: string },
    ): void {
      if (handle.epoch !== accountEpoch || activeStreams.get(conversationId) !== handle) {
        cancelFrame(handle.rafId)
        return
      }
      activeStreams.delete(conversationId)
      cancelFrame(handle.rafId)
      const conversation = this.conversations.find((c) => c.id === conversationId)
      const message = conversation?.messages.find((m) => m.id === handle.messageId)
      if (message && conversation) {
        this.flushBuffer(conversationId, handle)
        message.status = patch.status
        delete message.progressPhase
        if (patch.status === 'error') {
          message.errorCode = patch.errorCode ?? 'unknown'
          if (patch.requestId !== undefined) message.requestId = patch.requestId
          else delete message.requestId
        } else {
          delete message.errorCode
          delete message.requestId
        }
        conversation.updatedAt = nowISO()
      }
      this.persist()
    },

    buildHistory(conversation: CoachConversation, upToMessageId?: string): CoachChatMessage[] {
      let scoped = conversation.messages.filter(
        (m) =>
          m.role === 'user' ||
          (m.role === 'assistant' &&
            m.content !== '' &&
            (m.status === 'done' || m.status === 'aborted' || m.status === 'error')),
      )
      if (upToMessageId !== undefined) {
        const index = conversation.messages.findIndex((m) => m.id === upToMessageId)
        if (index >= 0) {
          scoped = scoped.filter((m) => conversation.messages.indexOf(m) < index)
        }
      }
      const trimmed = scoped.slice(-MAX_API_HISTORY)
      return [
        buildSystemMessage(conversation.context),
        ...trimmed.map((m) => ({ role: m.role, content: m.content.slice(0, MAX_API_CHARS) })),
      ]
    },

    async runStream(conversationId: string, messageId: string): Promise<void> {
      const conversation = this.conversations.find((c) => c.id === conversationId)
      if (!conversation) return
      const handle: StreamHandle = {
        controller: new AbortController(),
        messageId,
        buffer: '',
        rafId: null,
        epoch: accountEpoch,
      }
      activeStreams.set(conversationId, handle)
      try {
        await streamCoachChat({
          messages: this.buildHistory(conversation, messageId),
          context: conversation.context ?? undefined,
          model: this.model === '' ? undefined : this.model,
          reasoningEnabled: this.reasoningEnabled,
          reasoningEffort: this.reasoningEffort === '' ? undefined : this.reasoningEffort,
          useSearch: this.useSearch,
          signal: handle.controller.signal,
          onArtifact: (artifact) => this.collectArtifact(conversationId, handle, artifact),
          onDelta: (delta) => {
            if (delta === '') return
            handle.buffer += delta
            if (handle.rafId !== null) return
            handle.rafId = scheduleFrame(() => {
              handle.rafId = null
              this.flushBuffer(conversationId, handle)
            })
          },
        })
        const current = this.conversations
          .find((c) => c.id === conversationId)
          ?.messages.find((m) => m.id === messageId)
        const hasContent = `${current?.content ?? ''}${handle.buffer}`.trim().length > 0 || Boolean(current?.artifacts?.length)
        this.finishStream(
          conversationId,
          handle,
          hasContent
            ? { status: 'done' }
            : { status: 'error', errorCode: 'empty_response' },
        )
      } catch (err) {
        if (isAbortError(err)) {
          this.finishStream(conversationId, handle, { status: 'aborted' })
        } else if (err instanceof ApiError) {
          this.finishStream(conversationId, handle, {
            status: 'error',
            errorCode: err.code,
            requestId: err.requestId,
          })
        } else {
          this.finishStream(conversationId, handle, { status: 'error', errorCode: 'unknown' })
        }
      }
    },

    async runServerStream(
      conversationId: string,
      messageId: string,
      intent: CoachIntentSnapshot,
    ): Promise<void> {
      const conversation = this.conversations.find((c) => c.id === conversationId)
      if (!conversation) return
      const handle: StreamHandle = {
        controller: new AbortController(),
        messageId,
        buffer: '',
        rafId: null,
        epoch: accountEpoch,
      }
      activeStreams.set(conversationId, handle)
      const request = coachIntentRequestFields(intent)
      try {
        await streamCoachSessionChat({
          sessionId: conversationId,
          ...request,
          signal: handle.controller.signal,
          onArtifact: (artifact) => this.collectArtifact(conversationId, handle, artifact),
          onPhase: (phase) => this.setProgressPhase(conversationId, handle, phase),
          onToolEvent: (event) => this.collectToolEvent(conversationId, handle, event),
          onDelta: (delta) => {
            if (delta === '') return
            handle.buffer += delta
            if (handle.rafId !== null) return
            handle.rafId = scheduleFrame(() => {
              handle.rafId = null
              this.flushBuffer(conversationId, handle)
            })
          },
          onMeta: (meta) => {
            if (handle.epoch !== accountEpoch) return
            const target = this.conversations
              .find((c) => c.id === conversationId)
              ?.messages.find((m) => m.id === messageId)
            if (target !== undefined) target.serverId = meta.assistantMessageId
            if (meta.memoryUsed === true && target !== undefined) {
              target.memoryCount = typeof meta.memoryCount === 'number' ? meta.memoryCount : 0
            }
            if (meta.userMessageId !== null) {
              const list = this.conversations.find((c) => c.id === conversationId)?.messages ?? []
              const idx = list.findIndex((m) => m.id === messageId)
              for (let i = idx - 1; i >= 0; i--) {
                if (list[i].role === 'user') {
                  if (list[i].serverId === undefined) list[i].serverId = meta.userMessageId
                  break
                }
              }
            }
          },
        })
        const current = this.conversations
          .find((c) => c.id === conversationId)
          ?.messages.find((m) => m.id === messageId)
        const hasContent = `${current?.content ?? ''}${handle.buffer}`.trim().length > 0 || Boolean(current?.artifacts?.length)
        this.finishStream(
          conversationId,
          handle,
          hasContent
            ? { status: 'done' }
            : { status: 'error', errorCode: 'empty_response' },
        )
      } catch (err) {
        if (isAbortError(err)) {
          this.finishStream(conversationId, handle, { status: 'aborted' })
        } else if (err instanceof ApiError) {
          this.finishStream(conversationId, handle, {
            status: 'error',
            errorCode: err.code,
            requestId: err.requestId,
          })
        } else {
          this.finishStream(conversationId, handle, { status: 'error', errorCode: 'unknown' })
        }
      }
    },
  },
})
