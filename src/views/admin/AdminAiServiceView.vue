<script setup lang="ts">
import FilterResults from '@/components/FilterResults.vue'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  Activity,
  Boxes,
  ChevronLeft,
  ChevronRight,
  Fuel,
  Gauge,
  Hash,
  KeyRound,
  Plus,
  Server,
  Timer,
} from '@lucide/vue'
import { EmptyState, ErrorState, PageHeader, SegmentedTabs, Skeleton, StatusChip } from 'xiaobo-ui'
import type { TabItem } from 'xiaobo-ui'
import type {
  AdminAiKey,
  AdminAiModel,
  AdminAiOverview,
  AdminAiOverviewErrorRow,
  AdminAiOverviewModelRow,
  AdminAiPlanGate,
  AdminAiProvider,
  AdminAiProviderTestResult,
  AdminAiStatus,
} from '@/types/adminAi'
import {
  createAdminAiModel,
  createAdminAiProvider,
  deleteAdminAiProvider,
  discoverAdminAiProviderModels,
  fetchAdminAiKeys,
  fetchAdminAiModels,
  fetchAdminAiOverview,
  fetchAdminAiProviders,
  fetchAdminAiStatus,
  revokeAdminAiKey,
  rotateAdminAiProviderKey,
  testAdminAiProvider,
  updateAdminAiKey,
  updateAdminAiModel,
  updateAdminAiProvider,
} from '@/api/adminAi'
import { ApiError } from '@/api/client'
import AdminDrawer from '@/components/admin/AdminDrawer.vue'
import AiModelWorkflow, { type SaveWorkflowModelInput, type WorkflowAiModel } from '@/components/admin/AiModelWorkflow.vue'
import ModelLogo from '@/components/ModelLogo.vue'
import { useMock } from '@/lib/mode'
import { formatDate, formatDateTime, inputText, isExpired, periodLabel, periodOf, shiftPeriod } from '@/components/admin/format'
import { pushToast } from '@/components/admin/toast'
import { useCursorList } from '@/components/admin/useCursorList'

function failToast(e: unknown) {
  const code = e instanceof ApiError ? `（${e.code}）` : ''
  pushToast(`操作未能完成，请稍后重试${code}`, 'error')
}

const tabs: TabItem[] = [
  { key: 'workflow', title: '配置流程', icon: Activity },
  { key: 'models', title: '模型库存', icon: Boxes },
  { key: 'providers', title: '上游维护', icon: Server },
  { key: 'keys', title: '用户密钥', icon: KeyRound },
  { key: 'overview', title: '用量概览', icon: Gauge },
]
const tab = ref('workflow')

const currentPeriod = periodOf(new Date())

const overview = ref<AdminAiOverview | null>(null)
const status = ref<AdminAiStatus | null>(null)
const period = ref(currentPeriod)
const ovLoading = ref(true)
const ovError = ref(false)
const stLoading = ref(true)
const stError = ref(false)
let ovSeq = 0
let stSeq = 0

async function loadOverview() {
  const token = ++ovSeq
  ovLoading.value = true
  ovError.value = false
  try {
    const o = await fetchAdminAiOverview(period.value)
    if (token !== ovSeq) return
    overview.value = o
  } catch {
    if (token === ovSeq) ovError.value = true
  } finally {
    if (token === ovSeq) ovLoading.value = false
  }
}

async function loadStatus(silent = false) {
  const token = ++stSeq
  if (!silent) {
    stLoading.value = true
    stError.value = false
  }
  try {
    const s = await fetchAdminAiStatus()
    if (token !== stSeq) return
    status.value = s
  } catch {
    if (!silent && token === stSeq) stError.value = true
  } finally {
    if (token === stSeq) stLoading.value = false
  }
}

const canForward = computed(() => period.value < currentPeriod)

function shift(delta: number) {
  period.value = shiftPeriod(period.value, delta)
  void loadOverview()
}

const successRate = computed(() => {
  const o = overview.value
  if (!o || o.totals.calls <= 0) return null
  const ok = o.byStatus.find((s) => s.status === 'success')?.calls ?? 0
  return `${((ok / o.totals.calls) * 100).toFixed(1)}%`
})

function modelShare(row: AdminAiOverviewModelRow): number {
  const total = overview.value?.totals.units ?? 0
  if (!(row.units > 0) || total <= 0) return 0
  return Math.max(2, Math.round((row.units / total) * 100))
}

const errorTotal = computed(() => overview.value?.byErrorCode.reduce((acc, r) => acc + r.calls, 0) ?? 0)

function errorShare(row: AdminAiOverviewErrorRow): number {
  if (!(row.calls > 0) || errorTotal.value <= 0) return 0
  return Math.max(4, Math.round((row.calls / errorTotal.value) * 100))
}

const slotsPct = computed(() => {
  const s = status.value
  if (!s || s.slots.limit <= 0) return 0
  return Math.min(100, Math.round((s.slots.inUse / s.slots.limit) * 100))
})

const models = ref<AdminAiModel[]>([])
const modelsLoading = ref(true)
const modelsError = ref(false)
let modelsLoaded = false
let modelsSeq = 0

async function loadModels() {
  const token = ++modelsSeq
  modelsLoading.value = true
  modelsError.value = false
  try {
    const page = await fetchAdminAiModels(currentPeriod)
    if (token !== modelsSeq) return
    models.value = page.items
  } catch {
    if (token === modelsSeq) modelsError.value = true
  } finally {
    if (token === modelsSeq) modelsLoading.value = false
  }
}

const planGateLabel: Record<AdminAiPlanGate, string> = {
  free: 'Basic 及以上',
  premium: 'Plus 及以上',
  ultra: 'Pro 及以上',
  owner: '仅 owner',
}

const capabilityLabel: Record<string, string> = { text: '文本', vision: '图像理解', reasoning: '推理', thinking_toggle: '思考开关' }

function usageText(value: number | undefined): string {
  return typeof value === 'number' ? value.toLocaleString('zh-CN') : '—'
}

const modelBusyId = ref<number | null>(null)
const confirmDisableId = ref<number | null>(null)
let disableTimer: ReturnType<typeof setTimeout> | undefined

