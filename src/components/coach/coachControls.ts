import { computed, reactive } from 'vue'
import { ApiError, requestJson } from '@/api/client'
import { fetchCoachModels } from '@/api/coach'
import { fetchLibrary } from '@/api/library'
import { uploadCourseware } from '@/api/courseware'
import { useCoachStore } from '@/stores/coach'
import { useMock } from '@/lib/mode'
import { captureCacheScope, isCacheScopeCurrent, type CacheScopeToken } from '@/lib/local-cache'
import { isPlanGate, planGateAllows, planGateLabel, type CoachPlanGate } from './planGate'
import { createCoachRatingController, normalizeCoachRating, ratingTargetIdOf } from './coachModelRating'
import type { CoachModelInfo, CoachModelRating, ModelRatingValue } from '@/types/coach'

export type { CoachPlanGate }
export { planGateLabel }

export interface CoachModelOption {
  name: string
  displayName: string
  logoUrl: string | null
  contextWindow: number | null
  maxOutputTokens: number | null
  capabilities: string[]
  reasoningEfforts: string[]
  defaultReasoningEffort: string | null
  minPlan: CoachPlanGate | null
  available?: boolean
  ratingTargetId: number | null
  providerName: string | null
  rating: CoachModelRating | null
}

export interface CoachSourceRef {
  id: string
  kind: string
  title: string
  summary: string
}

export const COACH_MAX_REFS = 8

const QUOTA_PATH = '/api/v1/ai/quota'
const ASSETS_PATH = '/api/v1/assets'
const FILE_KINDS = new Set(['asset', 'courseware'])
const IMAGE_MIME = new Set(['image/jpeg', 'image/png', 'image/webp'])
const SLIDE_SUFFIX = new Set(['.ppt', '.pptx'])
const EFFORT_LABEL: Record<string, string> = { low: '低', medium: '中', high: '高', max: '最高', xhigh: '超高', minimal: '极简' }

export const coachFileAccept = 'image/jpeg,image/png,image/webp,.ppt,.pptx'

export function effortLabel(value: string): string {
  return EFFORT_LABEL[value] ?? value
}

function coachStore() {
  return useCoachStore()
}

function textOf(value: unknown, fallbackText = ''): string {
  return typeof value === 'string' && value !== '' ? value : fallbackText
}

function intOf(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) && value > 0 ? Math.floor(value) : null
}

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string' && item !== '') : []
}

function normalizeModel(name: string, info: CoachModelInfo | undefined, gate: Record<string, string>): CoachModelOption {
  const efforts = stringList(info?.reasoningEfforts)
  const defaultEffort = textOf(info?.defaultReasoningEffort, '') || null
  return {
    name,
    displayName: textOf(info?.displayName, name),
    logoUrl: textOf(info?.logoUrl, '') || null,
    contextWindow: intOf(info?.contextWindow),
    maxOutputTokens: intOf(info?.maxOutputTokens),
    capabilities: stringList(info?.capabilities),
    reasoningEfforts: efforts,
    defaultReasoningEffort: defaultEffort !== null && efforts.includes(defaultEffort) ? defaultEffort : efforts[0] ?? defaultEffort,
    minPlan: isPlanGate(gate[name]) ? gate[name] : null,
    available: info?.available !== false,
    ratingTargetId: ratingTargetIdOf(info?.ratingTargetId),
    providerName: textOf(info?.providerName, '') || null,
    rating: normalizeCoachRating(info?.rating),
  }
}

function summarize(text: string): string {
  const compact = text.trim().replace(/\s+/g, ' ')
  return compact.length > 48 ? `${compact.slice(0, 48)}…` : compact
}

function refFromLibrary(item: { id: string; kind: string; title: string; summary: string }): CoachSourceRef {
  return {
    id: item.id,
    kind: item.kind,
    title: item.title,
    summary: item.summary || summarize(`${item.kind} · ${item.id}`),
  }
}

