<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ClipboardCheck,
  Download,
  ExternalLink,
  FileText,
  Link2,
  LoaderCircle,
  LogIn,
  Plus,
  RefreshCw,
  Save,
  Sparkles,
  Upload,
} from 'lucide-vue-next'
import { ApiError, isSessionExpired, loginAgain } from '@/api/client'
import { useMock } from '@/lib/mode'
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'
import MathContent from '@/components/math/MathContent.vue'
import { renderMathContent } from '@/components/math/MathContent'
import MathBankContract from '@/components/math/MathBankContract.vue'
import { useAuthStore } from '@/stores/auth'
import { useCoachStore } from '@/stores/coach'
import {
  effortSelectable,
  loadCoachModels,
  reasoningAvailable,
  thinkingToggleAvailable,
} from '@/components/coach/coachControls'
import {
  applyIntakeDraft,
  claimIntakeSubmission,
  createIntakeDraft,
  extractIntakeDrafts,
  fetchIntakeCapture,
  intakeDownloadPath,
  listIntakeCaptures,
  listIntakeDrafts,
  listIntakeSubmissions,
  ocrIntakeCapture,
  previewIntakeDraft,
  readIntakeCapture,
  readIntakeDraft,
  submitIntakeDraft,
  updateIntakeDraft,
  uploadIntakeCapture,
  withdrawIntakeDraft,
  type IntakeCapture,
  type IntakeDraftDetail,
  type IntakeDraftSummary,
  type IntakeLicense,
  type IntakePreviewReport,
  type IntakeReceipt,
  type IntakeReportSummary,
  type IntakeSubmission,
} from '@/api/mathIntake'
import {
  applyBlockedReason,
  applySourceLicense,
  buildAiRequest,
  buildIntakeContextContent,
  canApply,
  canOverwriteEditor,
  captureSelectionIssue,
  captureStatusText,
  draftEditable,
  draftStatusLabel,
  editorFingerprint,
  metadataGaps,
  newRevision,
  normalizeIntakeUrl,
  normalizeMathSource,
  parseRecordsText,
  previewIsStale,
  reasoningPayload,
  recordAnswerView,
  answerLooksUnknown,
  recordDifficultyBasis,
  recordExplanationView,
  recordGaps,
  recordSourceView,
  recordSummary,
  revisionValid,
  serializeRecords,
  submissionStateLabel,
  submitBlockedReason,
  upsertById,
  uploadSizeIssue,
  valuePreview,
  withdrawBlockedReason,
  OCR_ERROR_NONE,
  ocrErrorClear,
  ocrErrorFor,
  ocrErrorSet,
  type OcrErrorState,
  type SaveSnapshot,
} from './mathIntake'

const UPLOAD_ACCEPT = '.pdf,.txt,.md,.json,.tex,.png,.jpg,.jpeg,.webp,.html'

const LICENSE_OPTIONS: { value: IntakeLicense | ''; label: string }[] = [
  { value: '', label: '未知 / 未确认' },
  { value: 'CC BY 4.0', label: 'CC BY 4.0' },
  { value: 'CC BY-SA 4.0', label: 'CC BY-SA 4.0' },
  { value: 'public-domain', label: '公有领域' },
  { value: 'permission-granted', label: '已获授权' },
]

const SUMMARY_LABELS: { key: keyof IntakeReportSummary; label: string }[] = [
  { key: 'total', label: '共' },
  { key: 'create', label: '新增' },
  { key: 'update', label: '更新' },
  { key: 'skip', label: '跳过' },
  { key: 'conflict', label: '冲突' },
  { key: 'invalid', label: '不合法' },
  { key: 'needs_review', label: '待复核' },
  { key: 'unknown_answer', label: '答案未知' },
  { key: 'unknown_score', label: '分值未知' },
  { key: 'estimated_difficulty', label: '难度估算' },
  { key: 'pending_figures', label: '图待补' },
]

const ACTION_LABELS: Record<string, string> = { create: '新增', update: '更新', skip: '跳过', conflict: '冲突' }

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const coach = useCoachStore()

let accountEpoch = 0
let draftEpoch = 0

const captures = ref<IntakeCapture[]>([])
const capturesLoading = ref(false)
const capturesError = ref('')
const captureUrl = ref('')
const captureBusy = ref(false)
const captureError = ref('')
const uploadBusy = ref(false)
const uploadError = ref('')
const uploadInput = ref<HTMLInputElement | null>(null)
const selectedCaptureIds = ref<number[]>([])
const textBusyId = ref<number | null>(null)
const textError = ref('')
const ocrBusyId = ref<number | null>(null)
const ocrError = ref<OcrErrorState>({ ...OCR_ERROR_NONE })

const extractTitle = ref('')
const extractRevision = ref(newRevision())
const extractQuery = ref('')
const extractYear = ref<number | null>(null)
const extractPaper = ref('')
const extractPaperName = ref('')
const extractLicense = ref<IntakeLicense | ''>('')
const extractEvidence = ref('')
const extractBusy = ref(false)
const extractError = ref('')

const fillLicense = ref<IntakeLicense | ''>('')
const fillEvidence = ref('')
const fillError = ref('')
const fillNotice = ref('')

const aiGoal = ref('')

const drafts = ref<IntakeDraftSummary[]>([])
const draftsLoading = ref(true)
const draftsError = ref(false)
const needLogin = ref(false)
const current = ref<IntakeDraftDetail | null>(null)
const currentLoading = ref(false)
const currentError = ref('')
const titleText = ref('')
const revisionText = ref('')
const notesText = ref('')
const recordsText = ref('')
const saveBusy = ref(false)
const saveError = ref('')
const saveNotice = ref('')
const report = ref<IntakePreviewReport | null>(null)
const previewBusy = ref(false)
const previewError = ref('')
const confirmChecked = ref(false)
const applyBusy = ref(false)
const applyError = ref('')
const receipt = ref<IntakeReceipt | null>(null)

const pendingSwitch = ref<{ label: string; run: () => Promise<void> } | null>(null)

const submissions = ref<IntakeSubmission[]>([])
const submissionsLoading = ref(false)
const submissionsError = ref('')
const submitConfirm = ref(false)
const submitBusy = ref(false)
const submitError = ref('')
const withdrawBusy = ref(false)
const withdrawError = ref('')
const claimBusyId = ref<number | null>(null)
const claimError = ref('')

const extractMeta = computed(() => ({
  license: extractLicense.value === '' ? null : extractLicense.value,
  permission_evidence: extractEvidence.value,
  year: extractYear.value,
  paper: extractPaper.value,
  revision: extractRevision.value,
}))

const extractGaps = computed(() => metadataGaps(extractMeta.value))

const selectionIssue = computed(() => captureSelectionIssue(selectedCaptureIds.value.length))

const recordsParse = computed(() => parseRecordsText(recordsText.value))

const recordViews = computed(() => {
  if (!recordsParse.value.ok) return []
  return recordsParse.value.records.map((record) => {
    const summary = recordSummary(record)
    const stemText = typeof record.stem?.text === 'string' ? record.stem.text : ''
    const rawOptions = Array.isArray(record.stem?.options) ? record.stem.options : []
    const source = recordSourceView(record)
    const repoParts = [source.repo, source.repoCommit ? source.repoCommit.slice(0, 12) : null, source.file].filter(
      (part): part is string => typeof part === 'string' && part.trim() !== '',
    )
    const answer = recordAnswerView(record)
    const explanation = recordExplanationView(record)
    return {
      summary,
      tags: recordGaps(summary),
      stemText,
      options: rawOptions.map((option) => ({
        key: String(option.key ?? ''),
        text: typeof option.text === 'string'
          ? normalizeMathSource(option.text.replace(/\\(?:varnothing|emptyset)\b/g, '\\emptyset'))
          : '',
        hasFigure: option.figure !== null && option.figure !== undefined,
        figureReady: Boolean(option.figure) && option.figure?.status === 'ready',
      })),
      answer,
      explanation,
      unknownAnswer: answerLooksUnknown(record),
      source,
      repoLine: repoParts.join(' · '),
      difficultyBasis: recordDifficultyBasis(record),
    }
  })
})

const planViews = computed(() => {
  const bound = report.value
  if (!bound) return []
  return bound.plan.map((row) => ({
    ...row,
    diffs: row.diff.map((change) => {
      const before = valuePreview(change.before)
      const after = valuePreview(change.after)
      return {
        field: change.field,
        short: `${change.field}：${before.short} → ${after.short}`,
        before,
        after,
      }
    }),
  }))
})

const dirty = computed(() => {
  const item = current.value
  if (!item) return false
  return (
    titleText.value !== item.title ||
    revisionText.value !== item.revision ||
    notesText.value !== (item.notes ?? '') ||
    recordsText.value !== serializeRecords(item.records) ||
    selectedCaptureIds.value.join(',') !== item.capture_ids.join(',')
  )
})

const previewStale = computed(() => {
  const item = current.value
  if (!item) return true
  return previewIsStale(report.value, { id: item.id, version: item.version })
})

const gate = computed(() => ({
  isOwner: auth.isOwner,
  mockMode: useMock,
  confirmChecked: confirmChecked.value,
  unsaved: dirty.value,
  reportValid: report.value === null ? null : report.value.valid,
  preview: report.value,
  draft: current.value ? { id: current.value.id, version: current.value.version } : { id: 0, version: 0 },
}))

