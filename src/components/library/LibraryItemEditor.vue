<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { RefreshCw, Sparkles, Trash2, Undo2, X } from '@lucide/vue'
import { Skeleton } from 'xiaobo-ui'
import { ApiError } from '@/api/client'
import { deleteLibraryItem, fetchLibraryItem, type WritingPracticeKind } from '@/api/library'
import { fetchWritingPractice, saveWritingPractice } from '@/api/writingPractice'
import { flushWenshuMe, meState, mutateMe, useWenshuMe } from '@/views/chinese/wenshuStore'
import type { WenshuMyPassage } from '@/views/chinese/wenshuTypes'
import { useCoachStore, type CoachContext } from '@/stores/coach'
import CoachPanel from '@/components/coach/CoachPanel.vue'
import ChineseOvenLoader from '@/views/chinese/ChineseOvenLoader.vue'
import { coachDraft } from '@/components/coach/drafts'
import MarkdownEditor from '@/components/MarkdownEditor.vue'
import MarkdownPreview from '@/components/MarkdownPreview.vue'
import { describeSource, passageJumpHref, type SourceInfo } from '@/lib/sourceLabel'
import { formatClock, normalizePurpose, outlineHref, practiceKindLabels } from '@/views/library/writingSpaces'
import { sameSession, sessionKey } from '@/views/library/sessionIdentity'
import { clearDraft, loadDraft, storeDraft } from './editorDrafts'
import { attachScopeLabel, buildFullAttach, buildSelectionAttach, composeAttachMessage } from './attachBlock'
import { decidePassageSave, normalizePassageSource } from './passageSave'

const props = withDefaults(defineProps<{
  resource: {
    id: string
    kind: string
    title: string
    purpose?: string | null
    href?: string
  }
  variant?: 'global' | 'chinese'
}>(), { variant: 'global' })

const isChineseVariant = computed(() => props.variant === 'chinese')

const emit = defineEmits<{
  close: []
  saved: [update: { id: string; title: string; summary: string; updatedAt: string }]
  deleted: [id: string]
}>()

const router = useRouter()
const coachStore = useCoachStore()
const wenshu = useWenshuMe()
const ownerKey = sessionKey()
const isPassage = computed(() => props.resource.id.startsWith('wenshu-passage:'))
const passageId = computed(() => props.resource.id.slice('wenshu-passage:'.length))

const title = ref(props.resource.title)
const content = ref('')
const sourceNote = ref('')
const loading = ref(true)
const loadError = ref('')
const known = ref(true)
const saving = ref(false)
const saveError = ref('')
const notice = ref('')
const conflict = ref(false)
const pendingSave = ref(false)
const gone = ref(false)
const savedAt = ref('')
const deleteArmed = ref(false)
const pane = ref<'content' | 'coach'>('content')
const suggestion = ref<{ text: string; kind: 'coach' | 'rev' } | null>(null)
const undo = ref<{ before: string; after: string } | null>(null)
const revAdopted = ref(false)
const revPrevText = ref('')
const coachHint = ref('')
const purpose = ref<WritingPracticeKind | null>(normalizePurpose(props.resource.purpose))
let passage: WenshuMyPassage | null = null
let payloadMeta: { source: string; metadata: Record<string, unknown> } = { source: '', metadata: {} }

const ATTACH_LIMIT = 1500

interface Baseline {
  title: string
  content: string
  sourceNote: string
  updatedAt: string
}

const baseline = ref<Baseline>({ title: '', content: '', sourceNote: '', updatedAt: '' })

const purposeLabel = computed(() => (purpose.value ? practiceKindLabels[purpose.value] : '写作练习'))
const eyebrowText = computed(() => (isPassage.value ? '我的练习 · 语段仿写' : `我的练习 · ${purposeLabel.value}`))
const displayTitle = computed(() => (isPassage.value ? content.value.trim().slice(0, 24) || '我的语段' : title.value))

const dirty = computed(() =>
  (isPassage.value ? false : title.value.trim() !== baseline.value.title)
  || content.value !== baseline.value.content
  || (isPassage.value ? sourceNote.value.trim() !== baseline.value.sourceNote : false),
)

const warnText = computed(() => {
  if (loadError.value) return ''
  if (!known.value) {
    return '格式无法识别，暂不能编辑'
  }
  if (purpose.value === 'outline') {
    return '导图结构去提纲步骤改'
  }
  return ''
})

const savedAtLabel = computed(() => (savedAt.value ? formatClock(savedAt.value) : ''))