const DEMO_MODELS: CoachModelOption[] = [
  {
    name: 'deepseek-flash', displayName: 'DeepSeek Flash', logoUrl: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAIAAADYYG7QAAAATUlEQVR42u3WsQkAMAgEQDdJnQncf7KkThEIQsDi5Cvh4TqNMbNVAggICAgICAgIqNhclwE6Qe97ICAgICCnoxvIPwQEBAQEBAQE9CUbOUMqvM6jEiMAAAAASUVORK5CYII=', contextWindow: 128000, maxOutputTokens: 8192, capabilities: ['text', 'vision'], reasoningEfforts: [], defaultReasoningEffort: null, minPlan: null,
    ratingTargetId: 1, providerName: '演示渠道', rating: { likes: 3, dislikes: 0, sample: 3, myRating: null, canRate: true, reason: null },
  },
  {
    name: 'demo-reasoner', displayName: '演示推理模型', logoUrl: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAIAAADYYG7QAAAAVElEQVR42u3WwQkAIAgAwJZpssZviHr3CKIkIk58CcKBKKZc6lOZgICAgICAgICANjvbJIBG0HodCMiWnYwshPI1KJD1Ncgd8g8BAQEBAQEBAV3IDtlSepTHQA1gAAAAAElFTkSuQmCC', contextWindow: 200000, maxOutputTokens: 16384, capabilities: ['text', 'reasoning', 'thinking_toggle'], reasoningEfforts: ['low', 'medium', 'high', 'max'], defaultReasoningEffort: 'medium', minPlan: null,
    ratingTargetId: 2, providerName: '演示渠道', rating: { likes: 1, dislikes: 1, sample: 2, myRating: null, canRate: true, reason: null },
  },
  {
    name: 'demo-vision', displayName: '演示视觉模型', logoUrl: null, contextWindow: 65536, maxOutputTokens: 4096, capabilities: ['text', 'vision', 'thinking_toggle'], reasoningEfforts: [], defaultReasoningEffort: null, minPlan: 'premium',
    ratingTargetId: 3, providerName: '演示渠道', rating: { likes: 0, dislikes: 0, sample: 0, myRating: null, canRate: false, reason: 'successful_usage_required' },
  },
]

const DEMO_FILES: CoachSourceRef[] = [
  { id: 'courseware:1', kind: 'courseware', title: '演示课件 · 函数与导数', summary: 'PPTX · 12 页' },
  { id: 'asset:1', kind: 'asset', title: '错题照片.jpg', summary: 'image/jpeg · 824 KB' },
]

const DEMO_MEMORIES: CoachSourceRef[] = [
  { id: 'memory:1', kind: 'memory', title: '立体几何薄弱', summary: '求二面角时经常找不到垂线，需要加强空间向量法。' },
  { id: 'memory:2', kind: 'memory', title: '作文素材偏好', summary: '喜欢用历史人物素材，写议论文时优先推荐。' },
]

const catalog = reactive(new Map<string, CoachSourceRef>())

function rememberRef(ref: CoachSourceRef): void {
  catalog.set(ref.id, ref)
}

const ui = reactive({
  models: [] as CoachModelOption[],
  defaultModel: null as string | null,
  modelsLoading: false,
  modelsError: false,
  modelsLoaded: false,
  plan: null as CoachPlanGate | null,
  fileResults: [] as CoachSourceRef[],
  fileQuery: '',
  fileLoading: false,
  fileError: false,
  memoryResults: [] as CoachSourceRef[],
  memoryQuery: '',
  memoryLoading: false,
  memoryError: false,
  uploading: false,
  uploadError: '',
})

let modelsSeq = 0
let modelScope: CacheScopeToken | null = null
let fileSeq = 0
let memorySeq = 0

export const coachControls = ui

const ratingController = createCoachRatingController<CoachModelOption>({ models: () => ui.models })

export function ratingPendingFor(model: CoachModelOption): boolean {
  return ratingController.pendingFor(model)
}

export function ratingErrorFor(model: CoachModelOption): string {
  return ratingController.errorFor(model)
}

export function rateCoachModelOption(model: CoachModelOption, value: ModelRatingValue): Promise<boolean> {
  if (!modelScope || !isCacheScopeCurrent(modelScope)) return Promise.resolve(false)
  return ratingController.vote(model, value)
}