const applyReady = computed(() => canApply(gate.value))
const applyHint = computed(() => applyBlockedReason(gate.value))

const editorReadonly = computed(() => current.value !== null && !draftEditable(current.value))
const submissionLabel = computed(() => (current.value ? submissionStateLabel(current.value) : null))
const submitHint = computed(() =>
  current.value
    ? submitBlockedReason({
        submitted: current.value.submitted_at !== null,
        dirty: dirty.value,
        confirmChecked: submitConfirm.value,
      })
    : null,
)
const withdrawHint = computed(() => (current.value ? withdrawBlockedReason(current.value) : null))

const modelLine = computed(() => {
  const model = coach.model.trim() === '' ? '默认模型' : coach.model.trim()
  const parts = [model]
  if (thinkingToggleAvailable.value) parts.push(coach.reasoningEnabled ? '思考开' : '思考关')
  else if (reasoningAvailable.value) parts.push('按强度推理')
  const effort = coach.reasoningEffort.trim()
  if (effortSelectable.value && effort !== '' && (coach.reasoningEnabled || !thinkingToggleAvailable.value)) parts.push(effort)
  return `沿用 AI 助手设置：${parts.join(' · ')}`
})

function currentFingerprint(): string {
  return editorFingerprint({
    title: titleText.value,
    revision: revisionText.value,
    notes: notesText.value,
    recordsText: recordsText.value,
    captureIds: selectedCaptureIds.value,
  })
}

function adopt(draft: IntakeDraftDetail) {
  current.value = draft
  titleText.value = draft.title
  revisionText.value = draft.revision
  notesText.value = draft.notes ?? ''
  recordsText.value = serializeRecords(draft.records)
  selectedCaptureIds.value = [...draft.capture_ids]
  report.value = draft.preview
  receipt.value = draft.receipt
  confirmChecked.value = false
  saveError.value = ''
  saveNotice.value = ''
  previewError.value = ''
  applyError.value = ''
  currentError.value = ''
  fillError.value = ''
  fillNotice.value = ''
  submitConfirm.value = false
  submitError.value = ''
  withdrawError.value = ''
  claimError.value = ''
  pendingSwitch.value = null
  void ensureCaptures([...draft.capture_ids])
}

async function ensureCaptures(ids: number[]) {
  for (const id of ids) {
    if (captures.value.some((item) => item.id === id)) continue
    await loadCaptureById(id)
  }
}

async function loadDrafts() {
  const epoch = accountEpoch
  const requestedUser = auth.user?.id
  draftsLoading.value = true
  draftsError.value = false
  needLogin.value = false
  try {
    const result = await listIntakeDrafts()
    if (epoch !== accountEpoch || auth.user?.id !== requestedUser) return
    drafts.value = result.items
  } catch (error) {
    if (epoch !== accountEpoch || auth.user?.id !== requestedUser) return
    needLogin.value = isSessionExpired(error)
    draftsError.value = true
  } finally {
    if (epoch === accountEpoch) draftsLoading.value = false
  }
}

async function loadCaptures() {
  const epoch = accountEpoch
  const requestedUser = auth.user?.id
  capturesLoading.value = true
  capturesError.value = ''
  try {
    const result = await listIntakeCaptures()
    if (epoch !== accountEpoch || auth.user?.id !== requestedUser) return
    let list = captures.value
    for (const item of result.items) list = upsertById(list, item)
    captures.value = list
  } catch (error) {
    if (epoch !== accountEpoch || auth.user?.id !== requestedUser) return
    capturesError.value = '来源列表刷新失败，请稍后重试。'
  } finally {
    if (epoch === accountEpoch) capturesLoading.value = false
  }
}

function guardSwitch(label: string, run: (force: boolean) => Promise<void>): boolean {
  if (!dirty.value) return false
  pendingSwitch.value = { label, run: () => run(true) }
  return true
}

function discardAndContinue() {
  const job = pendingSwitch.value
  pendingSwitch.value = null
  if (job) void job.run()
}

async function openDraft(id: number, force = false) {
  if (current.value?.id === id && !dirty.value && !force) return
  if (!force && current.value?.id !== id && guardSwitch('打开别的草稿', (next) => openDraft(id, next))) return
  if (!force && current.value?.id === id && dirty.value) return
  const epoch = ++draftEpoch
  currentLoading.value = true
  currentError.value = ''
  try {
    const draft = await readIntakeDraft(id)
    if (epoch !== draftEpoch) return
    adopt(draft)
    await router.replace({ query: { ...route.query, draftId: String(draft.id) } })
  } catch (error) {
    if (epoch !== draftEpoch) return
    if (error instanceof ApiError && error.status === 404) currentError.value = '这个草稿不存在，或不属于当前账号。'
    else if (isSessionExpired(error)) currentError.value = '登录状态已失效，请重新登录后再试。'
    else currentError.value = '草稿加载失败，请稍后重试。'
  } finally {
    if (epoch === draftEpoch) currentLoading.value = false
  }
}

async function newDraft(force = false) {
  if (!force && guardSwitch('新建空白草稿', (next) => newDraft(next))) return
  const epoch = ++draftEpoch
  try {
    const draft = await createIntakeDraft({
      title: '未命名候选草稿',
      revision: newRevision(),
      records: [],
      capture_ids: [],
      notes: '',
      origin: 'manual',
    })
    if (epoch !== draftEpoch) return
    adopt(draft)
    await loadDrafts()
  } catch (error) {
    if (epoch !== draftEpoch) return
    currentError.value = error instanceof ApiError && error.code === 'mock_live_disabled' ? error.message : '新建草稿失败，请稍后重试。'
  }
}

async function saveDraft() {
  const item = current.value
  if (!item || saveBusy.value || !dirty.value) return
  if (editorReadonly.value) {
    saveError.value = '已提交复核的草稿只读，先撤回再保存。'
    return
  }
  const parsed = recordsParse.value
  if (!parsed.ok) {
    saveError.value = 'RAW 数据还不是合法 JSON，修正后再保存。当前内容已保留。'
    return
  }
  saveBusy.value = true
  saveError.value = ''
  saveNotice.value = ''
  const snapshot: SaveSnapshot = { epoch: draftEpoch, draftId: item.id, fingerprint: currentFingerprint() }
  try {
    const updated = await updateIntakeDraft(item.id, {
      expected_version: item.version,
      title: titleText.value,
      revision: revisionText.value,
      records: parsed.records,
      capture_ids: [...selectedCaptureIds.value],
      notes: notesText.value,
    })
    if (snapshot.epoch !== draftEpoch || current.value?.id !== snapshot.draftId) return
    current.value = updated
    report.value = updated.preview
    receipt.value = updated.receipt
    const unchanged = canOverwriteEditor(snapshot, {
      epoch: draftEpoch,
      draftId: updated.id,
      fingerprint: currentFingerprint(),
    })
    if (unchanged) {
      titleText.value = updated.title
      revisionText.value = updated.revision
      notesText.value = updated.notes ?? ''
      recordsText.value = serializeRecords(updated.records)
      selectedCaptureIds.value = [...updated.capture_ids]
      saveNotice.value = '草稿已保存。'
    } else {
      saveNotice.value = '草稿已保存；输入框保留了你后来改的内容，记得再保存一次。'
    }
    await loadDrafts()
  } catch (error) {
    if (snapshot.epoch !== draftEpoch || current.value?.id !== snapshot.draftId) return
    if (error instanceof ApiError && error.status === 409) saveError.value = '草稿已在别处更新，当前编辑保留。请重新打开草稿后再保存。'
    else saveError.value = '保存失败，当前编辑保留，请稍后重试。'
  } finally {
    if (snapshot.epoch === draftEpoch) saveBusy.value = false
  }
}

async function runPreview() {
  const item = current.value
  if (!item || previewBusy.value) return
  const epoch = draftEpoch
  previewBusy.value = true
  previewError.value = ''
  try {
    const next = await previewIntakeDraft(item.id)
    if (epoch !== draftEpoch || current.value?.id !== item.id) return
    report.value = next
    confirmChecked.value = false
    await loadDrafts()
  } catch (error) {
    if (epoch !== draftEpoch || current.value?.id !== item.id) return
    if (error instanceof ApiError && error.status === 409) previewError.value = '草稿或题库已变化，这次预览没生效，请重试。'
    else previewError.value = '校验预览失败，请稍后重试。'
  } finally {
    if (epoch === draftEpoch) previewBusy.value = false
  }
}

async function runApply() {
  const item = current.value
  const bound = report.value
  if (!item || !bound || applyBusy.value || !applyReady.value) return
  const epoch = draftEpoch
  applyBusy.value = true
  applyError.value = ''
  try {
    const applied = await applyIntakeDraft(item.id, {
      expected_version: bound.version,
      preview_token: bound.preview_token ?? '',
      confirm_revision: revisionText.value,
    })
    if (epoch !== draftEpoch || current.value?.id !== item.id) return
    receipt.value = applied
    confirmChecked.value = false
    await loadDrafts()
    const fresh = await readIntakeDraft(item.id)
    if (epoch !== draftEpoch || current.value?.id !== item.id) return
    adopt(fresh)
    if (fresh.receipt === null) receipt.value = applied
  } catch (error) {
    if (epoch !== draftEpoch || current.value?.id !== item.id) return
    if (error instanceof ApiError && error.status === 409) {
      report.value = null
      applyError.value = '题目或草稿已变化，预览已失效，请重新校验。'
    } else if (error instanceof ApiError && error.code === 'mock_apply_disabled') {
      applyError.value = error.message
    } else applyError.value = '写入失败，题库未改动，请稍后重试。'
  } finally {
    if (epoch === draftEpoch) applyBusy.value = false
  }
}