function buildSourceInfo(): SourceInfo {
  const base = describeSource(isPassage.value ? passage?.source ?? '' : payloadMeta.source)
  if (isPassage.value) {
    const note = sourceNote.value.trim()
    return {
      ...base,
      label: note || '还没写出处说明',
      detail: '源备注，去语段页管理',
      href: passageId.value ? passageJumpHref(passageId.value) : null,
      actionLabel: '去语段页打开',
    }
  }
  if (purpose.value === 'outline') {
    return {
      ...base,
      href: outlineHref(props.resource.id),
      actionLabel: '打开大纲导图',
    }
  }
  return base
}

const sourceInfo = computed<SourceInfo>(() => buildSourceInfo())

const errorText = computed(() => loadError.value || saveError.value)

function applyBaseline(titleValue: string, contentValue: string, sourceValue: string, updatedAt: string) {
  baseline.value = { title: titleValue, content: contentValue, sourceNote: sourceValue, updatedAt }
}

function restoreDraft() {
  const draft = loadDraft(ownerKey, props.resource.id)
  if (!draft) return
  const differs = draft.content !== baseline.value.content
    || draft.title.trim() !== baseline.value.title
    || draft.sourceNote.trim() !== baseline.value.sourceNote
  if (!differs) {
    clearDraft(ownerKey, props.resource.id)
    return
  }
  if (draft.title) title.value = draft.title
  content.value = draft.content
  if (isPassage.value) sourceNote.value = draft.sourceNote
  notice.value = '上次没保存的改动已经恢复，确认后点「保存修改」。'
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    if (isPassage.value) {
      await wenshu.ensure()
      if (!alive || identityDropped()) return
      const found = meState.me.myPassages.find((item) => item.id === passageId.value) ?? null
      if (!found) throw new Error('这条语段已经不在了，可能被删掉了。')
      passage = found
      purpose.value = 'imitation'
      content.value = found.text
      sourceNote.value = found.source ?? ''
      applyBaseline('', found.text, (found.source ?? '').trim(), String(found.at ?? ''))
    } else {
      const detail = await fetchLibraryItem(props.resource.id)
      if (!alive || identityDropped()) return
      const raw = detail.payload ?? {}
      const kind = normalizePurpose(detail.purpose) ?? normalizePurpose(raw.kind)
      purpose.value = kind
      const body = typeof raw.content === 'string' ? raw.content : ''
      known.value = kind !== null && body.length > 0
      title.value = detail.title
      content.value = body
      payloadMeta = {
        source: typeof raw.source === 'string' ? raw.source : '',
        metadata: raw.metadata && typeof raw.metadata === 'object' ? raw.metadata as Record<string, unknown> : {},
      }
      applyBaseline(detail.title, body, '', detail.updatedAt)
    }
    restoreDraft()
    if (isPassage.value && passage?.rev) {
      suggestion.value = { text: passage.rev.t, kind: 'rev' }
      notice.value = notice.value || '这条有一份 AI 改后稿，先看看，采纳与否都由你决定。'
    }
  } catch (cause) {
    known.value = false
    loadError.value = cause instanceof Error ? cause.message : '这条内容没读到，请重试。'
  } finally {
    loading.value = false
  }
}

async function retryLoad() {
  if (loading.value) return
  loadError.value = ''
  saveError.value = ''
  gone.value = false
  known.value = true
  await load()
  if (alive && coachContext.value === null) buildCoachContext()
}

let draftTimer: ReturnType<typeof setTimeout> | null = null
const draftPersistFailed = ref(false)
const copied = ref(false)
let copiedTimer: ReturnType<typeof setTimeout> | null = null

watch([title, content, sourceNote], () => {
  if (undo.value && content.value !== undo.value.after) undo.value = null
  if (!dirty.value) {
    draftPersistFailed.value = false
    return
  }
  if (draftTimer) clearTimeout(draftTimer)
  draftTimer = setTimeout(() => {
    draftTimer = null
    draftPersistFailed.value = !storeDraft(ownerKey, props.resource.id, {
      title: title.value,
      content: content.value,
      sourceNote: sourceNote.value,
    })
  }, 300)
})

async function copyContent() {
  let ok = false
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(content.value)
      ok = true
    } else {
      const ta = document.createElement('textarea')
      ta.value = content.value
      ta.style.position = 'fixed'
      ta.style.opacity = '0'
      document.body.appendChild(ta)
      ta.select()
      ok = document.execCommand('copy')
      ta.remove()
    }
  } catch {
    ok = false
  }
  copied.value = ok
  if (copiedTimer) clearTimeout(copiedTimer)
  copiedTimer = setTimeout(() => {
    copied.value = false
    copiedTimer = null
  }, 1600)
}