function requestModelToggle(m: AdminAiModel) {
  if (modelBusyId.value !== null) return
  if (m.enabled) {
    if (confirmDisableId.value !== m.id) {
      confirmDisableId.value = m.id
      clearTimeout(disableTimer)
      disableTimer = setTimeout(() => {
        confirmDisableId.value = null
      }, 2500)
      return
    }
    clearTimeout(disableTimer)
    confirmDisableId.value = null
    void setModelEnabled(m, false)
  } else {
    void setModelEnabled(m, true)
  }
}

async function setModelEnabled(m: AdminAiModel, enabled: boolean) {
  modelBusyId.value = m.id
  try {
    const { model } = await updateAdminAiModel(m.id, { enabled })
    Object.assign(m, model)
    pushToast(enabled ? `「${m.name}」已启用` : `「${m.name}」已停用，档位门以下的调用立即拒绝`)
  } catch (e) {
    failToast(e)
  } finally {
    modelBusyId.value = null
  }
}

const editOpen = ref(false)
const editing = ref<AdminAiModel | null>(null)
const editRate = ref('')
const editMinPlan = ref<AdminAiPlanGate | ''>('')
const editDisplayName = ref('')
const editLogoUrl = ref<string | null>(null)
const editProviderId = ref<number | ''>('')
const editSaving = ref(false)

function openEdit(m: AdminAiModel) {
  editing.value = m
  editRate.value = String(m.rate)
  editMinPlan.value = m.minPlan ?? ''
  editDisplayName.value = m.displayName ?? ''
  editLogoUrl.value = m.logoUrl ?? null
  editProviderId.value = m.providerId ?? ''
  editOpen.value = true
}

const editRateInvalid = computed(() => {
  const raw = inputText(editRate.value).trim()
  if (raw === '') return true
  const n = Number(raw)
  return !Number.isFinite(n) || n <= 0
})

async function saveEdit() {
  const m = editing.value
  if (!m || editRateInvalid.value || editSaving.value) return
  editSaving.value = true
  try {
    const displayName = editDisplayName.value.trim()
    const { model } = await updateAdminAiModel(m.id, {
      rate: Number(inputText(editRate.value)),
      minPlan: editMinPlan.value === '' ? null : editMinPlan.value,
      displayName: displayName === '' ? null : displayName,
      logoUrl: editLogoUrl.value,
      providerId: editProviderId.value === '' ? null : editProviderId.value,
      upstreamName: m.upstreamName ?? m.name,
    })
    Object.assign(m, model)
    editOpen.value = false
    pushToast('模型配置已保存')
  } catch (e) {
    failToast(e)
  } finally {
    editSaving.value = false
  }
}

const keyUserId = ref('')
const keyUserIdRaw = computed(() => inputText(keyUserId.value).trim())
const keyUserIdNum = computed(() => (keyUserIdRaw.value === '' ? undefined : Number(keyUserIdRaw.value)))
const keyUserInvalid = computed(
  () => keyUserIdRaw.value !== '' && !(Number.isInteger(keyUserIdNum.value) && (keyUserIdNum.value ?? 0) > 0),
)
const hasKeyFilter = computed(() => keyUserIdRaw.value !== '')

const keyList = useCursorList<AdminAiKey>((p) => {
  const userId = keyUserInvalid.value ? undefined : keyUserIdNum.value
  return fetchAdminAiKeys({ ...(userId !== undefined ? { userId } : {}), cursor: p.cursor, limit: p.limit })
})
const { rows: keyRows, loading: keyLoading, loadingMore: keyLoadingMore, loadError: keyLoadError, moreError: keyMoreError, hasMore: keyHasMore, reload: keyReload, loadMore: keyLoadMore } = keyList

let keyTimer: ReturnType<typeof setTimeout> | undefined

watch(keyUserId, () => {
  clearTimeout(keyTimer)
  keyTimer = setTimeout(() => {
    void keyReload()
  }, 300)
})

function keyChip(k: AdminAiKey): { tone: 'neutral' | 'success' | 'danger'; label: string } {
  if (isExpired(k.expiresAt)) return { tone: 'danger', label: '已过期' }
  if (!k.enabled) return { tone: 'neutral', label: '已停用' }
  return { tone: 'success', label: '启用中' }
}

const keyBusyId = ref<number | null>(null)
const confirmRevokeId = ref<number | null>(null)
let revokeTimer: ReturnType<typeof setTimeout> | undefined

async function toggleKey(k: AdminAiKey) {
  if (keyBusyId.value !== null) return
  keyBusyId.value = k.id
  try {
    await updateAdminAiKey(k.id, { enabled: !k.enabled })
    k.enabled = !k.enabled
    pushToast(k.enabled ? `「${k.name}」已启用` : `「${k.name}」已停用`)
  } catch (e) {
    failToast(e)
  } finally {
    keyBusyId.value = null
  }
}

function requestRevoke(k: AdminAiKey) {
  if (keyBusyId.value !== null) return
  if (confirmRevokeId.value !== k.id) {
    confirmRevokeId.value = k.id
    clearTimeout(revokeTimer)
    revokeTimer = setTimeout(() => {
      confirmRevokeId.value = null
    }, 2500)
    return
  }
  clearTimeout(revokeTimer)
  confirmRevokeId.value = null
  void doRevoke(k)
}

async function doRevoke(k: AdminAiKey) {
  keyBusyId.value = k.id
  try {
    await revokeAdminAiKey(k.id)
    keyRows.value = keyRows.value.filter((r) => r.id !== k.id)
    pushToast(`「${k.name}」已吊销，最多 30 秒内生效`)
  } catch (e) {
    failToast(e)
  } finally {
    keyBusyId.value = null
  }
}

const providers = ref<AdminAiProvider[]>([])
const provLoading = ref(true)
const provError = ref(false)
let provLoaded = false
let provSeq = 0

async function loadProviders(silent = false) {
  const token = ++provSeq
  if (!silent) {
    provLoading.value = true
    provError.value = false
  }
  try {
    const page = await fetchAdminAiProviders()
    if (token !== provSeq) return null
    providers.value = page.items
    provError.value = false
    return page.items
  } catch {
    if (token === provSeq) provError.value = true
    return null
  } finally {
    if (token === provSeq) provLoading.value = false
  }
}