async function loadSubmissions() {
  if (!auth.isOwner) return
  const epoch = accountEpoch
  submissionsLoading.value = true
  submissionsError.value = ''
  try {
    const result = await listIntakeSubmissions()
    if (epoch !== accountEpoch) return
    submissions.value = result.items
  } catch (error) {
    if (epoch !== accountEpoch) return
    submissionsError.value =
      error instanceof ApiError && error.message ? `待接收候选加载失败：${error.message}` : '待接收候选加载失败，请稍后重试。'
  } finally {
    if (epoch === accountEpoch) submissionsLoading.value = false
  }
}

async function submitDraft() {
  const item = current.value
  if (!item || submitBusy.value || editorReadonly.value) return
  if (submitHint.value !== null) {
    submitError.value = submitHint.value
    return
  }
  const epoch = draftEpoch
  submitBusy.value = true
  submitError.value = ''
  try {
    const updated = await submitIntakeDraft(item.id, { expected_version: item.version })
    if (epoch !== draftEpoch || current.value?.id !== item.id) return
    adopt(updated)
    await loadDrafts()
    await loadSubmissions()
  } catch (error) {
    if (epoch !== draftEpoch || current.value?.id !== item.id) return
    if (error instanceof ApiError && error.status === 409) submitError.value = '草稿已在别处更新，当前内容保留。请重新打开草稿后再提交。'
    else if (error instanceof ApiError && error.message) submitError.value = `提交失败：${error.message}`
    else submitError.value = '提交失败，请稍后重试。'
  } finally {
    if (epoch === draftEpoch) submitBusy.value = false
  }
}

async function withdrawDraft() {
  const item = current.value
  if (!item || withdrawBusy.value) return
  const blocked = withdrawHint.value
  if (blocked !== null && item.submitted_at === null) {
    withdrawError.value = blocked
    return
  }
  const epoch = draftEpoch
  withdrawBusy.value = true
  withdrawError.value = ''
  try {
    const updated = await withdrawIntakeDraft(item.id, { expected_version: item.version })
    if (epoch !== draftEpoch || current.value?.id !== item.id) return
    adopt(updated)
    await loadDrafts()
    await loadSubmissions()
  } catch (error) {
    if (epoch !== draftEpoch || current.value?.id !== item.id) return
    if (error instanceof ApiError && error.status === 409) withdrawError.value = '站长已接收，无法撤回；这不代表已公开发布。'
    else if (error instanceof ApiError && error.message) withdrawError.value = `撤回失败：${error.message}`
    else withdrawError.value = '撤回失败，请稍后重试。'
  } finally {
    if (epoch === draftEpoch) withdrawBusy.value = false
  }
}

async function claimSubmission(item: IntakeSubmission) {
  if (claimBusyId.value !== null) return
  const epoch = accountEpoch
  claimBusyId.value = item.id
  claimError.value = ''
  try {
    const reviewDraft = await claimIntakeSubmission(item.id)
    if (epoch !== accountEpoch) return
    await loadSubmissions()
    await loadDrafts()
    draftEpoch += 1
    adopt(reviewDraft)
    await router.replace({ query: { ...route.query, draftId: String(reviewDraft.id) } })
  } catch (error) {
    if (epoch !== accountEpoch) return
    if (error instanceof ApiError && error.status === 409) claimError.value = '这份候选已被接收，请刷新列表。'
    else if (error instanceof ApiError && error.message) claimError.value = `接收失败：${error.message}`
    else claimError.value = '接收失败，请稍后重试。'
  } finally {
    if (epoch === accountEpoch) claimBusyId.value = null
  }
}

function fillSourceLicense() {
  fillError.value = ''
  fillNotice.value = ''
  if (editorReadonly.value) {
    fillError.value = '已提交复核的草稿只读，先撤回再修改。'
    return
  }
  const parsed = recordsParse.value
  if (!parsed.ok) {
    fillError.value = 'RAW 数据还不是合法 JSON，修正后再试。'
    return
  }
  if (fillLicense.value === '') {
    fillError.value = '先选授权许可。'
    return
  }
  if (fillEvidence.value.trim() === '') {
    fillError.value = '先填写授权依据。'
    return
  }
  if (parsed.records.length === 0) {
    fillError.value = '草稿里还没有题目。'
    return
  }
  const next = applySourceLicense(parsed.records, {
    license: fillLicense.value,
    permission_evidence: fillEvidence.value,
  })
  recordsText.value = serializeRecords(next)
  report.value = null
  confirmChecked.value = false
  saveNotice.value = ''
  fillNotice.value = `已把授权写入编辑器（${next.length} 题）：保存草稿并重新校验后生效。`
}

function toggleCapture(id: number) {
  const index = selectedCaptureIds.value.indexOf(id)
  if (index >= 0) selectedCaptureIds.value.splice(index, 1)
  else selectedCaptureIds.value.push(id)
}

async function doFetch() {
  if (captureBusy.value) return
  captureError.value = ''
  const url = normalizeIntakeUrl(captureUrl.value)
  if (url === null) {
    captureError.value = '链接格式不对：只支持公开的 http(s) 链接。'
    return
  }
  const epoch = accountEpoch
  captureBusy.value = true
  try {
    const capture = await fetchIntakeCapture({ url })
    if (epoch !== accountEpoch) return
    captures.value = upsertById(captures.value, capture)
    if (!selectedCaptureIds.value.includes(capture.id)) selectedCaptureIds.value.push(capture.id)
    captureUrl.value = ''
  } catch (error) {
    if (epoch !== accountEpoch) return
    captureError.value =
      error instanceof ApiError && error.code === 'mock_live_disabled'
        ? error.message
        : error instanceof ApiError && error.message
          ? `抓取失败：${error.message}`
          : '抓取失败，请稍后重试。'
  } finally {
    if (epoch === accountEpoch) captureBusy.value = false
  }
}

async function onFilesChosen() {
  const input = uploadInput.value
  if (!input || uploadBusy.value) return
  const files = Array.from(input.files ?? [])
  if (files.length === 0) return
  const epoch = accountEpoch
  uploadBusy.value = true
  uploadError.value = ''
  const issues: string[] = []
  try {
    for (const file of files) {
      const sizeIssue = uploadSizeIssue(file.name, file.size)
      if (sizeIssue !== null) {
        issues.push(sizeIssue)
        continue
      }
      const capture = await uploadIntakeCapture(file)
      if (epoch !== accountEpoch) return
      captures.value = upsertById(captures.value, capture)
      if (!selectedCaptureIds.value.includes(capture.id)) selectedCaptureIds.value.push(capture.id)
    }
    uploadError.value = issues.join(' ')
  } catch (error) {
    if (epoch !== accountEpoch) return
    uploadError.value =
      error instanceof ApiError && error.code === 'mock_live_disabled'
        ? error.message
        : error instanceof ApiError && error.message
          ? `上传失败：${error.message}${issues.length > 0 ? `；${issues.join(' ')}` : ''}`
          : '上传失败，请稍后重试。'
  } finally {
    if (epoch === accountEpoch) uploadBusy.value = false
    input.value = ''
  }
}

async function loadCaptureById(id: number) {
  const epoch = accountEpoch
  try {
    const capture = await readIntakeCapture(id, { offset: 0, limit: 8000 })
    if (epoch !== accountEpoch) return
    captures.value = upsertById(captures.value, capture)
  } catch (error) {
    if (epoch !== accountEpoch) return
    currentError.value =
      error instanceof ApiError && error.status === 404
        ? '这个来源快照不存在，或不属于当前账号。'
        : '来源快照加载失败，请稍后重试。'
  }
}

async function loadMoreText(capture: IntakeCapture) {
  if (textBusyId.value !== null || capture.next_offset === null) return
  const epoch = accountEpoch
  textBusyId.value = capture.id
  textError.value = ''
  try {
    const result = await readIntakeCapture(capture.id, { offset: capture.next_offset, limit: 8000 })
    if (epoch !== accountEpoch) return
    const index = captures.value.findIndex((item) => item.id === capture.id)
    if (index >= 0) {
      captures.value[index] = {
        ...captures.value[index],
        text: `${captures.value[index].text}${result.text}`,
        truncated: result.truncated,
        text_length: result.text_length,
        offset: captures.value[index].offset,
        next_offset: result.next_offset,
      }
    }
  } catch (error) {
    if (epoch !== accountEpoch) return
    textError.value = error instanceof ApiError && error.code === 'mock_live_disabled' ? error.message : '继续加载文字失败，请稍后重试。'
  } finally {
    if (epoch === accountEpoch) textBusyId.value = null
  }
}

function isImageCapture(capture: IntakeCapture): boolean {
  return capture.mime.toLowerCase().startsWith('image/')
}