let alive = true
let requestGen = 0
let prevActiveId: string | null = null

function stale(gen: number): boolean {
  return !alive || gen !== requestGen
}

function identityDropped(): boolean {
  return !sameSession(ownerKey)
}

function afterSaveWriteback(snap: { title: string; content: string; sourceNote: string }, saved: { title: string; content: string; sourceNote: string; updatedAt: string }) {
  applyBaseline(saved.title, saved.content, saved.sourceNote, saved.updatedAt)
  const untouched = title.value.trim() === snap.title && content.value === snap.content
    && (isPassage.value ? sourceNote.value.trim() === snap.sourceNote : true)
  if (untouched) {
    if (!isPassage.value) title.value = saved.title
    content.value = saved.content
    if (isPassage.value) sourceNote.value = saved.sourceNote
    clearDraft(ownerKey, props.resource.id)
    draftPersistFailed.value = false
  } else {
    draftPersistFailed.value = !storeDraft(ownerKey, props.resource.id, { title: title.value, content: content.value, sourceNote: sourceNote.value })
  }
  savedAt.value = saved.updatedAt
  conflict.value = false
  pendingSave.value = false
  saveError.value = ''
  revAdopted.value = false
  revPrevText.value = ''
  emit('saved', {
    id: props.resource.id,
    title: saved.title || displayTitle.value,
    summary: saved.content.slice(0, 180),
    updatedAt: saved.updatedAt,
  })
}

async function save(overwrite?: boolean) {
  const force = overwrite === true
  if (saving.value || gone.value || !known.value || (!dirty.value && !force)) return
  const snap = {
    title: title.value.trim(),
    content: content.value,
    sourceNote: sourceNote.value.trim(),
  }
  if (!isPassage.value && !snap.title) {
    saveError.value = '标题不能为空。'
    return
  }
  if (!snap.content.trim()) {
    saveError.value = '正文不能为空。'
    return
  }
  if (snap.content.length > 100000) {
    saveError.value = '正文太长了，最多 10 万字，先拆开保存。'
    return
  }
  const gen = ++requestGen
  saving.value = true
  saveError.value = ''
  conflict.value = false
  try {
    if (isPassage.value) await savePassage(gen, snap, force)
    else await savePractice(gen, snap)
  } catch (cause) {
    if (stale(gen)) return
    if (identityDropped()) {
      saveError.value = '账号已切换，这次改动没有保存，稿子还在编辑器里。'
      return
    }
    if (cause instanceof ApiError && cause.status === 409) {
      conflict.value = true
      saveError.value = '这条在别处改过。为了不覆盖那边的改动，这次没保存，你的稿子还在编辑器里。'
    } else {
      saveError.value = cause instanceof Error ? cause.message : '保存失败，请重试，稿子还在编辑器里。'
    }
  } finally {
    if (!stale(gen)) saving.value = false
  }
}

async function savePractice(gen: number, snap: { title: string; content: string; sourceNote: string }) {
  const kind = purpose.value
  if (kind === null) throw new Error('这条练习的类型没法识别，不能保存。')
  const result = await saveWritingPractice({
    id: props.resource.id,
    title: snap.title,
    kind,
    content: snap.content,
    source: payloadMeta.source || undefined,
    metadata: payloadMeta.metadata,
    updatedAt: baseline.value.updatedAt,
  })
  if (stale(gen)) return
  if (identityDropped()) {
    saveError.value = '账号已切换，这次改动没有保存，稿子还在编辑器里。'
    return
  }
  payloadMeta = { source: result.source ?? '', metadata: result.metadata ?? {} }
  afterSaveWriteback(snap, {
    title: result.title,
    content: result.content,
    sourceNote: '',
    updatedAt: result.updatedAt,
  })
}