const provName = ref('')
const provUrl = ref('')
const provKeyInput = ref('')
const provCreating = ref(false)

const provUrlInvalid = computed(() => {
  const raw = inputText(provUrl.value).trim()
  if (raw === '') return true
  try {
    return new URL(raw).host === ''
  } catch {
    return true
  }
})
const provFormInvalid = computed(
  () => inputText(provName.value).trim() === '' || provUrlInvalid.value || inputText(provKeyInput.value).trim() === '',
)

async function createProvider() {
  if (provFormInvalid.value || provCreating.value) return
  provCreating.value = true
  try {
    const { provider } = await createAdminAiProvider({
      name: inputText(provName.value).trim(),
      baseUrl: inputText(provUrl.value).trim(),
      apiKey: inputText(provKeyInput.value).trim(),
    })
    providers.value = [...providers.value, provider]
    void loadStatus(true)
    provName.value = ''
    provUrl.value = ''
    provKeyInput.value = ''
    pushToast(`上游「${provider.name}」已接入，密钥明文不再回显`)
  } catch (e) {
    failToast(e)
  } finally {
    provCreating.value = false
  }
}

async function workflowCreateProvider(input: { name: string; baseUrl: string; apiKey: string }) {
  const { provider } = await createAdminAiProvider(input)
  providers.value = [...providers.value, provider]
  void loadStatus(true)
  pushToast(`上游「${provider.name}」已接入，可继续发现模型`)
  return provider
}

async function workflowDiscoverModels(provider: AdminAiProvider) {
  const result = await discoverAdminAiProviderModels(provider.id)
  return result.items
}

async function workflowSaveModel(input: SaveWorkflowModelInput) {
  const payload = {
    providerId: input.providerId,
    upstreamName: input.upstreamName,
    displayName: input.displayName,
    logoUrl: input.logoUrl,
    contextWindow: input.contextWindow,
    maxOutputTokens: input.maxOutputTokens,
    capabilities: input.capabilities,
    reasoningEfforts: input.reasoningEfforts,
    defaultReasoningEffort: input.defaultReasoningEffort,
    rate: input.rate,
    minPlan: input.minPlan,
    enabled: input.enabled,
  }
  const { model } = input.id
    ? await updateAdminAiModel(input.id, payload)
    : await createAdminAiModel({ ...payload, name: input.name })
  return model
}

function workflowSaved(model: WorkflowAiModel) {
  const index = models.value.findIndex((item) => item.id === model.id)
  if (index >= 0) models.value[index] = model
  else models.value.unshift(model)
  void loadStatus(true)
  tab.value = 'models'
  pushToast(`模型「${model.displayName ?? model.name}」已保存并启用`)
}

const testingId = ref<number | null>(null)
const testResults = ref<Record<number, AdminAiProviderTestResult>>({})

function testResultOf(id: number): AdminAiProviderTestResult | null {
  return testResults.value[id] ?? null
}

async function runTest(p: AdminAiProvider) {
  if (testingId.value !== null) return
  testingId.value = p.id
  try {
    const r = await testAdminAiProvider(p.id)
    testResults.value = { ...testResults.value, [p.id]: r }
    await loadProviders(true)
    pushToast(
      r.ok ? `「${p.name}」连通正常（${r.latencyMs}ms）` : `「${p.name}」测试失败${r.errorCode ? `（${r.errorCode}）` : ''}`,
      r.ok ? 'success' : 'error',
    )
  } catch (e) {
    failToast(e)
  } finally {
    testingId.value = null
  }
}

const rotateOpen = ref(false)
const rotateTarget = ref<AdminAiProvider | null>(null)
const rotateKeyInput = ref('')
const rotateSaving = ref(false)

function openRotate(p: AdminAiProvider) {
  rotateTarget.value = p
  rotateKeyInput.value = ''
  rotateOpen.value = true
}

const rotateInvalid = computed(() => inputText(rotateKeyInput.value).trim() === '')

async function doRotate() {
  const p = rotateTarget.value
  if (!p || rotateInvalid.value || rotateSaving.value) return
  rotateSaving.value = true
  try {
    const { provider } = await rotateAdminAiProviderKey(p.id, inputText(rotateKeyInput.value).trim())
    const row = providers.value.find((it) => it.id === p.id)
    if (row) Object.assign(row, provider)
    void loadStatus(true)
    rotateKeyInput.value = ''
    rotateOpen.value = false
    pushToast(`「${p.name}」密钥已轮换，提示段更新为 ${provider.keyHint}`)
  } catch (e) {
    failToast(e)
  } finally {
    rotateSaving.value = false
  }
}

const provBusyId = ref<number | null>(null)
const confirmDeleteId = ref<number | null>(null)
let deleteTimer: ReturnType<typeof setTimeout> | undefined

async function toggleProvider(p: AdminAiProvider) {
  if (provBusyId.value !== null) return
  provBusyId.value = p.id
  try {
    const { provider } = await updateAdminAiProvider(p.id, { enabled: !p.enabled })
    Object.assign(p, provider)
    void loadStatus(true)
    pushToast(p.enabled ? `「${p.name}」已启用` : `「${p.name}」已停用，流量切到其余上游`)
  } catch (e) {
    failToast(e)
  } finally {
    provBusyId.value = null
  }
}

function requestDelete(p: AdminAiProvider) {
  if (provBusyId.value !== null) return
  if (confirmDeleteId.value !== p.id) {
    confirmDeleteId.value = p.id
    clearTimeout(deleteTimer)
    deleteTimer = setTimeout(() => {
      confirmDeleteId.value = null
    }, 2500)
    return
  }
  clearTimeout(deleteTimer)
  confirmDeleteId.value = null
  void doDelete(p)
}

async function doDelete(p: AdminAiProvider) {
  provBusyId.value = p.id
  try {
    await deleteAdminAiProvider(p.id)
    const refreshed = await loadProviders(true)
    const retained = refreshed?.find((provider) => provider.id === p.id)
    void loadStatus(true)
    if (modelsLoaded) void loadModels()
    pushToast(
      refreshed === null ? `「${p.name}」的请求已完成，暂时无法刷新上游状态。`
        : retained ? `「${p.name}」已停用，保留历史评价关联。`
          : `「${p.name}」已删除。`,
    )
  } catch (e) {
    failToast(e)
  } finally {
    provBusyId.value = null
  }
}