export function withdrawCoachModelOptionRating(model: CoachModelOption): Promise<boolean> {
  if (!modelScope || !isCacheScopeCurrent(modelScope)) return Promise.resolve(false)
  return ratingController.withdraw(model)
}

export const reasoningEnabled = computed(() => coachStore().reasoningEnabled)

export const reasoningEffortValue = computed(() => coachStore().reasoningEffort || null)

export const libraryItemIds = computed(() => [...coachStore().libraryItemIds])

export type CoachModelSelectionState =
  | 'ready'
  | 'loading'
  | 'error'
  | 'empty'
  | 'invalid-selection'
  | 'config-error'
  | 'need-choice'

const SELECTION_MESSAGE: Record<CoachModelSelectionState, string> = {
  ready: '',
  loading: '正在读取模型列表…',
  error: '模型列表读取失败，请重试。',
  empty: '暂无可用模型，请联系管理员在运营台配置。',
  'invalid-selection': '当前模型已不在可用列表，请重新选择一个模型。',
  'config-error': '平台默认模型配置缺失或无效，请手动选择模型。',
  'need-choice': '默认模型对你的档位不可用，请手动选择一个模型。',
}

const SELECTION_LABEL: Record<CoachModelSelectionState, string> = {
  ready: '',
  loading: '读取模型中…',
  error: '模型列表读取失败',
  empty: '暂无可用模型',
  'invalid-selection': '模型已失效 · 请重选',
  'config-error': '模型配置错误 · 请选择',
  'need-choice': '请选择模型',
}

export const effectiveModelName = computed<string | null>(() => {
  const explicit = coachStore().model
  if (explicit) return explicit
  const fallback = ui.models.find((item) => item.name === ui.defaultModel) ?? null
  return fallback && !modelBlocked(fallback) ? fallback.name : null
})

export const currentModelName = computed(() => effectiveModelName.value)

export const modelSelectionState = computed<CoachModelSelectionState>(() => {
  if (ui.modelsLoading) return 'loading'
  if (ui.modelsError) return 'error'
  if (ui.models.length === 0) return 'empty'
  const current = coachStore().model
  if (current) {
    const model = ui.models.find((item) => item.name === current)
    return model && !modelBlocked(model) ? 'ready' : 'invalid-selection'
  }
  const fallback = ui.models.find((item) => item.name === ui.defaultModel) ?? null
  if (fallback === null) return 'config-error'
  return modelBlocked(fallback) ? 'need-choice' : 'ready'
})

export const modelSelectionMessage = computed(() => SELECTION_MESSAGE[modelSelectionState.value])

export const modelSelectionLabel = computed(() => SELECTION_LABEL[modelSelectionState.value])

export const currentModel = computed(() => ui.models.find((item) => item.name === effectiveModelName.value) ?? null)

export const thinkingToggleAvailable = computed(() => currentModel.value?.capabilities.includes('thinking_toggle') ?? false)

export const reasoningAvailable = computed(() => currentModel.value?.capabilities.includes('reasoning') ?? false)

export const reasoningEfforts = computed(() => currentModel.value?.reasoningEfforts ?? [])

export const effortSelectable = computed(() => reasoningAvailable.value && reasoningEfforts.value.length > 0)

export const selectedRefs = computed<CoachSourceRef[]>(() =>
  coachStore().libraryItemIds.map((id) => catalog.get(id) ?? { id, kind: id.split(':')[0] ?? '', title: id, summary: '' }),
)

export const refCount = computed(() => coachStore().libraryItemIds.length)

export function isRefSelected(id: string): boolean {
  return coachStore().libraryItemIds.includes(id)
}

export function modelBlocked(model: CoachModelOption): boolean {
  return model.available === false || !planGateAllows(ui.plan, model.minPlan)
}

export function modelLabel(model: CoachModelOption | null): string {
  return model ? model.displayName || model.name : '默认模型'
}

function normalizeControlsFor(model: CoachModelOption): void {
  const state = coachStore()
  const current = state.reasoningEffort
  if (!model.capabilities.includes('reasoning') || model.reasoningEfforts.length === 0) {
    if (current !== '') state.setReasoningEffort('')
  } else if (current !== '' && !model.reasoningEfforts.includes(current)) {
    state.setReasoningEffort('')
  }
  if (!model.capabilities.includes('thinking_toggle') && state.reasoningEnabled) {
    state.setReasoningEnabled(false)
  }
}