async function savePassage(gen: number, snap: { title: string; content: string; sourceNote: string }, overwrite: boolean) {
  const id = passageId.value
  const entry = meState.me.myPassages.find((item) => item.id === id) ?? null
  const decision = decidePassageSave({
    entry,
    baseline: { text: baseline.value.content, source: baseline.value.sourceNote },
    desired: { text: snap.content, source: snap.sourceNote },
  })
  if (decision === 'missing') {
    gone.value = true
    saveError.value = '这条语段已经不在了（可能已被删除），没法再保存。稿子还在编辑器里，可以复制正文带走。'
    return
  }
  if (decision === 'conflict' && !overwrite) {
    conflict.value = true
    saveError.value = '这条语段在别处改过。为了不覆盖那边的改动，这次没保存，你的稿子还在编辑器里。'
    return
  }
  const sourceValue = normalizePassageSource(snap.sourceNote)
  mutateMe((me) => {
    const index = me.myPassages.findIndex((item) => item.id === id)
    const prev = index >= 0 ? me.myPassages[index] : undefined
    if (prev === undefined) return
    me.myPassages[index] = {
      ...prev,
      text: snap.content,
      source: sourceValue,
      at: Date.now(),
      rev: revAdopted.value ? null : prev.rev ?? null,
      prev: revAdopted.value ? (revPrevText.value || prev.prev) : prev.prev,
    }
  })
  const persisted = await flushWenshuMe()
  if (stale(gen)) return
  if (identityDropped()) {
    saveError.value = '账号已切换，这次改动没有保存，稿子还在编辑器里。'
    return
  }
  if (!persisted) {
    pendingSave.value = true
    saveError.value = '这次没保存成功，改动还在编辑器里，点「重试保存」再试。'
    return
  }
  const saved = meSavedEntry(id)
  afterSaveWriteback(snap, {
    title: '',
    content: snap.content,
    sourceNote: (saved?.source ?? snap.sourceNote).trim(),
    updatedAt: String(saved?.at ?? Date.now()),
  })
  passage = saved ?? passage
}

function meSavedEntry(id: string): WenshuMyPassage | null {
  return meState.me.myPassages.find((item) => item.id === id) ?? null
}

async function overwriteWithMine() {
  if (saving.value) return
  saveError.value = ''
  if (isPassage.value) {
    conflict.value = false
    await save(true)
    return
  }
  const gen = ++requestGen
  saveError.value = ''
  try {
    const fresh = await fetchWritingPractice(props.resource.id)
    if (stale(gen)) return
    baseline.value = { ...baseline.value, updatedAt: fresh.updatedAt }
    conflict.value = false
  } catch (cause) {
    if (stale(gen)) return
    saveError.value = cause instanceof Error ? cause.message : '没拿到最新版本号，请再试一次。'
    return
  }
  await save()
}

async function takeLatest() {
  if (saving.value) return
  if (!window.confirm('这会放弃编辑器里没保存的改动，换成最新正文。确定吗？')) return
  if (isPassage.value) {
    await wenshu.ensure()
    if (!alive) return
    const entry = meState.me.myPassages.find((item) => item.id === passageId.value) ?? null
    if (entry === null) {
      gone.value = true
      saveError.value = '这条语段已经不在了（可能已被删除）。稿子还在编辑器里，可以复制正文带走。'
      return
    }
    passage = entry
    content.value = entry.text
    sourceNote.value = entry.source ?? ''
    applyBaseline('', entry.text, (entry.source ?? '').trim(), String(entry.at ?? ''))
    clearDraft(ownerKey, props.resource.id)
    conflict.value = false
    saveError.value = ''
    notice.value = '已换成最新正文。'
    return
  }
  const gen = ++requestGen
  try {
    const fresh = await fetchWritingPractice(props.resource.id)
    if (stale(gen)) return
    title.value = fresh.title
    content.value = fresh.content
    payloadMeta = { source: fresh.source ?? '', metadata: fresh.metadata ?? {} }
    applyBaseline(fresh.title, fresh.content, '', fresh.updatedAt)
    clearDraft(ownerKey, props.resource.id)
    conflict.value = false
    saveError.value = ''
    notice.value = '已换成服务端最新的正文。'
  } catch (cause) {
    if (stale(gen)) return
    saveError.value = cause instanceof Error ? cause.message : '最新正文没读到，请重试。'
  }
}

async function remove() {
  if (saving.value || isPassage.value) return
  if (!deleteArmed.value) {
    deleteArmed.value = true
    return
  }
  const gen = ++requestGen
  try {
    await deleteLibraryItem(props.resource.id)
    if (stale(gen)) return
    if (identityDropped()) {
      saveError.value = '账号已切换，删除结果不再回写。'
      return
    }
    clearDraft(ownerKey, props.resource.id)
    emit('deleted', props.resource.id)
  } catch (cause) {
    if (stale(gen)) return
    saveError.value = cause instanceof Error ? cause.message : '删除失败，请重试。'
    deleteArmed.value = false
  }
}

function unwrapFences(text: string): string {
  const trimmed = text.trim()
  const matched = /^```[a-zA-Z]*\n([\s\S]*?)\n```$/.exec(trimmed)
  return matched ? matched[1] ?? trimmed : trimmed
}