function readableApiMessage(message: string, code: string): string {
  const mapped: Record<string, string> = {
    AI_QUOTA_EXCEEDED: 'AI 额度不足，请查看账户用量。',
    AI_RATE_LIMITED: 'AI 请求过于频繁，请稍后重试。',
    AI_NO_PROVIDER: '当前没有可用的 OCR 服务。',
    AI_OCR_IMAGE_TOO_LARGE: '图片超过 OCR 大小限制，请上传更小的图片。',
    AI_UNSUPPORTED_MEDIA: '图片格式不受支持。',
    AI_UPSTREAM_TIMEOUT: 'OCR 服务响应超时，请稍后重试。',
    AI_UPSTREAM_UNAVAILABLE: 'OCR 服务暂时不可用，请稍后重试。',
    intake_storage_quota_exceeded: '个人空间不足，无法保存识别结果。',
  }
  return mapped[code] ?? message
}

function ocrFailureText(error: unknown): string {
  if (error instanceof ApiError && error.code === 'mock_live_disabled') return error.message
  if (error instanceof ApiError && error.message) {
    const message = error.message.replace(/^AI_OCR_IMAGE_TOO_LARGE$/, '图片超过 OCR 大小限制')
    return message.startsWith('识别失败') ? message : `识别失败：${message}`
  }
  return '识别失败，请稍后重试。'
}

async function runOcr(capture: IntakeCapture) {
  if (ocrBusyId.value !== null) return
  const epoch = accountEpoch
  ocrBusyId.value = capture.id
  ocrError.value = ocrErrorClear(ocrError.value, capture.id)
  try {
    const updated = await ocrIntakeCapture(capture.id)
    if (epoch !== accountEpoch) return
    captures.value = upsertById(captures.value, updated)
    ocrError.value = ocrErrorClear(ocrError.value, capture.id)
  } catch (error) {
    if (epoch !== accountEpoch) return
    ocrError.value = ocrErrorSet(
      capture.id,
      error instanceof ApiError ? readableApiMessage(error.message, error.code) : ocrFailureText(error),
    )
  } finally {
    if (epoch === accountEpoch) ocrBusyId.value = null
  }
}

async function runExtract(force = false) {
  if (extractBusy.value) return
  if (!force && guardSwitch('整理出新的候选草稿', (next) => runExtract(next))) return
  extractError.value = ''
  const selection = selectionIssue.value
  if (selection !== null) {
    extractError.value = selection
    return
  }
  if (extractQuery.value.trim() === '') {
    extractError.value = '写一句整理要求，例如「按题号整理，答案未知就留空」。'
    return
  }
  if (extractYear.value === null) {
    extractError.value = '选一下年份。'
    return
  }
  if (extractRevision.value.trim() === '' || !revisionValid(extractRevision.value.trim())) {
    extractError.value = '修订号格式不对，用默认时间戳即可。'
    return
  }
  await loadCoachModels()
  const reasoning = reasoningPayload({
    model: coach.model,
    hasThinkingToggle: thinkingToggleAvailable.value,
    effortSelectable: effortSelectable.value,
    reasoningEnabled: coach.reasoningEnabled,
    reasoningEffort: coach.reasoningEffort,
  })
  const epoch = ++draftEpoch
  extractBusy.value = true
  try {
    const draft = await extractIntakeDrafts({
      capture_ids: [...selectedCaptureIds.value],
      title:
        extractTitle.value.trim() === ''
          ? `${extractYear.value}年 ${extractPaperName.value.trim() || extractPaper.value.trim() || '候选'} 候选草稿`
          : extractTitle.value.trim(),
      revision: extractRevision.value.trim(),
      query: extractQuery.value.trim(),
      year: extractYear.value,
      paper: extractPaper.value.trim(),
      paper_name: extractPaperName.value.trim() === '' ? null : extractPaperName.value.trim(),
      license: extractLicense.value === '' ? null : extractLicense.value,
      permission_evidence: extractEvidence.value,
      ...reasoning,
    })
    if (epoch !== draftEpoch) return
    adopt(draft)
    await loadDrafts()
  } catch (error) {
    if (epoch !== draftEpoch) return
    extractError.value =
      error instanceof ApiError && error.message ? `整理失败：${error.message}` : '整理失败，请稍后重试。'
  } finally {
    if (epoch === draftEpoch) extractBusy.value = false
  }
}

function askAi() {
  const meta = {
    goal: aiGoal.value,
    year: extractYear.value,
    paper: extractPaper.value,
    license: extractLicense.value === '' ? null : extractLicense.value,
  }
  void coach.openWithContext(
    { subject: 'math', title: '题库扩充', source: 'math-bank:intake', content: buildIntakeContextContent(meta) },
    buildAiRequest(meta),
  )
}

watch(
  () => route.query.draftId,
  (value) => {
    const raw = Array.isArray(value) ? value[0] : value
    const id = Number(raw)
    if (raw !== undefined && Number.isFinite(id) && id > 0 && current.value?.id !== id) void openDraft(id)
  },
)

watch(
  () => route.query.captureId,
  (value) => {
    const raw = Array.isArray(value) ? value[0] : value
    const id = Number(raw)
    if (raw !== undefined && Number.isFinite(id) && id > 0) void loadCaptureById(id)
  },
)

watch(
  () => coach.drawerOpen,
  (open, was) => {
    if (was && !open) {
      void loadDrafts()
      void loadSubmissions()
    }
  },
)

watch(
  () => auth.user?.id,
  (id, previous) => {
    if (id === previous) return
    accountEpoch += 1
    draftEpoch += 1
    captures.value = []
    capturesError.value = ''
    selectedCaptureIds.value = []
    drafts.value = []
    submissions.value = []
    submissionsError.value = ''
    current.value = null
    titleText.value = ''
    revisionText.value = ''
    notesText.value = ''
    recordsText.value = ''
    report.value = null
    receipt.value = null
    confirmChecked.value = false
    pendingSwitch.value = null
    captureUrl.value = ''
    captureError.value = ''
    uploadError.value = ''
    textError.value = ''
    ocrError.value = { ...OCR_ERROR_NONE }
    extractError.value = ''
    fillError.value = ''
    fillNotice.value = ''
    submitConfirm.value = false
    submitError.value = ''
    withdrawError.value = ''
    claimError.value = ''
    saveError.value = ''
    saveNotice.value = ''
    previewError.value = ''
    applyError.value = ''
    currentError.value = ''
    void loadDrafts()
    void loadCaptures()
    void loadSubmissions()
  },
)

onMounted(async () => {
  await loadDrafts()
  await loadCaptures()
  await loadSubmissions()
  const rawCapture = Array.isArray(route.query.captureId) ? route.query.captureId[0] : route.query.captureId
  const captureId = Number(rawCapture)
  if (rawCapture !== undefined && Number.isFinite(captureId) && captureId > 0) await loadCaptureById(captureId)
  const raw = Array.isArray(route.query.draftId) ? route.query.draftId[0] : route.query.draftId
  const id = Number(raw)
  if (raw !== undefined && Number.isFinite(id) && id > 0) await openDraft(id)
})

onUnmounted(() => {
  accountEpoch += 1
  draftEpoch += 1
  ocrError.value = { ...OCR_ERROR_NONE }
})
</script>