export function setModel(name: string): void {
  const model = ui.models.find((item) => item.name === name)
  if (!model || modelBlocked(model)) return
  coachStore().setModel(name)
  normalizeControlsFor(model)
}

export function setReasoningEnabled(enabled: boolean): void {
  const state = coachStore()
  state.setReasoningEnabled(enabled)
  if (!enabled && state.reasoningEffort !== '') state.setReasoningEffort('')
}

export function setReasoningEffort(effort: string | null): void {
  coachStore().setReasoningEffort(effort ?? '')
}

export const useSearchEnabled = computed(() => coachStore().useSearch)

export function setUseSearch(enabled: boolean): void {
  coachStore().setUseSearch(enabled)
}

export function setLibraryItemIds(ids: string[]): void {
  coachStore().setLibraryItemIds([...new Set(ids)].slice(0, COACH_MAX_REFS))
}

export async function loadCoachModels({ refresh = false } = {}): Promise<void> {
  if (!modelScope || !isCacheScopeCurrent(modelScope)) {
    modelScope = captureCacheScope()
    modelsSeq += 1
    ratingController.reset()
    ui.models = []
    ui.defaultModel = null
    ui.plan = null
    ui.modelsLoaded = false
    ui.modelsLoading = false
    ui.modelsError = false
  }
  if (ui.modelsLoading || (ui.modelsLoaded && (!refresh || useMock || ui.models.some(ratingPendingFor)))) return
  const scope = modelScope
  const token = ++modelsSeq
  ui.modelsLoading = true
  ui.modelsError = false
  try {
    if (useMock) {
      ui.models = DEMO_MODELS.map((model) => ({ ...model, rating: model.rating ? { ...model.rating } : null }))
      ui.defaultModel = DEMO_MODELS[0].name
      ui.plan = 'owner'
    } else {
      const [wire, plan] = await Promise.all([fetchCoachModels(), loadCoachPlan()])
      if (token !== modelsSeq || !isCacheScopeCurrent(scope)) return
      const names = stringList(wire.models)
      ui.models = names.map((name) => normalizeModel(name, wire.modelInfo[name], wire.modelGate))
      ui.defaultModel = textOf(wire.default, '') || null
      ui.plan = plan
    }
    const effective = ui.models.find((item) => item.name === effectiveModelName.value) ?? null
    if (effective) normalizeControlsFor(effective)
    ui.modelsLoaded = true
  } catch {
    if (token === modelsSeq && isCacheScopeCurrent(scope)) {
      ui.modelsLoaded = false
      ui.modelsError = true
    }
  } finally {
    if (token === modelsSeq) ui.modelsLoading = false
  }
}

async function loadCoachPlan(): Promise<CoachPlanGate | null> {
  try {
    const wire = await requestJson<Record<string, unknown>>(QUOTA_PATH)
    const fuel = (wire.fuel ?? {}) as Record<string, unknown>
    return isPlanGate(fuel.plan) ? fuel.plan : null
  } catch {
    return null
  }
}

export function resetModels(): void {
  ui.modelsLoaded = false
  void loadCoachModels()
}

export async function searchCoachFiles(query: string): Promise<void> {
  const token = ++fileSeq
  ui.fileQuery = query
  ui.fileLoading = true
  ui.fileError = false
  try {
    if (useMock) {
      const q = query.trim()
      ui.fileResults = q === ''
        ? [...DEMO_FILES]
        : DEMO_FILES.filter((item) => `${item.title}${item.summary}`.includes(q))
    } else {
      const list = await fetchLibrary({ q: query.trim() || undefined, limit: 20 })
      if (token !== fileSeq) return
      ui.fileResults = list.items.filter((item) => FILE_KINDS.has(item.kind)).map(refFromLibrary)
    }
    ui.fileResults.forEach(rememberRef)
  } catch {
    if (token === fileSeq) ui.fileError = true
  } finally {
    if (token === fileSeq) ui.fileLoading = false
  }
}