function onSuggest(text: string) {
  suggestion.value = { text: unwrapFences(text), kind: 'coach' }
  pane.value = 'content'
  notice.value = '教练给了一版建议，先对比看看；不点「替换正文」，你的稿子不会变。'
}

function replaceWithSuggestion() {
  const current = suggestion.value
  if (!current) return
  const before = content.value
  if (current.kind === 'rev') {
    revAdopted.value = true
    revPrevText.value = before
  }
  undo.value = { before, after: current.text }
  content.value = current.text
  suggestion.value = null
}

function appendSuggestion() {
  const current = suggestion.value
  if (!current) return
  content.value = [content.value.trimEnd(), current.text].filter(Boolean).join('\n\n')
  suggestion.value = null
}

function undoReplace() {
  if (!undo.value || content.value !== undo.value.after) return
  content.value = undo.value.before
  if (revAdopted.value) {
    revAdopted.value = false
    revPrevText.value = ''
  }
  undo.value = null
}

function askQuestion(text: string) {
  coachHint.value = ''
  const draft = coachDraft(coachStore, coachStore.activeId)
  draft.text = [draft.text.trimEnd(), text].filter(Boolean).join('\n\n')
}

type AttachScope = { mode: 'full' } | { mode: 'selection'; text: string }

const SEND_LIMIT = 2000
const attachScope = ref<AttachScope | null>(null)
let sharedContent = ''
let pendingShared: string | null = null

const attachLabel = computed(() => {
  const scope = attachScope.value
  if (!scope) return ''
  return scope.mode === 'full'
    ? attachScopeLabel('full', content.value.trim().length)
    : attachScopeLabel('selection', scope.text.trim().length)
})

function setAttachFull() {
  if (!content.value.trim()) {
    coachHint.value = '正文还是空的，先写点什么再带给教练。'
    return
  }
  attachScope.value = { mode: 'full' }
  coachHint.value = ''
}

function setAttachSelection() {
  const text = editorRef.value?.selection().text.trim() ?? ''
  if (!text) {
    coachHint.value = '先在「源码」或「并排」模式里选中一段，再点这个按钮。'
    return
  }
  attachScope.value = { mode: 'selection', text }
  coachHint.value = ''
}

function clearAttach() {
  attachScope.value = null
}

function beforeSend(text: string): string | false | null {
  const body = content.value
  const scope = attachScope.value
  if (scope) {
    attachScope.value = null
    const block = scope.mode === 'full'
      ? buildFullAttach(body, text, SEND_LIMIT, ATTACH_LIMIT)
      : buildSelectionAttach(scope.text, text, SEND_LIMIT, ATTACH_LIMIT)
    if (block === null) {
      coachHint.value = '这条消息加上稿子会超长，先精简问题，或改用「带选中段落」。这条没有发出去。'
      return false
    }
    pendingShared = body
    return composeAttachMessage(block, text)
  }
  if (!known.value || body.trim() === '' || body === sharedContent) return null
  const bodyLen = body.trim().length
  const probe = buildFullAttach(body, text, SEND_LIMIT, ATTACH_LIMIT)
  if (probe === null) {
    const sendBare = window.confirm(
      `正文从上次给教练看之后改过（现在 ${bodyLen} 字），但这条消息塞不下稿子了。\n\n确定＝不带稿子直接发（教练基于之前看到的稿子回答）；\n取消＝先不发，回去精简问题或改用「带选中段落」。`,
    )
    if (!sendBare) {
      coachHint.value = '这条没发出去。稿子塞不下，可以精简问题，或改用「带选中段落」。'
      return false
    }
    pendingShared = body
    return null
  }
  const scopeText = probe.truncated
    ? `开头 ${probe.carry} 字（共 ${bodyLen} 字，并注明后面还有）`
    : `全文 ${bodyLen} 字`
  const ok = window.confirm(
    `正文从上次给教练看之后改过（现在 ${bodyLen} 字），这条消息里还没有最新稿子。\n\n确定＝把最新正文（${scopeText}）随这条消息附上；\n取消＝只发这条消息，教练基于之前看到的稿子回答。`,
  )
  if (!ok) {
    pendingShared = body
    return null
  }
  pendingShared = body
  return composeAttachMessage(probe, text)
}

function onSent(ok: boolean) {
  if (ok && pendingShared !== null) sharedContent = pendingShared
  pendingShared = null
}