<template>
  <div class="mx-auto max-w-[78rem] space-y-4 sm:space-y-5">
    <StudyWorkspaceHeader
      subject="math"
      eyebrow="数学 · 高考真题"
      title="题库扩充"
      description="找到题、抓取来源、整理成候选草稿，核对差异后由站长写入题库。写入后的题仍标待复核。"
      artwork="/workspace-art/daily.webp"
      :back-to="{ name: 'math-bank' }"
      back-label="返回题库"
    />

    <p v-if="useMock" class="rounded-xl border border-warn/40 bg-warn/[0.06] px-4 py-2 text-sm text-warn" role="status">
      演示模式：草稿只存在本页内存，刷新即消失；不连接服务器，抓取、整理和写入都不可用，校验也不给结论。
    </p>

    <MathBankContract />

    <div class="grid items-start gap-4 xl:grid-cols-2">
      <div class="space-y-4">
        <section class="card p-4 sm:p-5" aria-label="抓取来源">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <p class="flex items-center gap-2 text-sm font-medium text-math">
              <Link2 class="h-4 w-4" aria-hidden="true" /> 1–2 抓取来源
            </p>
            <button type="button" class="btn-ghost min-h-9 px-3 text-xs" :disabled="capturesLoading" @click="loadCaptures">
              <RefreshCw class="h-3.5 w-3.5" :class="{ 'animate-spin': capturesLoading }" aria-hidden="true" /> 刷新来源列表
            </button>
          </div>
          <form class="mt-3 flex flex-wrap items-start gap-2" @submit.prevent="doFetch">
            <label for="intake-url" class="sr-only">网页链接</label>
            <input
              id="intake-url"
              v-model="captureUrl"
              class="input block min-w-0 flex-1"
              type="text"
              inputmode="url"
              placeholder="https://… 网页链接"
              autocomplete="off"
              :disabled="captureBusy"
              @input="captureError = ''"
            />
            <button type="submit" class="btn-ink h-11 shrink-0" :disabled="captureBusy">
              <LoaderCircle v-if="captureBusy" class="h-4 w-4 animate-spin" aria-hidden="true" />
              {{ captureBusy ? '抓取中…' : '抓取网页' }}
            </button>
          </form>
          <p class="mt-1.5 text-2xs leading-5 text-ink-faint">保存来源文件并提取文字与链接。仅支持公开网页，单文件不超过 8 MiB。</p>
          <p v-if="captureError" class="mt-2 text-sm text-danger" role="alert">{{ captureError }}</p>

          <div class="mt-3 flex flex-wrap items-center gap-2">
            <input
              ref="uploadInput"
              type="file"
              :accept="UPLOAD_ACCEPT"
              multiple
              class="hidden"
              @change="onFilesChosen"
            />
            <button type="button" class="btn-ghost h-11" :disabled="uploadBusy" @click="uploadInput?.click()">
              <Upload class="h-4 w-4" aria-hidden="true" />
              {{ uploadBusy ? '上传中…' : '上传文件' }}
            </button>
            <span class="text-2xs text-ink-faint">PDF、纯文本、Markdown、JSON、LaTeX、图片、HTML · 单个 8 MiB 以内</span>
          </div>
          <p v-if="uploadError" class="mt-2 text-sm text-danger" role="alert">{{ uploadError }}</p>
          <p v-if="capturesError" class="mt-2 text-sm text-danger" role="alert">{{ capturesError }}</p>

          <p v-if="textError" class="mt-2 text-sm text-danger" role="alert">{{ textError }}</p>

          <ul v-if="captures.length > 0" class="mt-4 space-y-3">
            <li v-for="capture in captures" :key="capture.id" class="rounded-xl border border-line p-3 sm:p-4">
              <div class="flex flex-wrap items-start justify-between gap-2">
                <label class="flex min-w-0 cursor-pointer items-start gap-2">
                  <input
                    type="checkbox"
                    class="mt-1 h-4 w-4 accent-[rgb(var(--c-math))]"
                    :checked="selectedCaptureIds.includes(capture.id)"
                    :disabled="saveBusy || editorReadonly"
                    @change="toggleCapture(capture.id)"
                  />
                  <span class="min-w-0">
                    <span class="block break-words text-sm font-medium text-ink">{{ capture.title || '（无标题）' }}</span>
                    <span class="mt-0.5 block break-all text-2xs text-ink-faint">
                      {{ capture.url || capture.requested_url || '（本地文件）' }} · {{ capture.mime }} · {{ capture.size_bytes }} 字节
                    </span>
                  </span>
                </label>
                <a class="btn-ghost min-h-9 shrink-0 px-3 text-xs" :href="intakeDownloadPath(capture.id)" download>
                  <Download class="h-3.5 w-3.5" aria-hidden="true" /> 下载原文件
                </a>
              </div>
              <p class="mt-2 text-2xs text-ink-faint">
                指纹 {{ (capture.sha256 || '').slice(0, 16) || '（缺）' }} · 抓取于 {{ capture.fetched_at }} · {{ captureStatusText(capture.extraction_status) }}
              </p>
              <p v-if="capture.extraction_status === 'needs_ocr'" class="mt-2 rounded-lg border border-warn/40 bg-warn/[0.06] px-3 py-2 text-sm text-warn" role="status">
                {{ isImageCapture(capture)
                  ? '图片还没做文字识别：点「识别图片文字」提取内容，识别消耗 OCR 额度。'
                  : '扫描版 PDF 不做整本识别：请把需要的页截图后作为图片上传，再点「识别图片文字」。原文件已保存，可下载。' }}
              </p>
                <p v-else-if="capture.extraction_status === 'unavailable' && !isImageCapture(capture)" class="mt-2 rounded-lg border border-warn/40 bg-warn/[0.06] px-3 py-2 text-sm text-warn" role="status">
                无法从这份来源提取文字，只保存了原文件，可下载查看。
              </p>
              <div v-if="isImageCapture(capture)" class="mt-2">
                <button
                  type="button"
                  class="btn-ghost min-h-9 px-3 text-xs"
                  :disabled="ocrBusyId !== null"
                  @click="runOcr(capture)"
                >
                  <LoaderCircle v-if="ocrBusyId === capture.id" class="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                  {{ ocrBusyId === capture.id ? '识别中…' : '识别图片文字' }}
                </button>
                <span class="ml-2 text-2xs text-ink-faint">走已接入的 OCR，按额度计</span>
              </div>
              <p v-if="ocrErrorFor(ocrError, capture.id)" class="mt-2 text-sm text-danger" role="alert">{{ ocrErrorFor(ocrError, capture.id) }}</p>
              <ul v-if="capture.extraction_status !== 'ready' && capture.warnings.length > 0" class="mt-2 space-y-0.5">
                <li v-for="warning in capture.warnings" :key="warning" class="text-2xs leading-5 text-warn">{{ warning }}</li>
              </ul>
              <p v-if="capture.text.trim() !== ''" class="mt-2 max-h-40 overflow-y-auto whitespace-pre-wrap break-words rounded-lg bg-sand/40 px-3 py-2 text-xs leading-5 text-ink-soft">
                {{ capture.text }}
              </p>
              <button
                v-if="capture.next_offset !== null"
                type="button"
                class="btn-ghost mt-2 min-h-9 px-3 text-xs"
                :disabled="textBusyId === capture.id"
                @click="loadMoreText(capture)"
              >
                <LoaderCircle v-if="textBusyId === capture.id" class="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                继续加载文字
              </button>
              <div v-if="capture.links.length > 0" class="mt-2 border-t border-line pt-2">
                <p class="text-2xs text-ink-faint">页面链接（点开才访问，不会自动下载）</p>
                <ul class="mt-1 flex flex-wrap gap-2">
                  <li v-for="link in capture.links" :key="link.url">
                    <a
                      class="inline-flex min-h-9 items-center gap-1 rounded-full border border-line px-3 text-2xs text-ink hover:border-math/40"
                      :href="link.url"
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      <ExternalLink class="h-3 w-3" aria-hidden="true" /> {{ link.title || link.url }}
                    </a>
                  </li>
                </ul>
              </div>
            </li>
          </ul>
          <p v-else class="mt-4 text-sm leading-6 text-ink-soft">还没有来源。贴一个网页链接或上传文件，快照会保存在这里，勾选后才能整理成草稿。</p>
        </section>

        <section class="card p-4 sm:p-5" aria-label="整理成草稿">
          <p class="flex items-center gap-2 text-sm font-medium text-math">
            <FileText class="h-4 w-4" aria-hidden="true" /> 3 整理成草稿（AI）
          </p>
          <p class="mt-1 text-xs leading-5" :class="selectionIssue ? 'text-warn' : 'text-ink-soft'">
            已勾选 {{ selectedCaptureIds.length }} 个来源快照{{ selectionIssue ? `：${selectionIssue}` : '（最多 3 个）' }}。
            AI 只整理候选草稿，不写入公共题库；整理结果一律标待复核。
          </p>
          <div v-if="pendingSwitch" class="mt-3 rounded-lg border border-warn/40 bg-warn/[0.06] px-3 py-2" role="alert">
            <p class="text-sm text-warn">有未保存修改，先保存或放弃</p>
            <p class="mt-1 text-2xs leading-5 text-ink-soft">放弃后将{{ pendingSwitch.label }}，当前编辑不会保留。</p>
            <button type="button" class="btn-ghost mt-2 min-h-9 px-3 text-xs" @click="discardAndContinue">放弃修改并继续</button>
          </div>
          <div class="mt-3 space-y-3">
            <div class="grid gap-3 sm:grid-cols-2">
              <div class="space-y-1.5">
                <label for="intake-title" class="label mb-0">草稿标题</label>
                <input id="intake-title" v-model="extractTitle" class="input block" placeholder="留空自动命名" :disabled="extractBusy" />
              </div>
              <div class="space-y-1.5">
                <label for="intake-revision" class="label mb-0">修订号</label>
                <input id="intake-revision" v-model="extractRevision" class="input block" :disabled="extractBusy" @input="extractError = ''" />
                <p class="text-2xs leading-5 text-ink-faint">同一修订号内题号保持稳定；不确定就用默认时间戳，别沿用旧修订。</p>
              </div>
            </div>
            <div class="space-y-1.5">
              <label for="intake-query" class="label mb-0">整理要求</label>
              <textarea
                id="intake-query"
                v-model="extractQuery"
                rows="2"
                class="input block resize-y"
                placeholder="例如：按题号整理成单选/填空，答案未知就留空，缺图标待补"
                :disabled="extractBusy"
                @input="extractError = ''"
              />
            </div>
            <div class="grid gap-3 sm:grid-cols-3">
              <div class="space-y-1.5">
                <label for="intake-year" class="label mb-0">年份</label>
                <input
                  id="intake-year"
                  v-model.number="extractYear"
                  type="number"
                  inputmode="numeric"
                  min="2022"
                  max="2030"
                  class="input block"
                  placeholder="2024"
                  :disabled="extractBusy"
                  @input="extractError = ''"
                />
              </div>
              <div class="space-y-1.5">
                <label for="intake-paper" class="label mb-0">卷种代号</label>
                <input id="intake-paper" v-model="extractPaper" class="input block" placeholder="new-2" :disabled="extractBusy" />
              </div>
              <div class="space-y-1.5">
                <label for="intake-paper-name" class="label mb-0">卷种名称（可选）</label>
                <input id="intake-paper-name" v-model="extractPaperName" class="input block" placeholder="新高考 II 卷" :disabled="extractBusy" />
              </div>
            </div>
            <div class="grid gap-3 sm:grid-cols-2">
              <div class="space-y-1.5">
                <label for="intake-license" class="label mb-0">授权许可</label>
                <select id="intake-license" v-model="extractLicense" class="input block" :disabled="extractBusy">
                  <option v-for="option in LICENSE_OPTIONS" :key="option.value" :value="option.value">{{ option.label }}</option>
                </select>
              </div>
              <div class="space-y-1.5">
                <label for="intake-evidence" class="label mb-0">授权依据</label>
                <textarea
                  id="intake-evidence"
                  v-model="extractEvidence"
                  rows="2"
                  class="input block resize-y"
                  placeholder="例如：页面标注 CC BY-SA 4.0，链接：…；或「已获作者邮件授权」"
                  :disabled="extractBusy"
                />
              </div>
            </div>
            <ul v-if="extractGaps.length > 0" class="space-y-1 rounded-xl border border-warn/40 bg-warn/[0.06] px-4 py-3">
              <li v-for="gap in extractGaps" :key="gap" class="text-xs leading-5 text-warn">{{ gap }}</li>
            </ul>
            <p class="text-2xs leading-5 text-ink-faint">{{ modelLine }}。AI 整理和找题都走常规 AI 额度。</p>
            <button type="button" class="btn-ink h-11 w-full" :disabled="extractBusy || selectionIssue !== null" @click="runExtract()">
              <LoaderCircle v-if="extractBusy" class="h-4 w-4 animate-spin" aria-hidden="true" />
              {{ extractBusy ? '整理中…' : '整理为候选草稿' }}
            </button>
            <p v-if="extractError" class="text-sm text-danger" role="alert">{{ extractError }}</p>
          </div>

          <div class="mt-5 rounded-xl border border-line p-4">
            <p class="flex items-center gap-2 text-base font-medium text-ink">
              <Sparkles class="h-4 w-4 text-math" aria-hidden="true" /> 让 AI 帮你找题
            </p>
            <p class="mt-1 text-xs leading-5 text-ink-soft">
              打开 AI 助手并带上这里的契约和元数据。AI 抓取网页、整理出草稿后会回给你草稿链接，回到本页自动出现在草稿列表。
            </p>
            <label for="intake-ai-goal" class="sr-only">想让 AI 找什么题</label>
            <textarea
              id="intake-ai-goal"
              v-model="aiGoal"
              rows="2"
              class="input mt-3 block resize-y"
              placeholder="想找什么题？例如：2024 年新高考 I 卷导数大题，或补缺失解析"
            />
            <button type="button" class="btn-ghost mt-3 h-11 w-full" @click="askAi">
              <Sparkles class="h-4 w-4" aria-hidden="true" /> 让 AI 找题（走常规额度）
            </button>
          </div>
        </section>
      </div>

      <div class="space-y-4">
        <section class="card p-4 sm:p-5" aria-label="候选草稿">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <p class="flex items-center gap-2 text-sm font-medium text-math">
              <FileText class="h-4 w-4" aria-hidden="true" /> 候选草稿
            </p>
            <div class="flex flex-wrap gap-2">
              <button type="button" class="btn-ghost min-h-9 px-3 text-xs" :disabled="draftsLoading" @click="loadDrafts">
                <RefreshCw class="h-3.5 w-3.5" :class="{ 'animate-spin': draftsLoading }" aria-hidden="true" /> 刷新
              </button>
              <button type="button" class="btn-ghost min-h-9 px-3 text-xs" @click="newDraft()">
                <Plus class="h-3.5 w-3.5" aria-hidden="true" /> 新建空白草稿
              </button>
            </div>
          </div>
          <p class="mt-1 text-xs leading-5 text-ink-faint">草稿按账号隔离，别人看不到；AI 整理的草稿也先落在这里等你核对。</p>

          <div v-if="draftsLoading && drafts.length === 0" class="mt-4 grid min-h-24 place-items-center" role="status">
            <p class="flex items-center gap-2 text-sm text-ink-soft">
              <LoaderCircle class="h-4 w-4 animate-spin text-math" aria-hidden="true" /> 正在加载草稿…
            </p>
          </div>
          <div v-else-if="draftsError" class="mt-4 grid justify-items-center gap-3 py-4 text-center">
            <div role="alert">
              <p class="text-base text-ink">草稿加载失败</p>
              <p class="mt-1 text-sm leading-6 text-ink-soft">请检查网络后重试。</p>
            </div>
            <button type="button" class="btn-ghost h-11" @click="loadDrafts">
              <RefreshCw class="h-4 w-4" aria-hidden="true" /> 重试
            </button>
            <button v-if="needLogin" type="button" class="btn-ghost h-11" @click="loginAgain">
              <LogIn class="h-4 w-4" aria-hidden="true" /> 重新登录
            </button>
          </div>
          <ul v-else-if="drafts.length > 0" class="mt-3 space-y-2">
            <li v-for="item in drafts" :key="item.id">
              <button
                type="button"
                class="w-full rounded-xl border px-4 py-3 text-left transition-colors"
                :class="current?.id === item.id ? 'border-math bg-math/[0.06]' : 'border-line hover:border-math/40'"
                @click="openDraft(item.id)"
              >
                <span class="flex flex-wrap items-center gap-2">
                  <span class="min-w-0 flex-1 break-words text-sm font-medium text-ink">{{ item.title }}</span>
                  <span class="rounded-full border border-line px-2 py-0.5 text-2xs text-ink-soft">{{ draftStatusLabel(item.status) }}</span>
                  <span class="rounded-full border border-line px-2 py-0.5 text-2xs text-ink-soft">{{ item.record_count }} 题</span>
                </span>
                <span class="mt-1 block text-2xs text-ink-faint">修订 {{ item.revision }} · 更新于 {{ item.updated_at }}</span>
              </button>
            </li>
          </ul>
          <p v-else class="mt-4 text-sm leading-6 text-ink-soft">还没有草稿。抓取来源后让 AI 整理，也可以新建草稿手动录入题目数据。</p>

          <div v-if="auth.isOwner" class="mt-4 rounded-xl border border-line p-4">
            <p class="text-sm font-medium text-ink">待接收候选</p>
            <p class="mt-1 text-2xs leading-5 text-ink-faint">
              同学共享给你的候选草稿与关联来源；接收后成为你自己的私有副本，核对授权、题干和差异并确认后才会写入题库。
            </p>
            <p v-if="submissionsError" class="mt-2 text-sm text-danger" role="alert">{{ submissionsError }}</p>
            <ul v-if="submissions.length > 0" class="mt-2 space-y-2">
              <li v-for="item in submissions" :key="item.id" class="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-sand/40 px-3 py-2">
                <span class="min-w-0">
                  <span class="block break-words text-sm text-ink">{{ item.title }}</span>
                  <span class="mt-0.5 block text-2xs text-ink-faint">
                    {{ item.record_count }} 题 · 修订 {{ item.revision }} · {{ item.submitted_at }} · 来自 {{ item.submitter_label }}
                  </span>
                </span>
                <button type="button" class="btn-ghost min-h-9 shrink-0 px-3 text-xs" :disabled="claimBusyId !== null" @click="claimSubmission(item)">
                  <LoaderCircle v-if="claimBusyId === item.id" class="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                  {{ claimBusyId === item.id ? '接收中…' : '接收并复核' }}
                </button>
              </li>
            </ul>
            <p v-else-if="!submissionsLoading" class="mt-2 text-xs leading-5 text-ink-soft">暂无待接收候选。</p>
            <p v-if="claimError" class="mt-2 text-sm text-danger" role="alert">{{ claimError }}</p>
          </div>

          <div v-if="currentError" class="mt-3 rounded-lg border border-danger/40 bg-danger/[0.06] px-3 py-2 text-sm text-danger" role="alert">
            {{ currentError }}
          </div>

          <div v-if="currentLoading" class="mt-4 grid min-h-24 place-items-center" role="status">
            <p class="flex items-center gap-2 text-sm text-ink-soft">
              <LoaderCircle class="h-4 w-4 animate-spin text-math" aria-hidden="true" /> 正在打开草稿…
            </p>
          </div>

          <div v-else-if="current" class="mt-4 border-t border-line pt-4">
            <div v-if="pendingSwitch" class="mb-3 rounded-lg border border-warn/40 bg-warn/[0.06] px-3 py-2" role="alert">
              <p class="text-sm text-warn">有未保存修改，先保存或放弃</p>
              <p class="mt-1 text-2xs leading-5 text-ink-soft">放弃后将{{ pendingSwitch.label }}，当前编辑不会保留。</p>
              <button type="button" class="btn-ghost mt-2 min-h-9 px-3 text-xs" @click="discardAndContinue">放弃修改并继续</button>
            </div>

            <div class="grid gap-3 sm:grid-cols-2">
              <div class="space-y-1.5">
                <label for="draft-title" class="label mb-0">标题</label>
                <input id="draft-title" v-model="titleText" class="input block" :disabled="saveBusy || editorReadonly" />
              </div>
              <div class="space-y-1.5">
                <label for="draft-revision" class="label mb-0">修订号</label>
                <input id="draft-revision" v-model="revisionText" class="input block" :disabled="saveBusy || editorReadonly" />
              </div>
            </div>
            <div class="mt-3 space-y-1.5">
              <label for="draft-notes" class="label mb-0">备注</label>
              <input id="draft-notes" v-model="notesText" class="input block" placeholder="来源、授权、待办" :disabled="saveBusy || editorReadonly" />
            </div>
            <p class="mt-2 text-2xs leading-5 text-ink-faint">
              关联来源快照：{{ selectedCaptureIds.length === 0 ? '（未关联）' : selectedCaptureIds.join('、') }}，在「抓取来源」里勾选调整。
            </p>

            <div class="mt-3 rounded-xl border border-line p-4">
              <template v-if="submissionLabel === '站长已接收'">
                <p class="text-sm font-medium text-math">站长已接收</p>
                <p class="mt-1 text-xs leading-5 text-ink-soft">
                  这份草稿及关联来源已交给站长复核，现在只读。这不代表已公开发布；原草稿保留，站长核对授权、题干和差异并确认后才会写入题库。
                </p>
                <p class="mt-1 text-2xs leading-5 text-ink-faint">{{ withdrawHint }}</p>
              </template>
              <template v-else-if="submissionLabel === '已交站长'">
                <p class="text-sm font-medium text-math">已交站长</p>
                <p class="mt-1 text-xs leading-5 text-ink-soft">
                  提交于 {{ current.submitted_at }}，等待站长接收；被接收前只读、可撤回。这不代表已公开发布。
                </p>
                <button type="button" class="btn-ghost mt-2 h-11" :disabled="withdrawBusy" @click="withdrawDraft">
                  <LoaderCircle v-if="withdrawBusy" class="h-4 w-4 animate-spin" aria-hidden="true" />
                  {{ withdrawBusy ? '撤回中…' : '撤回复核' }}
                </button>
                <p v-if="withdrawError" class="mt-2 text-sm text-danger" role="alert">{{ withdrawError }}</p>
              </template>
              <template v-else>
                <label class="flex min-h-11 cursor-pointer items-center gap-3">
                  <input v-model="submitConfirm" type="checkbox" class="h-4 w-4 accent-[rgb(var(--c-math))]" :disabled="submitBusy" />
                  <span class="text-sm text-ink">同意将本草稿及关联来源交给站长复核</span>
                </label>
                <button type="button" class="btn-ghost mt-2 h-11 w-full" :disabled="submitBusy || submitHint !== null" @click="submitDraft">
                  <LoaderCircle v-if="submitBusy" class="h-4 w-4 animate-spin" aria-hidden="true" />
                  {{ submitBusy ? '提交中…' : '提交站长复核' }}
                </button>
                <p v-if="submitHint && !submitBusy" class="mt-2 text-2xs leading-5 text-ink-faint" role="status">{{ submitHint }}</p>
                <p v-if="auth.isOwner" class="mt-1 text-2xs leading-5 text-ink-faint">你自己的草稿可直接校验写入，无需提交复核。</p>
                <p v-if="submitError" class="mt-2 text-sm text-danger" role="alert">{{ submitError }}</p>
              </template>
            </div>

            <details class="mt-4 rounded-xl border border-line">
              <summary class="cursor-pointer px-4 py-3 text-sm font-medium text-ink">统一补充授权</summary>
              <div class="px-4 pb-4">
                <p class="text-xs leading-5 text-ink-soft">
                  AI 整理的候选默认许可未知、依据为空。这里把同一份授权写进每题的题干来源（stem.source 的 license 与 permission_evidence），其他字段一律不动；许可未知仍会拦住入库。
                </p>
                <div class="mt-3 grid gap-3 sm:grid-cols-2">
                  <div class="space-y-1.5">
                    <label for="fill-license" class="label mb-0">授权许可</label>
                    <select id="fill-license" v-model="fillLicense" class="input block" :disabled="editorReadonly">
                      <option v-for="option in LICENSE_OPTIONS" :key="`fill-${option.value}`" :value="option.value">{{ option.label }}</option>
                    </select>
                  </div>
                  <div class="space-y-1.5">
                    <label for="fill-evidence" class="label mb-0">授权依据</label>
                    <input
                      id="fill-evidence"
                      v-model="fillEvidence"
                      class="input block"
                      placeholder="例如：页面标注 CC BY-SA 4.0，链接：…"
                      :disabled="editorReadonly"
                    />
                  </div>
                </div>
                <button
                  type="button"
                  class="btn-ghost mt-3 h-11 w-full"
                  :disabled="!recordsParse.ok || recordViews.length === 0 || editorReadonly"
                  @click="fillSourceLicense"
                >
                  统一写入全部 {{ recordViews.length }} 题
                </button>
                <p v-if="fillNotice" class="mt-2 text-sm text-success" role="status">{{ fillNotice }}</p>
                <p v-if="fillError" class="mt-2 text-sm text-danger" role="alert">{{ fillError }}</p>
              </div>
            </details>

            <p class="mt-4 text-sm font-medium text-ink">题目预览（{{ recordViews.length }} 题）</p>
            <p v-if="!recordsParse.ok" class="mt-2 rounded-lg border border-warn/40 bg-warn/[0.06] px-3 py-2 text-sm text-warn" role="alert">
              {{ recordsParse.message }} 高级数据里的内容已保留，改好再保存。
            </p>
            <ul v-if="recordViews.length > 0" class="mt-2 space-y-3">
              <li v-for="(view, index) in recordViews" :key="`${view.summary.sourceKey}-${index}`" class="rounded-xl border border-line p-3 sm:p-4">
                <div class="flex flex-wrap items-center gap-2">
                  <span class="text-xs font-medium text-math">{{ view.summary.format }}</span>
                  <span class="text-2xs text-ink-faint">{{ view.summary.title }}</span>
                  <span
                    v-for="tag in view.tags"
                    :key="tag"
                    class="rounded-full border px-2 py-0.5 text-2xs"
                    :class="tag === '待复核' ? 'border-line text-ink-soft' : 'border-warn/40 bg-warn/[0.06] text-warn'"
                  >{{ tag }}</span>
                </div>
                <p class="mt-1 break-all text-2xs text-ink-faint">{{ view.summary.sourceKey }}</p>
                <MathContent
                  v-if="view.stemText.trim() !== ''"
                  class="mt-2 text-sm"
                  :source="view.stemText"
                />
                <ul v-if="view.options.length > 0" class="mt-2 space-y-1">
                  <li v-for="option in view.options" :key="option.key" class="flex items-baseline gap-2 text-sm">
                    <span class="shrink-0 text-ink-soft">{{ option.key }}.</span>
                     <div v-if="option.text.trim() !== ''" class="min-w-0 flex-1" v-html="renderMathContent(option.text)" />
                    <span v-else class="min-w-0 flex-1 text-2xs text-warn">选项为图，{{ option.hasFigure && option.figureReady ? '图已就绪' : '图待补' }}</span>
                  </li>
                </ul>

                <div class="mt-3 border-t border-line pt-2">
                  <p class="text-2xs font-medium text-ink">参考答案与解析</p>
                  <template v-if="view.answer">
                    <p v-for="line in view.answer.lines" :key="`${line.label}-${line.text}`" class="mt-1 flex items-baseline gap-2 text-sm">
                      <span class="shrink-0 text-ink-soft">{{ line.label }}</span>
                      <MathContent class="min-w-0 flex-1" :source="line.text" />
                    </p>
                    <p v-if="view.answer.lines.length === 0" class="mt-1 text-2xs text-warn">answer 字段读不出内容，见下方完整数据。</p>
                  </template>
                  <p v-if="view.unknownAnswer" class="mt-1 text-2xs text-warn">答案未知或没有可用答案，如实留空。</p>
                  <template v-if="view.explanation">
                    <MathContent v-if="view.explanation.solutionLatex" class="mt-1 text-sm leading-7" :source="view.explanation.solutionLatex" />
                    <MathContent v-if="view.explanation.text" class="mt-1 text-sm leading-7 text-ink-soft" :source="view.explanation.text" />
                    <p v-if="!view.explanation.solutionLatex && !view.explanation.text" class="mt-1 text-2xs text-warn">解析存在但没有可用正文。</p>
                  </template>
                  <p v-else class="mt-1 text-2xs text-warn">缺解析（explanation 为空）。</p>
                  <details class="mt-1">
                    <summary class="cursor-pointer text-2xs text-ink-faint">答案与解析完整数据</summary>
                    <pre class="mt-1 overflow-x-auto whitespace-pre-wrap break-words rounded-lg bg-sand/40 px-3 py-2 text-2xs leading-5 text-ink-soft">{{ view.answer ? view.answer.raw : '（缺）' }}</pre>
                    <pre class="mt-1 overflow-x-auto whitespace-pre-wrap break-words rounded-lg bg-sand/40 px-3 py-2 text-2xs leading-5 text-ink-soft">{{ view.explanation ? view.explanation.raw : '（缺）' }}</pre>
                  </details>
                </div>

                <div class="mt-2 border-t border-line pt-2">
                  <p class="text-2xs font-medium text-ink">来源与授权</p>
                  <dl class="mt-1 space-y-0.5 text-2xs leading-5 text-ink-soft">
                    <div v-if="view.source.url" class="flex gap-2">
                      <dt class="shrink-0">链接</dt>
                      <dd class="min-w-0 break-all">
                        <a
                          v-if="view.source.urlHref"
                          class="underline underline-offset-2"
                          :href="view.source.urlHref"
                          target="_blank"
                          rel="noopener noreferrer"
                        >{{ view.source.url }}</a>
                        <template v-else>{{ view.source.url }}（非安全链接，仅显示文本）</template>
                      </dd>
                    </div>
                    <div class="flex gap-2">
                      <dt class="shrink-0">许可</dt>
                      <dd class="min-w-0 break-words" :class="view.source.license ? '' : 'text-warn'">{{ view.source.license || '未知（入库前必须补）' }}</dd>
                    </div>
                    <div class="flex gap-2">
                      <dt class="shrink-0">授权依据</dt>
                      <dd class="min-w-0 break-words" :class="view.source.permissionEvidence ? '' : 'text-warn'">{{ view.source.permissionEvidence || '（缺）' }}</dd>
                    </div>
                    <div v-if="view.repoLine" class="flex gap-2">
                      <dt class="shrink-0">仓库/文件</dt>
                      <dd class="min-w-0 break-all">{{ view.repoLine }}</dd>
                    </div>
                  </dl>
                  <p v-if="view.difficultyBasis" class="mt-1 text-2xs leading-5 text-ink-faint">难度依据：{{ view.difficultyBasis }}</p>
                  <p v-else-if="view.summary.estimatedDifficulty" class="mt-1 text-2xs leading-5 text-warn">标了估算但没写难度依据。</p>
                  <details class="mt-1">
                    <summary class="cursor-pointer text-2xs text-ink-faint">来源完整数据</summary>
                    <pre class="mt-1 overflow-x-auto whitespace-pre-wrap break-words rounded-lg bg-sand/40 px-3 py-2 text-2xs leading-5 text-ink-soft">{{ view.source.raw }}</pre>
                  </details>
                </div>
              </li>
            </ul>
            <p v-else-if="recordsParse.ok" class="mt-2 text-sm leading-6 text-ink-soft">草稿里还没有题目。可以从来源整理，或在高级数据中录入 JSON。</p>

            <details class="mt-4 rounded-xl border border-line">
              <summary class="cursor-pointer px-4 py-3 text-sm font-medium text-ink">高级数据（JSON，可直接编辑）</summary>
              <div class="px-4 pb-4">
                <label for="draft-records" class="sr-only">RAW 题目数据</label>
                <textarea
                  id="draft-records"
                  v-model="recordsText"
                  rows="14"
                  class="input block resize-y font-mono text-xs leading-5"
                  spellcheck="false"
                  :disabled="saveBusy || editorReadonly"
                  @input="saveError = ''; saveNotice = ''"
                />
                <p class="mt-1 text-2xs leading-5 text-ink-faint">字段名保持下划线原样（如 source_key、question_format），按题库严格格式编辑；解析失败也不会丢内容。</p>
              </div>
            </details>

            <div class="mt-3 flex flex-wrap items-center gap-2">
              <button type="button" class="btn-ink h-11" :disabled="saveBusy || !dirty || !recordsParse.ok || editorReadonly" @click="saveDraft">
                <LoaderCircle v-if="saveBusy" class="h-4 w-4 animate-spin" aria-hidden="true" />
                <Save v-else class="h-4 w-4" aria-hidden="true" />
                {{ saveBusy ? '保存中…' : dirty ? '保存草稿' : '已保存' }}
              </button>
              <span v-if="dirty && !saveBusy" class="text-2xs text-warn">有未保存的修改</span>
            </div>
            <p v-if="saveNotice" class="mt-2 text-sm text-success" role="status">{{ saveNotice }}</p>
            <p v-if="saveError" class="mt-2 text-sm text-danger" role="alert">{{ saveError }}</p>
          </div>
        </section>

        <section v-if="current" class="card p-4 sm:p-5" aria-label="校验与写入">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <p class="flex items-center gap-2 text-sm font-medium text-math">
              <ClipboardCheck class="h-4 w-4" aria-hidden="true" /> 4–5 校验与写入
            </p>
            <button type="button" class="btn-ghost min-h-9 px-3 text-xs" :disabled="previewBusy || dirty" @click="runPreview">
              <LoaderCircle v-if="previewBusy" class="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              {{ previewBusy ? '校验中…' : '校验预览（不写库）' }}
            </button>
          </div>
          <p class="mt-1 text-xs leading-5 text-ink-faint">校验只做演练：列出问题、每题新增还是更新、字段差异。改过草稿后要重新校验。</p>

          <div v-if="dirty" class="mt-3 rounded-lg border border-warn/40 bg-warn/[0.06] px-3 py-2 text-sm text-warn" role="status">
            草稿有未保存的修改，先保存再校验。
          </div>

          <template v-if="report">
            <p v-if="previewStale" class="mt-3 rounded-lg border border-warn/40 bg-warn/[0.06] px-3 py-2 text-sm text-warn" role="status">
              预览已过期：草稿或题库有变动，请重新校验。
            </p>
            <div class="mt-3 flex flex-wrap gap-2">
              <span
                v-for="item in SUMMARY_LABELS"
                :key="item.key"
                class="rounded-full border px-2 py-0.5 text-2xs"
                :class="['conflict', 'invalid'].includes(item.key) && report.summary[item.key] > 0
                  ? 'border-warn/40 bg-warn/[0.06] text-warn'
                  : 'border-line text-ink-soft'"
              >{{ item.label }} {{ report.summary[item.key] }}</span>
            </div>
            <p class="mt-2 text-sm font-medium" :class="report.valid ? 'text-success' : 'text-warn'">
              {{ report.valid ? '校验通过：可以写入（仍待复核）' : '校验未通过：先处理下面的问题' }}
            </p>

            <ul v-if="report.issues.length > 0" class="mt-3 space-y-2">
              <li v-for="(issue, index) in report.issues" :key="`${issue.code}-${index}`" class="rounded-xl border border-warn/40 bg-warn/[0.06] px-4 py-2">
                <p class="text-xs font-medium text-warn">{{ issue.message }}</p>
                <p class="mt-0.5 break-all text-2xs text-ink-faint">
                  第 {{ issue.index < 0 ? '—' : issue.index + 1 }} 题 · {{ issue.source_key || '（缺 source_key）' }} · {{ issue.loc }} · {{ issue.code }}
                </p>
              </li>
            </ul>

            <ul v-if="planViews.length > 0" class="mt-3 space-y-2">
              <li v-for="row in planViews" :key="`${row.source_key}-${row.index}`" class="rounded-xl border border-line px-4 py-2">
                <p class="flex flex-wrap items-center gap-2 text-sm text-ink">
                  <span class="rounded-full border px-2 py-0.5 text-2xs" :class="row.action === 'conflict' ? 'border-warn/40 bg-warn/[0.06] text-warn' : 'border-line text-ink-soft'">
                    {{ ACTION_LABELS[row.action] ?? row.action }}
                  </span>
                  <span class="min-w-0 break-all text-2xs text-ink-faint">{{ row.source_key || '（缺 source_key）' }}</span>
                  <span v-if="row.reason" class="text-2xs text-ink-faint">{{ row.reason }}</span>
                </p>
                <ul v-if="row.diffs.length > 0" class="mt-1.5 space-y-0.5">
                  <li v-for="change in row.diffs" :key="change.field">
                    <details class="text-2xs">
                      <summary class="cursor-pointer break-words leading-5 text-ink-soft">{{ change.short }}</summary>
                      <div class="mt-1 space-y-1">
                        <p class="text-ink-faint">改前</p>
                        <pre class="overflow-x-auto whitespace-pre-wrap break-words rounded-lg bg-sand/40 px-3 py-2 leading-5 text-ink-soft">{{ change.before.full }}</pre>
                        <p class="text-ink-faint">改后</p>
                        <pre class="overflow-x-auto whitespace-pre-wrap break-words rounded-lg bg-sand/40 px-3 py-2 leading-5 text-ink-soft">{{ change.after.full }}</pre>
                      </div>
                    </details>
                  </li>
                </ul>
              </li>
            </ul>
          </template>
          <p v-else class="mt-3 text-sm leading-6 text-ink-soft">还没校验。点右上「校验预览」看这次会写入什么。</p>
          <p v-if="previewError" class="mt-2 text-sm text-danger" role="alert">{{ previewError }}</p>

          <div class="mt-4 rounded-xl border border-line p-4">
            <label class="flex min-h-11 cursor-pointer items-center gap-3">
              <input v-model="confirmChecked" type="checkbox" class="h-4 w-4 accent-[rgb(var(--c-math))]" :disabled="applyBusy" />
              <span class="text-sm text-ink">已核对来源授权、题干和差异</span>
            </label>
            <button type="button" class="btn-ink mt-3 h-11 w-full" :disabled="!applyReady || applyBusy" @click="runApply">
              <LoaderCircle v-if="applyBusy" class="h-4 w-4 animate-spin" aria-hidden="true" />
              确认写入题库（仍待复核）
            </button>
            <p v-if="applyHint && !applyBusy" class="mt-2 text-xs leading-5 text-ink-faint" role="status">{{ applyHint }}</p>
            <p v-if="applyError" class="mt-2 text-sm text-danger" role="alert">{{ applyError }}</p>
            <p class="mt-2 text-2xs leading-5 text-ink-faint">一批里有一处失败就整批不写；重复确认不会重复写入。</p>
          </div>

          <div v-if="receipt" class="mt-4 rounded-xl border border-math/30 bg-math/[0.05] p-4" role="status">
            <p class="text-sm font-semibold text-math">已写入（仍待复核）</p>
            <p class="mt-2 text-sm text-ink">
              修订 {{ receipt.revision }} · 新增 {{ receipt.created }} · 更新 {{ receipt.updated }} · 跳过 {{ receipt.skipped }}
            </p>
            <p class="mt-1 text-2xs leading-5 text-ink-faint">{{ receipt.applied_at }}</p>
            <ul class="mt-1 break-all text-2xs leading-5 text-ink-faint">
              <li v-for="key in receipt.source_keys" :key="key">{{ key }}</li>
            </ul>
          </div>
        </section>
      </div>
    </div>
  </div>
</template>