export async function searchCoachMemories(query: string): Promise<void> {
  const token = ++memorySeq
  ui.memoryQuery = query
  ui.memoryLoading = true
  ui.memoryError = false
  try {
    if (useMock) {
      const q = query.trim()
      ui.memoryResults = q === ''
        ? [...DEMO_MEMORIES]
        : DEMO_MEMORIES.filter((item) => `${item.title}${item.summary}`.includes(q))
    } else {
      const list = await fetchLibrary({ kind: 'memory', q: query.trim() || undefined, limit: 20 })
      if (token !== memorySeq) return
      ui.memoryResults = list.items.map(refFromLibrary)
    }
    ui.memoryResults.forEach(rememberRef)
  } catch {
    if (token === memorySeq) ui.memoryError = true
  } finally {
    if (token === memorySeq) ui.memoryLoading = false
  }
}

function fileExtension(name: string): string {
  const index = name.lastIndexOf('.')
  return index < 0 ? '' : name.slice(index).toLowerCase()
}

async function uploadAsset(file: File): Promise<CoachSourceRef> {
  const body = new FormData()
  body.append('file', file)
  const wire = await requestJson<Record<string, unknown>>(ASSETS_PATH, { method: 'POST', body })
  const id = Number(wire.id)
  if (!Number.isSafeInteger(id)) throw new ApiError('upload_invalid', '上传结果无法识别', 0)
  return {
    id: `asset:${id}`,
    kind: 'asset',
    title: textOf(wire.originalName, file.name || '未命名图片'),
    summary: `${textOf(wire.mime, file.type)} · ${file.size} 字节`,
  }
}

export async function uploadCoachFile(file: File): Promise<void> {
  if (ui.uploading) return
  ui.uploading = true
  ui.uploadError = ''
  try {
    const mime = (file.type || '').split(';')[0].trim().toLowerCase()
    let uploaded: CoachSourceRef
    if (useMock) {
      const kind = IMAGE_MIME.has(mime) ? 'asset' : SLIDE_SUFFIX.has(fileExtension(file.name)) ? 'courseware' : ''
      if (kind === '') {
        ui.uploadError = '支持 JPG / PNG / WebP 图片与 PPT / PPTX 课件。'
        return
      }
      uploaded = {
        id: `${kind}:${Date.now().toString(36)}`,
        kind,
        title: file.name || '未命名文件',
        summary: `${mime || kind} · ${file.size} 字节`,
      }
    } else if (IMAGE_MIME.has(mime)) {
      uploaded = await uploadAsset(file)
    } else if (SLIDE_SUFFIX.has(fileExtension(file.name))) {
      const { courseware } = await uploadCourseware(file)
      uploaded = {
        id: courseware.id,
        kind: 'courseware',
        title: courseware.title,
        summary: `${courseware.sourceType.toUpperCase()} · ${courseware.pageCount} 页`,
      }
    } else {
      ui.uploadError = '支持 JPG / PNG / WebP 图片与 PPT / PPTX 课件。'
      return
    }
    rememberRef(uploaded)
    const state = coachStore()
    if (!state.libraryItemIds.includes(uploaded.id)) {
      if (state.libraryItemIds.length >= COACH_MAX_REFS) {
        ui.uploadError = `一次最多引用 ${COACH_MAX_REFS} 项，先移除一项再上传。`
        return
      }
      state.setLibraryItemIds([...state.libraryItemIds, uploaded.id])
    }
  } catch (err) {
    ui.uploadError = err instanceof ApiError && err.status > 0 ? err.message : '上传失败，请稍后重试。'
  } finally {
    ui.uploading = false
  }
}

export function toggleRef(ref: CoachSourceRef): void {
  rememberRef(ref)
  const state = coachStore()
  const ids = state.libraryItemIds
  if (ids.includes(ref.id)) {
    state.setLibraryItemIds(ids.filter((id) => id !== ref.id))
    return
  }
  if (ids.length >= COACH_MAX_REFS) return
  state.setLibraryItemIds([...ids, ref.id])
}

export function removeRef(id: string): void {
  const state = coachStore()
  state.setLibraryItemIds(state.libraryItemIds.filter((item) => item !== id))
}

export function clearSources(): void {
  coachStore().setLibraryItemIds([])
}