const editorRef = ref<{ selection: () => { text: string; start: number; end: number } } | null>(null)

const coachContext = ref<CoachContext | null>(null)

function buildCoachContext() {
  const body = content.value
  const contextBody = body.trim() === ''
    ? ''
    : body.length <= 2000
      ? body
      : `（稿子共 ${body.length} 字，超过一次能带的量。让学生用「带上全文」或「带选中段落」把要改的部分发过来。）`
  coachContext.value = {
    subject: 'chinese',
    title: displayTitle.value || '我的练习',
    source: `个人空间 · ${isPassage.value ? '语段仿写' : purposeLabel.value}`,
    content: contextBody,
  }
}

function onBeforeUnload(e: BeforeUnloadEvent) {
  if (!dirty.value) return
  e.preventDefault()
  e.returnValue = ''
}

function requestClose() {
  if (saving.value && draftPersistFailed.value) {
    if (!window.confirm('正在保存，离开不会中断保存。但本机草稿没存上（浏览器存储可能满了），没保存的改动关闭后会丢，建议先点「复制正文」。现在离开？')) return
  } else if (saving.value) {
    if (!window.confirm('正在保存，离开不会中断保存，没存上的改动会留在本机草稿。现在离开？')) return
  } else if (dirty.value && draftPersistFailed.value) {
    if (!window.confirm('这条还没保存，本机草稿也没存上（浏览器存储可能满了）。关闭后这些改动会丢，建议先点「复制正文」再关。确定关闭？')) return
  } else if (dirty.value) {
    if (!window.confirm('这条还没保存。稿子会留在本机草稿里，下次打开能继续写。现在关闭？')) return
  }
  emit('close')
}

function openSource() {
  const href = sourceInfo.value.href
  if (!href) return
  if (dirty.value && !window.confirm('跳去出处前，没保存的稿子会留在本机草稿里。现在去看？')) return
  emit('close')
  void router.push(href)
}

onMounted(() => {
  prevActiveId = coachStore.activeId
  if (coachStore.drawerOpen) coachStore.closeDrawer()
  window.addEventListener('beforeunload', onBeforeUnload)
  void load().then(() => {
    if (alive) buildCoachContext()
  })
})

onBeforeUnmount(() => {
  alive = false
  requestGen++
  window.removeEventListener('beforeunload', onBeforeUnload)
  if (draftTimer) clearTimeout(draftTimer)
  if (copiedTimer) clearTimeout(copiedTimer)
  if (dirty.value) {
    void storeDraft(ownerKey, props.resource.id, { title: title.value, content: content.value, sourceNote: sourceNote.value })
  }
  coachStore.invalidatePrepares()
  if (prevActiveId && coachStore.activeId !== prevActiveId && coachStore.conversations.some((item) => item.id === prevActiveId)) {
    coachStore.selectConversation(prevActiveId)
  }
})
</script>