let keysLoaded = false

watch(tab, (t) => {
  if (t === 'workflow') {
    if (!modelsLoaded) { modelsLoaded = true; void loadModels() }
    if (!provLoaded) { provLoaded = true; void loadProviders() }
    return
  }
  if (t === 'overview') {
    void loadStatus(true)
    return
  }
  if (t === 'models' && !modelsLoaded) {
    modelsLoaded = true
    void loadModels()
  }
  if (t === 'keys' && !keysLoaded) {
    keysLoaded = true
    void keyReload()
  }
  if (t === 'providers' && !provLoaded) {
    provLoaded = true
    void loadProviders()
  }
})

onMounted(() => {
  modelsLoaded = true
  provLoaded = true
  void loadModels()
  void loadProviders()
  void loadOverview()
  void loadStatus()
})

onBeforeUnmount(() => {
  clearTimeout(keyTimer)
  clearTimeout(disableTimer)
  clearTimeout(revokeTimer)
  clearTimeout(deleteTimer)
})
</script>

<template>
  <div>
    <PageHeader
      eyebrow="运营台"
      title="AI 服务"
      desc="按「上游 → 发现模型 → 能力与定价」一条流程接入模型；模型库存、上游、密钥与用量分开维护。"
    />

    <div class="admin-ai-tabs mb-4">
      <SegmentedTabs v-model="tab" :tabs="tabs" aria-label="AI 服务子页" />
    </div>

    <AiModelWorkflow
      v-show="tab === 'workflow'"
      :providers="providers"
      :models="models as WorkflowAiModel[]"
      :demo="useMock"
      :create-provider="workflowCreateProvider"
      :discover-models="workflowDiscoverModels"
      :save-model="workflowSaveModel"
      @saved="workflowSaved"
    />

    <div v-show="tab === 'overview'" class="space-y-4">
      <div class="flex items-center gap-2">
        <button class="btn-ghost min-h-11 px-3" aria-label="上一月" @click="shift(-1)">
          <ChevronLeft class="h-4 w-4" aria-hidden="true" />
        </button>
        <span class="min-w-32 text-center text-sm font-medium tabular-nums text-ink" aria-live="polite">
          {{ periodLabel(period) }}
        </span>
        <button class="btn-ghost min-h-11 px-3" :disabled="!canForward" aria-label="下一月" @click="shift(1)">
          <ChevronRight class="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      <Transition name="study-load" mode="out-in">
      <div v-if="ovLoading" class="space-y-4">
        <Skeleton variant="block" />
        <Skeleton :lines="4" />
      </div>
      <ErrorState v-else-if="ovError" desc="AI 用量概览暂时拉取失败。" @retry="loadOverview" />
      <div v-else-if="overview" class="space-y-4">
        <div class="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <div class="card p-4">
            <span class="grid h-8 w-8 place-items-center rounded-lg bg-brand/[0.07]">
              <Hash class="h-4 w-4 text-brand" aria-hidden="true" />
            </span>
            <p class="mt-2.5 font-display text-3xl font-medium tabular-nums text-ink">
              {{ overview.totals.calls.toLocaleString('zh-CN') }}
            </p>
            <p class="text-[15px] text-ink-soft">总调用次数</p>
          </div>
          <div class="card p-4">
            <span class="grid h-8 w-8 place-items-center rounded-lg bg-math/[0.07]">
              <Fuel class="h-4 w-4 text-math" aria-hidden="true" />
            </span>
            <p class="mt-2.5 font-display text-3xl font-medium tabular-nums text-ink">
              {{ overview.totals.units.toLocaleString('zh-CN') }}
            </p>
            <p class="text-[15px] text-ink-soft">总 AF 消耗</p>
          </div>
          <div class="card p-4">
            <span class="grid h-8 w-8 place-items-center rounded-lg bg-success/10">
              <Activity class="h-4 w-4 text-success" aria-hidden="true" />
            </span>
            <p class="mt-2.5 font-display text-3xl font-medium tabular-nums text-ink">
              {{ successRate ?? '—' }}
            </p>
            <p class="text-[15px] text-ink-soft">调用成功率</p>
          </div>
          <div class="card p-4">
            <span class="grid h-8 w-8 place-items-center rounded-lg bg-ink/[0.05]">
              <Timer class="h-4 w-4 text-ink-soft" aria-hidden="true" />
            </span>
            <p class="mt-2.5 font-display text-3xl font-medium tabular-nums text-ink">
              {{ overview.latency ? `${overview.latency.p95Ms.toLocaleString('zh-CN')}ms` : '—' }}
            </p>
            <p class="text-[15px] text-ink-soft">P95 延迟</p>
          </div>
        </div>

        <div class="grid grid-cols-1 gap-4 xl:grid-cols-2">
          <div class="card p-4 md:p-5">
            <h2 class="font-display text-lg font-medium text-ink">Top 模型榜</h2>
            <EmptyState
              v-if="overview.byModel.length === 0"
              title="本月暂无调用"
              desc="有 AI 调用后，这里按 AF 消耗排出最活跃的模型。"
            />
            <ul v-else class="mt-4 space-y-4">
              <li v-for="m in overview.byModel" :key="m.model">
                <div class="flex items-baseline justify-between gap-3">
                  <span class="min-w-0 truncate font-mono text-xs text-ink-soft">{{ m.model }}</span>
                  <span class="shrink-0 tabular-nums text-sm text-ink">
                    {{ m.units.toLocaleString('zh-CN') }} AF
                    <span class="text-2xs text-ink-faint">（{{ m.calls.toLocaleString('zh-CN') }} 次）</span>
                  </span>
                </div>
                <div class="mt-1.5 h-1.5 overflow-hidden rounded-full bg-ink/[0.06]">
                  <div class="h-full rounded-full bg-brand" :style="{ width: `${modelShare(m)}%` }" />
                </div>
                <p class="mt-1 text-2xs text-ink-faint">
                  tokens：入 {{ m.promptTokens.toLocaleString('zh-CN') }} / 出 {{ m.completionTokens.toLocaleString('zh-CN') }}
                </p>
              </li>
            </ul>
          </div>

          <div class="card p-4 md:p-5">
            <h2 class="font-display text-lg font-medium text-ink">错误码分布</h2>
            <EmptyState
              v-if="overview.byErrorCode.length === 0"
              title="本月没有失败调用"
              desc="出现限流或上游错误时，这里会按错误码汇总。"
            />
            <ul v-else class="mt-4 space-y-4">
              <li v-for="e in overview.byErrorCode" :key="e.errorCode ?? 'unknown'">
                <div class="flex items-baseline justify-between gap-3">
                  <span class="min-w-0 truncate font-mono text-xs text-ink-soft">{{ e.errorCode ?? '未知错误' }}</span>
                  <span class="shrink-0 tabular-nums text-sm text-ink">
                    {{ e.calls.toLocaleString('zh-CN') }} 次
                    <span class="text-2xs text-ink-faint">（{{ ((e.calls / errorTotal) * 100).toFixed(0) }}%）</span>
                  </span>
                </div>
                <div class="mt-1.5 h-1.5 overflow-hidden rounded-full bg-ink/[0.06]">
                  <div class="h-full rounded-full bg-danger" :style="{ width: `${errorShare(e)}%` }" />
                </div>
              </li>
            </ul>
          </div>
        </div>

        <div class="card p-4 md:p-5">
          <h2 class="font-display text-lg font-medium text-ink">网关状态</h2>
          <Transition name="study-load" mode="out-in">
          <Skeleton v-if="stLoading" :lines="3" />
          <ErrorState v-else-if="stError" desc="网关状态暂时拉取失败。" @retry="() => loadStatus()" />
          <dl v-else-if="status" class="mt-4 grid grid-cols-1 gap-x-8 gap-y-4 sm:grid-cols-2 lg:grid-cols-3">
            <div>
              <dt class="text-2xs text-ink-faint">默认模型</dt>
              <dd class="mt-0.5 truncate font-mono text-sm text-ink">{{ status.defaultModel ?? '暂无可用模型' }}</dd>
            </div>
            <div>
              <dt class="text-2xs text-ink-faint">启用上游</dt>
              <dd class="mt-0.5 tabular-nums text-sm text-ink">{{ status.providersEnabled }} 个</dd>
            </div>
            <div>
              <dt class="text-2xs text-ink-faint">模型数</dt>
              <dd class="mt-0.5 tabular-nums text-sm text-ink">{{ status.modelCount }}</dd>
            </div>
            <div>
              <dt class="text-2xs text-ink-faint">限流存储</dt>
              <dd class="mt-0.5 text-sm text-ink">{{ status.rateLimitStore === 'redis' ? 'Redis（多进程共享）' : '内存（单进程）' }}</dd>
            </div>
            <div>
              <dt class="text-2xs text-ink-faint">OCR 引擎</dt>
              <dd class="mt-0.5 truncate font-mono text-sm text-ink">{{ status.ocrEngine }}</dd>
            </div>
            <div>
              <dt class="text-2xs text-ink-faint">并发槽位</dt>
              <dd class="mt-1">
                <p class="tabular-nums text-sm text-ink">
                  {{ status.slots.inUse }} / {{ status.slots.limit }} 在用
                  <span v-if="status.slots.waiting > 0" class="text-warn">（{{ status.slots.waiting }} 等待）</span>
                </p>
                <div class="mt-1.5 h-1.5 overflow-hidden rounded-full bg-ink/[0.06]">
                  <div class="h-full rounded-full bg-brand" :style="{ width: `${slotsPct}%` }" />
                </div>
              </dd>
            </div>
            <div v-if="status.pendingSettlements != null">
              <dt class="text-2xs text-ink-faint">待结算请求</dt>
              <dd class="mt-0.5 tabular-nums text-sm text-ink">{{ status.pendingSettlements }}</dd>
            </div>
            <div v-if="status.settlementFailures != null">
              <dt class="text-2xs text-ink-faint">结算失败次数</dt>
              <dd class="mt-0.5 tabular-nums text-sm" :class="status.settlementFailures > 0 ? 'text-warn' : 'text-ink'">{{ status.settlementFailures }}</dd>
            </div>
            <div v-if="status.activeReservations != null">
              <dt class="text-2xs text-ink-faint">活动额度预留</dt>
              <dd class="mt-0.5 tabular-nums text-sm text-ink">{{ status.activeReservations }}</dd>
            </div>
          </dl>
          </Transition>
          <p v-if="status && !status.upstreamConfigured" class="mt-3 text-2xs text-warn">
            尚未配置任何上游，AI 功能当前不可用。
          </p>
        </div>
      </div>
      </Transition>
    </div>

    <div v-show="tab === 'models'" class="card p-4 md:p-5">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="min-w-0">
          <h2 class="font-display text-lg font-medium text-ink">模型库存</h2>
          <p class="mt-1 text-2xs leading-5 text-ink-faint">倍率决定 AF 计价，档位门以下的用户无法选用对应模型。</p>
        </div>
        <button class="btn-ink min-h-11 shrink-0" @click="tab = 'workflow'">
          <Plus class="h-4 w-4" aria-hidden="true" />
          用配置流程添加
        </button>
      </div>
      <div class="mt-4">
        <Transition name="study-load" mode="out-in">
        <Skeleton v-if="modelsLoading" :lines="4" />
        <ErrorState v-else-if="modelsError" desc="模型列表暂时拉取失败。" @retry="loadModels" />
        <EmptyState v-else-if="models.length === 0" title="还没有配置模型" desc="新建第一个模型后，AI 网关才能按倍率转发请求。" />
        <ul v-else class="grid grid-cols-1 gap-3 xl:grid-cols-2">
          <li v-for="m in models" :key="m.id" class="card-interactive flex flex-col p-4 md:p-5">
            <div class="flex flex-wrap items-start justify-between gap-2">
              <div class="flex min-w-0 items-start gap-3">
                <ModelLogo :src="m.logoUrl ?? null" :name="m.displayName ?? m.name" size="sm" class="mt-0.5" />
                <div class="min-w-0">
                  <p class="break-words font-mono text-sm font-medium text-ink">{{ m.name }}</p>
                  <p class="mt-0.5 break-words text-xs text-ink-faint">{{ m.displayName ?? '未设置展示名' }}</p>
                </div>
              </div>
              <StatusChip :tone="m.enabled ? 'success' : 'neutral'" :label="m.enabled ? '启用中' : '已停用'" dot />
            </div>
            <dl class="mt-3 grid grid-cols-2 gap-x-5 gap-y-2.5">
              <div class="min-w-0">
                <dt class="text-2xs text-ink-faint">所属上游</dt>
                <dd class="mt-0.5 break-words text-sm" :class="m.providerId && m.providerName ? 'text-ink-soft' : 'text-warn'">
                  {{ m.providerName ?? '待绑定上游' }}
                </dd>
              </div>
              <div class="min-w-0">
                <dt class="text-2xs text-ink-faint">AF / 千 tokens</dt>
                <dd class="mt-0.5 tabular-nums text-sm text-ink">{{ m.rate }}</dd>
              </div>
              <div class="min-w-0">
                <dt class="text-2xs text-ink-faint">档位门</dt>
                <dd class="mt-0.5 break-words text-sm text-ink-soft">{{ m.minPlan ? planGateLabel[m.minPlan] : '不限' }}</dd>
              </div>
              <div class="min-w-0">
                <dt class="text-2xs text-ink-faint">本月调用 / AF</dt>
                <dd class="mt-0.5 tabular-nums text-sm text-ink">{{ usageText(m.usage?.calls) }} / {{ usageText(m.usage?.units) }}</dd>
              </div>
              <div v-if="m.contextWindow" class="min-w-0">
                <dt class="text-2xs text-ink-faint">上下文 / 最大输出</dt>
                <dd class="mt-0.5 tabular-nums text-sm text-ink-soft">
                  {{ m.contextWindow.toLocaleString('zh-CN') }}<template v-if="m.maxOutputTokens"> / {{ m.maxOutputTokens.toLocaleString('zh-CN') }}</template>
                </dd>
              </div>
              <div v-if="m.capabilities && m.capabilities.length" class="min-w-0">
                <dt class="text-2xs text-ink-faint">能力</dt>
                <dd class="mt-1 flex flex-wrap gap-1.5">
                  <span v-for="cap in m.capabilities" :key="cap" class="chip h-7 bg-ink/[0.05] text-2xs text-ink-soft">{{ capabilityLabel[cap] ?? cap }}</span>
                </dd>
              </div>
              <div v-if="m.reasoningEfforts && m.reasoningEfforts.length" class="col-span-2 min-w-0">
                <dt class="text-2xs text-ink-faint">思考强度{{ m.defaultReasoningEffort ? `（默认 ${m.defaultReasoningEffort}）` : '' }}</dt>
                <dd class="mt-1 flex flex-wrap gap-1.5">
                  <span v-for="effort in m.reasoningEfforts" :key="effort" class="chip h-7 bg-ink/[0.05] font-mono text-2xs text-ink-soft">{{ effort }}</span>
                </dd>
              </div>
            </dl>
            <div class="mt-auto flex flex-wrap items-center gap-2 border-t border-line pt-3">
              <button class="btn-ghost min-h-11 px-4" @click="openEdit(m)">编辑</button>
              <button
                class="btn-ghost min-h-11 px-4"
                :class="confirmDisableId === m.id ? 'text-danger' : ''"
                :disabled="modelBusyId === m.id"
                @click="requestModelToggle(m)"
              >
                {{ modelBusyId === m.id ? '处理中…' : m.enabled ? (confirmDisableId === m.id ? '再点一次确认停用' : '停用') : '启用' }}
              </button>
            </div>
          </li>
        </ul>
        </Transition>
      </div>
    </div>

    <div v-show="tab === 'keys'" class="card p-4 md:p-5">
      <div class="flex flex-wrap items-end justify-between gap-3">
        <div class="min-w-0">
          <h2 class="font-display text-lg font-medium text-ink">用户密钥</h2>
          <p class="mt-1 text-2xs leading-5 text-ink-faint">吊销最多 30 秒生效（多进程缓存）；停用/启用立即生效。</p>
        </div>
        <div class="w-full sm:w-44">
          <label class="label" for="ai-key-user-filter">按用户 ID 筛选</label>
          <input
            id="ai-key-user-filter"
            v-model="keyUserId"
            class="input"
            type="number"
            min="1"
            step="1"
            inputmode="numeric"
            placeholder="如 1，留空看全部"
          >
        </div>
      </div>
      <div class="mt-4">
        <Transition name="study-load" mode="out-in">
        <Skeleton v-if="keyLoading" :lines="4" />
        <ErrorState v-else-if="keyLoadError" desc="密钥列表暂时拉取失败。" @retry="keyReload" />
        <EmptyState
          v-else-if="keyRows.length === 0"
          title="没有可展示的密钥"
          :desc="hasKeyFilter ? '该用户还没有创建过密钥，换个 ID 或清空筛选。' : '还没有任何用户创建过 AI 密钥。'"
        >
          <template #action>
            <button v-if="hasKeyFilter" class="btn-ghost" @click="keyUserId = ''">清空筛选</button>
          </template>
        </EmptyState>
        <FilterResults v-else tag="ul" class="divide-y divide-line">
          <li v-for="k in keyRows" :key="k.id" class="py-4">
            <div class="flex flex-wrap items-start gap-x-6 gap-y-3">
              <div class="min-w-[11rem] flex-1">
                <p class="break-words text-sm font-medium text-ink">{{ k.name }}</p>
                <p class="mt-0.5 break-words text-xs text-ink-faint">{{ k.username }} · #{{ k.userId }}</p>
                <p class="mt-1 break-all font-mono text-2xs text-ink-soft">{{ k.keyHint }}</p>
              </div>
              <dl class="grid min-w-[12rem] flex-1 grid-cols-2 gap-x-5 gap-y-2.5 sm:grid-cols-3">
                <div class="min-w-0">
                  <dt class="text-2xs text-ink-faint">状态</dt>
                  <dd class="mt-1">
                    <StatusChip :tone="keyChip(k).tone" :label="keyChip(k).label" dot />
                    <p class="mt-1 break-words text-2xs" :class="isExpired(k.expiresAt) ? 'text-danger' : 'text-ink-faint'">
                      {{ k.expiresAt ? `至 ${formatDate(k.expiresAt)}` : '长期有效' }}
                    </p>
                  </dd>
                </div>
                <div class="min-w-0">
                  <dt class="text-2xs text-ink-faint">最近使用</dt>
                  <dd class="mt-0.5 tabular-nums text-sm text-ink-soft">{{ formatDateTime(k.lastUsedAt) }}</dd>
                </div>
                <div class="min-w-0">
                  <dt class="text-2xs text-ink-faint">本月调用 / AF</dt>
                  <dd class="mt-0.5 tabular-nums text-sm text-ink">{{ usageText(k.usage?.calls) }} / {{ usageText(k.usage?.units) }}</dd>
                </div>
              </dl>
              <div class="flex flex-wrap items-center gap-2">
                <button class="btn-ghost min-h-11 px-4" :disabled="keyBusyId === k.id" @click="toggleKey(k)">
                  {{ keyBusyId === k.id ? '处理中…' : k.enabled ? '停用' : '启用' }}
                </button>
                <button
                  class="btn-ghost min-h-11 px-4"
                  :class="confirmRevokeId === k.id ? 'text-danger' : ''"
                  :disabled="keyBusyId === k.id"
                  @click="requestRevoke(k)"
                >
                  {{ confirmRevokeId === k.id ? '再点一次确认吊销' : '吊销' }}
                </button>
              </div>
            </div>
          </li>
        </FilterResults>
        </Transition>
        <div v-if="keyHasMore || keyLoadingMore" class="mt-4 flex justify-center">
          <button class="btn-ghost min-h-11" :disabled="keyLoadingMore" @click="keyLoadMore">
            {{ keyLoadingMore ? '加载中…' : '加载更多' }}
          </button>
        </div>
        <p v-if="keyMoreError" class="mt-3 text-center text-xs text-danger">加载下一页失败，可再点一次「加载更多」</p>
      </div>
    </div>

    <div v-show="tab === 'providers'" class="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,360px)_minmax(0,1fr)]">
      <form class="card h-fit p-4 md:p-5" @submit.prevent="createProvider">
        <h2 class="font-display text-lg font-medium text-ink">接入新上游</h2>
        <p class="mt-1 text-2xs leading-5 text-ink-faint">密钥经密码框输入，入库后只保留提示段，明文不再回显。</p>
        <div class="mt-4 space-y-4">
          <div>
            <label class="label" for="prov-name">名称</label>
            <input id="prov-name" v-model="provName" class="input" type="text" maxlength="60" placeholder="如：DeepSeek 官方">
          </div>
          <div>
            <label class="label" for="prov-url">Base URL</label>
            <input id="prov-url" v-model="provUrl" class="input" type="text" placeholder="https://api.example.com/v1">
          </div>
          <div>
            <label class="label" for="prov-key">API Key</label>
            <input
              id="prov-key"
              v-model="provKeyInput"
              class="input"
              type="password"
              autocomplete="new-password"
              placeholder="sk-…"
            >
          </div>
        </div>
        <button type="submit" class="btn-ink mt-5 min-h-11 w-full" :disabled="provCreating || provFormInvalid">
          {{ provCreating ? '接入中…' : '接入上游' }}
        </button>
        <p v-if="provFormInvalid" class="mt-2 text-2xs text-warn">
          {{ provUrlInvalid ? 'Base URL 需为完整 http(s) 地址' : '名称、Base URL 与密钥都必填' }}
        </p>
      </form>

      <div class="card min-w-0 p-4 md:p-5">
        <div class="flex items-baseline justify-between gap-3">
          <h2 class="font-display text-lg font-medium text-ink">上游列表</h2>
          <p class="text-2xs text-ink-faint">有历史评价关联的上游会保留并停用。删除后，关联模型需在模型库存中重新绑定。</p>
        </div>
        <div class="mt-4">
          <Transition name="study-load" mode="out-in">
          <Skeleton v-if="provLoading" :lines="3" />
          <ErrorState v-else-if="provError" desc="上游列表暂时拉取失败。" @retry="() => loadProviders()" />
          <EmptyState
            v-else-if="providers.length === 0"
            title="没有配置任何上游"
            desc="AI 网关当前回落到环境变量配置的默认上游；在左侧接入第一个上游后即可在这里管理。"
          />
          <ul v-else class="divide-y divide-line">
            <li v-for="p in providers" :key="p.id" class="py-4">
              <div class="flex flex-wrap items-start gap-x-6 gap-y-3">
                <div class="min-w-[11rem] flex-1">
                  <p class="break-words text-sm font-medium text-ink">{{ p.name }}</p>
                  <p class="mt-0.5 break-all font-mono text-2xs text-ink-faint">{{ p.baseUrlHost }}</p>
                  <p class="mt-1 break-all font-mono text-2xs text-ink-soft">{{ p.keyHint }} · 接入于 {{ formatDate(p.createdAt) }}</p>
                </div>
                <dl class="grid min-w-[12rem] flex-1 grid-cols-2 gap-x-5 gap-y-2.5 sm:grid-cols-3">
                  <div class="min-w-0">
                    <dt class="text-2xs text-ink-faint">状态</dt>
                    <dd class="mt-1">
                      <StatusChip :tone="p.enabled ? 'success' : 'neutral'" :label="p.enabled ? '启用中' : '已停用'" dot />
                    </dd>
                  </div>
                  <div class="min-w-0">
                    <dt class="text-2xs text-ink-faint">优先级</dt>
                    <dd class="mt-0.5 tabular-nums text-sm text-ink-soft">{{ p.priority }}</dd>
                  </div>
                  <div class="min-w-0">
                    <dt class="text-2xs text-ink-faint">最近成功</dt>
                    <dd class="mt-0.5 tabular-nums text-sm text-ink-soft">{{ formatDateTime(p.lastOkAt) }}</dd>
                  </div>
                  <div class="col-span-2 min-w-0 sm:col-span-3">
                    <dt class="text-2xs text-ink-faint">最近错误</dt>
                    <dd v-if="p.lastErrorCode" class="mt-0.5 break-words text-xs text-danger">
                      {{ p.lastErrorCode }} · {{ formatDateTime(p.lastErrorAt) }}
                    </dd>
                    <dd v-else class="mt-0.5 text-sm text-ink-faint">—</dd>
                  </div>
                </dl>
                <div class="min-w-0">
                  <div class="flex flex-wrap items-center gap-2">
                    <button class="btn-ghost min-h-11 px-4" :disabled="testingId === p.id" @click="runTest(p)">
                      {{ testingId === p.id ? '测试中…' : '测试连接' }}
                    </button>
                    <button class="btn-ghost min-h-11 px-4" @click="openRotate(p)">轮换密钥</button>
                    <button class="btn-ghost min-h-11 px-4" :disabled="provBusyId === p.id" @click="toggleProvider(p)">
                      {{ provBusyId === p.id ? '处理中…' : p.enabled ? '停用' : '启用' }}
                    </button>
                    <button
                      class="btn-ghost min-h-11 px-4"
                      :class="confirmDeleteId === p.id ? 'text-danger' : ''"
                      :disabled="provBusyId === p.id"
                      @click="requestDelete(p)"
                    >
                      {{ confirmDeleteId === p.id ? '再点一次确认删除' : '删除' }}
                    </button>
                  </div>
                  <p
                    v-if="testResultOf(p.id)"
                    class="mt-1.5 break-words text-2xs"
                    :class="testResultOf(p.id)?.ok ? 'text-success' : 'text-danger'"
                  >
                    {{ testResultOf(p.id)?.ok
                      ? `连通 ${testResultOf(p.id)?.latencyMs}ms`
                      : `失败${testResultOf(p.id)?.errorCode ? `（${testResultOf(p.id)?.errorCode}）` : ''}` }}
                  </p>
                </div>
              </div>
            </li>
          </ul>
          </Transition>
        </div>
      </div>
    </div>

    <AdminDrawer
      :open="editOpen"
      :title="editing ? `编辑 ${editing.name}` : '编辑模型'"
      desc="倍率与档位门调整后对新调用立即生效"
      @close="editOpen = false"
    >
      <div v-if="editing" class="space-y-5">
        <div>
          <label class="label" :for="`model-rate-${editing.id}`">倍率（正数，可带小数）</label>
          <input
            :id="`model-rate-${editing.id}`"
            v-model="editRate"
            class="input"
            type="number"
            min="0.1"
            step="0.1"
            inputmode="decimal"
            :disabled="editSaving"
          >
          <p v-if="editRateInvalid" class="mt-1.5 text-2xs text-warn">倍率需为正数</p>
        </div>
        <div>
          <label class="label" :for="`model-plan-${editing.id}`">档位门</label>
          <select :id="`model-plan-${editing.id}`" v-model="editMinPlan" class="input" :disabled="editSaving">
            <option value="">不限</option>
            <option value="free">Basic 及以上</option>
            <option value="premium">Plus 及以上</option>
            <option value="ultra">Pro 及以上</option>
            <option value="owner">仅 owner</option>
          </select>
        </div>
        <div>
          <label class="label" :for="`model-display-${editing.id}`">展示名（可选）</label>
          <input
            :id="`model-display-${editing.id}`"
            v-model="editDisplayName"
            class="input"
            type="text"
            maxlength="60"
            :disabled="editSaving"
          >
        </div>
        <div>
          <span class="label">模型 Logo（可选）</span>
          <div class="mt-2">
            <ModelLogo :key="editing.id" v-model:src="editLogoUrl" :name="editDisplayName || editing.name" size="lg" editable :disabled="editSaving" />
          </div>
        </div>
        <div>
          <label class="label" :for="`model-provider-${editing.id}`">所属上游</label>
          <select :id="`model-provider-${editing.id}`" v-model="editProviderId" class="input" :disabled="editSaving">
            <option value="">待绑定，不指定上游</option>
            <option v-for="provider in providers" :key="provider.id" :value="provider.id">{{ provider.name }} · {{ provider.baseUrlHost }}</option>
          </select>
          <p v-if="!editing.providerId" class="mt-1.5 text-2xs leading-5 text-warn">旧模型尚未绑定上游。选择后使用模型名作为上游标识，保存即完成重绑。</p>
        </div>
        <button class="btn-ink min-h-11 w-full" :disabled="editSaving || editRateInvalid" @click="saveEdit">
          {{ editSaving ? '保存中…' : '保存修改' }}
        </button>
      </div>
    </AdminDrawer>

    <AdminDrawer
      :open="rotateOpen"
      :title="rotateTarget ? `轮换 ${rotateTarget.name} 密钥` : '轮换密钥'"
      desc="提交后新密钥立即生效，旧密钥作废"
      @close="rotateOpen = false"
    >
      <form v-if="rotateTarget" class="space-y-5" @submit.prevent="doRotate">
        <p class="rounded-xl border border-line bg-paper p-4 text-sm leading-6 text-ink-soft">
          当前提示段 <span class="font-mono text-ink">{{ rotateTarget.keyHint }}</span>，仅用于辨认，无法还原明文。
        </p>
        <div>
          <label class="label" :for="`rotate-key-${rotateTarget.id}`">新 API Key</label>
          <input
            :id="`rotate-key-${rotateTarget.id}`"
            v-model="rotateKeyInput"
            class="input"
            type="password"
            autocomplete="new-password"
            placeholder="sk-…"
          >
        </div>
        <button type="submit" class="btn-ink min-h-11 w-full" :disabled="rotateSaving || rotateInvalid">
          {{ rotateSaving ? '轮换中…' : '确认轮换' }}
        </button>
        <p class="text-2xs leading-5 text-ink-faint">明文只在本次提交中出现，之后仅保留提示段。</p>
      </form>
    </AdminDrawer>
  </div>
</template>

<style scoped>
.admin-ai-tabs :deep(*) {
  scrollbar-width: none;
  -ms-overflow-style: none;
}

.admin-ai-tabs :deep(*::-webkit-scrollbar) {
  display: none;
}
</style>