<template>
  <Teleport to="body">
    <div v-if="loading" class="fixed inset-0 z-[60] flex flex-col bg-paper" role="region" aria-label="全屏编辑">
      <div class="flex flex-1 items-center justify-center px-6">
        <div v-if="isChineseVariant" class="flex flex-col items-center gap-2">
          <ChineseOvenLoader />
          <p class="text-center text-2xs text-ink-faint">正在读取这条内容…</p>
        </div>
        <div v-else class="w-full max-w-xl"><Skeleton :lines="5" /><p class="mt-3 text-center text-2xs text-ink-faint">正在读取这条内容…</p></div>
      </div>
    </div>
  </Teleport>
  <MarkdownEditor
    v-if="!loading"
    ref="editorRef"
    :open="true"
      :title="displayTitle"
      :content="content"
      :eyebrow="eyebrowText"
      :title-editable="!isPassage && known"
      :warn="warnText"
      :notice="notice"
      :error="errorText"
      :source="sourceInfo"
      :saving="saving"
      :saved-label="savedAtLabel"
      :dirty="dirty"
      :editable="known"
      :pane="pane"
      @update:pane="pane = $event"
      @update:title="title = $event"
      @update:content="content = $event"
      @save="save"
      @close="requestClose"
      @open-source="openSource"
    >
      <template #chips>
        <span class="chip hidden h-8 shrink-0 border border-chinese/25 bg-chinese/[0.05] text-chinese sm:inline-flex">{{ isPassage ? '语段仿写' : purposeLabel }}</span>
        <span v-if="purpose === 'outline'" class="chip hidden h-8 shrink-0 border border-warn/30 bg-warn/[0.06] text-warn sm:inline-flex">导图同步</span>
        <span v-if="pendingSave" class="chip hidden h-8 shrink-0 border border-danger/30 bg-danger/[0.06] text-danger sm:inline-flex">未存上</span>
      </template>

      <template #top>
        <div v-if="loadError" class="rounded-xl border border-danger/30 bg-danger/[0.04] p-3.5">
          <p class="text-xs font-medium text-ink">这条内容没读到</p>
          <p class="mt-1 text-2xs leading-5 text-ink-soft">没加载成功就不能改写，避免写坏数据。可以重新读取，或先返回。</p>
          <div class="mt-2.5 flex flex-wrap gap-2">
            <button type="button" class="btn-ink min-h-9 px-3 text-xs" :disabled="loading" @click="retryLoad"><RefreshCw class="size-3.5" />重新读取</button>
            <button type="button" class="btn-ghost min-h-9 px-3 text-xs" @click="requestClose">返回</button>
          </div>
        </div>
        <div v-if="gone" class="rounded-xl border border-danger/30 bg-danger/[0.04] p-3.5">
          <p class="text-xs font-medium text-ink">这条已经不在了</p>
          <p class="mt-1 text-2xs leading-5 text-ink-soft">原条目可能已被删除，不会替你重建。稿子还在编辑器里，可以复制正文带走。</p>
          <button type="button" class="btn-soft mt-2.5 min-h-9 px-3 text-xs" @click="copyContent">{{ copied ? '已复制' : '复制正文' }}</button>
        </div>
        <div v-if="dirty && draftPersistFailed" class="rounded-xl border border-danger/30 bg-danger/[0.04] p-3.5">
          <p class="text-xs font-medium text-ink">本机草稿没存上</p>
          <p class="mt-1 text-2xs leading-5 text-ink-soft">浏览器存储可能满了。改动还在编辑器里，别刷新页面；先复制一份保存。</p>
          <button type="button" class="btn-soft mt-2.5 min-h-9 px-3 text-xs" @click="copyContent">{{ copied ? '已复制' : '复制正文' }}</button>
        </div>
        <div v-if="undo && content === undo.after" class="flex items-center gap-2 rounded-xl border border-line bg-surface px-3.5 py-2 text-2xs text-ink-soft">
          <span>已用建议替换了正文，原来的稿子还能撤回来。</span>
          <button type="button" class="btn-ghost min-h-8 px-2.5 text-xs" @click="undoReplace"><Undo2 class="size-3.5" />撤销替换</button>
        </div>
        <div v-if="suggestion" class="rounded-xl border border-warn/30 bg-warn/[0.04] p-3.5">
          <p class="flex items-center gap-1.5 text-xs font-medium text-ink">
            <Sparkles class="size-3.5 text-brand" aria-hidden="true" />
            {{ suggestion.kind === 'rev' ? 'AI 改后稿（你的正文还没动）' : 'AI 修改建议（你的正文还没动）' }}
          </p>
          <div class="mt-2 max-h-56 overflow-y-auto overscroll-contain rounded-lg border border-line bg-paper p-3">
            <MarkdownPreview :source="suggestion.text" />
          </div>
          <div class="mt-2.5 flex flex-wrap gap-2">
            <button type="button" class="btn-ink min-h-9 px-3 text-xs" :disabled="saving" @click="replaceWithSuggestion">替换正文</button>
            <button type="button" class="btn-soft min-h-9 px-3 text-xs" :disabled="saving" @click="appendSuggestion">接到末尾</button>
            <button type="button" class="btn-ghost min-h-9 px-3 text-xs" @click="suggestion = null">先不采用</button>
          </div>
        </div>
        <div v-if="conflict" class="rounded-xl border border-danger/30 bg-danger/[0.04] p-3.5">
          <p class="text-xs font-medium text-ink">{{ isPassage ? '这条语段在别处改过' : '这条在别处改过' }}</p>
          <p class="mt-1 text-2xs leading-5 text-ink-soft">你的稿子还在编辑器里。想保留就用你的稿覆盖；想看那边改了什么就载入最新。</p>
          <div class="mt-2.5 flex flex-wrap gap-2">
            <button type="button" class="btn-ink min-h-9 px-3 text-xs" :disabled="saving" @click="overwriteWithMine"><RefreshCw class="size-3.5" />用我的稿覆盖保存</button>
            <button type="button" class="btn-ghost min-h-9 px-3 text-xs" :disabled="saving" @click="takeLatest">放弃我的改动，载入最新</button>
          </div>
        </div>
        <div v-if="pendingSave && !conflict" class="rounded-xl border border-line bg-surface px-3.5 py-2.5">
          <button type="button" class="btn-soft min-h-9 px-3 text-xs" :disabled="saving" @click="save()"><RefreshCw class="size-3.5" />重试保存</button>
        </div>
      </template>

      <template #meta>
        <div v-if="isPassage" class="space-y-3">
          <div>
            <label for="passage-source-note" class="label">出处说明</label>
            <input
              id="passage-source-note"
              v-model="sourceNote"
              class="input min-h-10"
              maxlength="120"
              placeholder="例如：2024 新高考 I 卷范文，或「我写的」"
            />
            <p class="mt-1 text-2xs text-ink-faint">这条仿写是照着哪段原文练的？核对或改一下，方便以后回看。</p>
          </div>
          <div v-if="passage" class="grid gap-2 text-2xs leading-6 text-ink-soft sm:grid-cols-2">
            <p v-if="passage.frame"><span class="text-ink-faint">骨架：</span>{{ passage.frame }}</p>
            <p v-if="passage.hint"><span class="text-ink-faint">提示：</span>{{ passage.hint }}</p>
          </div>
          <p v-if="passage?.themes?.length" class="flex flex-wrap gap-1.5">
            <span v-for="t in passage.themes" :key="t" class="chip h-7 border border-line text-2xs text-ink-soft">{{ t }}</span>
          </p>
        </div>
        <button
          v-else-if="!isPassage && resource.id && known"
          type="button"
          class="btn-ghost min-h-10 w-full text-danger"
          :disabled="saving"
          @click="remove"
        >
          <Trash2 class="size-4" />{{ deleteArmed ? '再次点击，确认删除' : '删除这条' }}
        </button>
      </template>

      <template #coach>
        <div class="flex h-full min-h-0 flex-col">
          <div class="shrink-0 rounded-xl border border-line bg-surface p-3">
            <p class="text-2xs text-ink-faint">把稿子给教练：带上哪部分由你决定，随消息一起发</p>
            <div class="mt-2 flex flex-wrap gap-1.5">
              <button type="button" class="btn-soft min-h-9 px-3 text-xs" :disabled="saving" @click="setAttachFull">带上全文</button>
              <button type="button" class="btn-soft min-h-9 px-3 text-xs" :disabled="saving" @click="setAttachSelection">带选中段落</button>
            </div>
            <p v-if="attachLabel" class="mt-1.5 flex items-center gap-1.5">
              <span class="chip h-8 max-w-full gap-1.5 border border-brand/30 bg-brand/[0.06] pl-3 pr-1.5 text-brand">
                <span class="min-w-0 truncate text-2xs">{{ attachLabel }}</span>
                <button type="button" class="grid h-5 w-5 shrink-0 place-items-center rounded-full text-ink-faint transition-colors hover:bg-ink/[0.06] hover:text-ink" aria-label="不附带稿子" @click="clearAttach">
                  <X class="h-3 w-3" aria-hidden="true" />
                </button>
              </span>
            </p>
            <div class="mt-1.5 flex flex-wrap gap-1.5">
              <button type="button" class="min-h-9 rounded-full border border-line bg-paper px-3 py-1.5 text-2xs text-ink-soft transition-colors hover:bg-sand/60 hover:text-ink" @click="askQuestion('先只指出这段最值得改的一处，别急着改写。')">先只指出问题</button>
              <button type="button" class="min-h-9 rounded-full border border-line bg-paper px-3 py-1.5 text-2xs text-ink-soft transition-colors hover:bg-sand/60 hover:text-ink" @click="askQuestion('给一版更顺的修改，保持我的意思。')">给一版修改</button>
              <button type="button" class="min-h-9 rounded-full border border-line bg-paper px-3 py-1.5 text-2xs text-ink-soft transition-colors hover:bg-sand/60 hover:text-ink" @click="askQuestion('帮我换个更好的开头。')">换个更好的开头</button>
            </div>
            <p v-if="coachHint" class="mt-1.5 text-2xs leading-5 text-warn" role="status">{{ coachHint }}</p>
          </div>
          <div class="mt-2 min-h-0 flex-1">
            <CoachPanel
              v-if="coachContext"
              :key="`coach-${resource.id}`"
              variant="embed"
              :chinese="isChineseVariant"
              :context="coachContext"
              suggestable
              :before-send="beforeSend"
              @suggest="onSuggest"
              @sent="onSent"
            />
          </div>
        </div>
      </template>
  </MarkdownEditor>
</template>
