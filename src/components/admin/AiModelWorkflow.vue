<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowLeft, ArrowRight, Boxes, Check, ChevronRight, CircleDollarSign, LoaderCircle, Plus, ScanSearch, Server, Settings2 } from 'lucide-vue-next'
import { EmptyState, StatusChip } from 'xiaobo-ui'
import ModelLogo from '@/components/ModelLogo.vue'
import type { AdminAiModel, AdminAiPlanGate, AdminAiProvider } from '@/types/adminAi'

export type AiCapability = 'text' | 'vision' | 'reasoning' | 'thinking_toggle'
export interface DiscoveredAiModel {
  id?: number
  upstreamName: string
  name?: string | null
  displayName?: string | null
  logoUrl?: string | null
  contextWindow?: number | null
  maxOutputTokens?: number | null
  capabilities?: AiCapability[]
  reasoningEfforts?: string[]
  reasoningEffortsKnown?: boolean
  defaultReasoningEffort?: string | null
  rate?: number | null
  minPlan?: AdminAiPlanGate | null
}
export type WorkflowAiModel = AdminAiModel
export interface SaveWorkflowModelInput {
  id?: number
  providerId: number
  upstreamName: string
  name: string
  displayName: string
  logoUrl: string | null
  contextWindow: number | null
  maxOutputTokens: number | null
  capabilities: AiCapability[]
  reasoningEfforts: string[]
  defaultReasoningEffort: string | null
  rate: number
  minPlan: AdminAiPlanGate | null
  enabled: boolean
}

const props = defineProps<{
  providers: AdminAiProvider[]
  models: WorkflowAiModel[]
  demo?: boolean
  createProvider: (input: { name: string; baseUrl: string; apiKey: string }) => Promise<AdminAiProvider>
  discoverModels?: (provider: AdminAiProvider) => Promise<DiscoveredAiModel[]>
  saveModel?: (input: SaveWorkflowModelInput) => Promise<WorkflowAiModel>
}>()
const emit = defineEmits<{ saved: [model: WorkflowAiModel] }>()
const steps = [{ label: '选择上游', icon: Server }, { label: '发现模型', icon: ScanSearch }, { label: '能力配置', icon: Settings2 }, { label: '定价确认', icon: CircleDollarSign }]
const step = ref(1)
const providerId = ref<number | null>(null)
const provider = computed(() => props.providers.find((item) => item.id === providerId.value) ?? null)
const providerFormOpen = ref(false)
const providerName = ref('')
const providerUrl = ref('')
const providerKey = ref('')
const providerBusy = ref(false)
const providerError = ref('')
const discovering = ref(false)
const discoverError = ref('')
const discovered = ref<DiscoveredAiModel[]>([])
const created = ref<WorkflowAiModel[]>([])
const selectedName = ref('')
const selected = computed(() => [...configured.value, ...discovered.value].find((item) => item.upstreamName === selectedName.value || item.name === selectedName.value) ?? null)
const configured = computed(() => [...new Map([...props.models, ...created.value].filter((item) => item.providerId === providerId.value).map((item) => [item.id, item])).values()])
const displayName = ref('')
const logoUrl = ref<string | null>(null)
const platformName = ref('')
const contextWindow = ref('')
const maxOutputTokens = ref('')
const capabilities = ref<AiCapability[]>(['text'])
const reasoningOptions = ref<string[]>([])
const reasoningEfforts = ref<string[]>([])
const reasoningCustom = ref('')
const reasoningKnown = ref(false)
const useUpstreamDefaultReasoning = ref(false)
const defaultReasoningEffort = ref('')
const rate = ref('1')
const minPlan = ref<AdminAiPlanGate | ''>('')
const saving = ref(false)
const saveError = ref('')
const savedName = ref('')
const planLabels: Record<AdminAiPlanGate, string> = { free: 'Basic 及以上', premium: 'Plus 及以上', ultra: 'Pro 及以上', owner: '仅 owner' }
const capabilityOptions: Array<{ key: AiCapability; label: string; hint?: string }> = [
  { key: 'text', label: '文本' },
  { key: 'vision', label: '图像理解' },
  { key: 'reasoning', label: '推理', hint: '支持推理能力与思考强度（reasoning_effort）' },
  { key: 'thinking_toggle', label: '思考开关', hint: '学生端可切换思考，向上游发 thinking.type: enabled / disabled' },
]
const commonEfforts = ['low', 'medium', 'high', 'max']
const parsedContext = computed(() => (contextWindow.value.trim() === '' ? null : Number(contextWindow.value)))
const parsedMaxOutput = computed(() => (maxOutputTokens.value.trim() === '' ? null : Number(maxOutputTokens.value)))
const validNumbers = computed(() => {
  const ctx = parsedContext.value
  const max = parsedMaxOutput.value
  const ctxOk = ctx === null || (Number.isInteger(ctx) && ctx > 0)
  const maxOk = max === null || (Number.isInteger(max) && max > 0)
  const orderOk = ctx === null || max === null || (max > 0 && max <= (ctx ?? 0))
  return ctxOk && maxOk && orderOk
})
const validPrice = computed(() => Number.isFinite(Number(rate.value)) && Number(rate.value) > 0)
const effectiveReasoningEfforts = computed(() => {
  if (!capabilities.value.includes('reasoning') || useUpstreamDefaultReasoning.value) return []
  const custom = reasoningCustom.value.split(/[,，]/).map((item) => item.trim()).filter(Boolean)
  return [...new Set([...reasoningEfforts.value, ...custom])]
})
const priceExample = computed(() => validPrice.value ? Number((Number(rate.value) * 10).toFixed(4)) : 0)
const canDiscover = computed(() => props.demo === true || typeof props.discoverModels === 'function')
const canSave = computed(() => props.demo === true || typeof props.saveModel === 'function')

function chooseProvider(item: AdminAiProvider) {
  providerId.value = item.id
  discovered.value = []
  selectedName.value = ''
  discoverError.value = ''
  savedName.value = ''
  step.value = 2
}

async function addProvider() {
  providerError.value = ''
  if (!providerName.value.trim() || !providerKey.value.trim()) {
    providerError.value = '请填写名称与 API Key。'
    return
  }
  try {
    const url = new URL(providerUrl.value.trim())
    if (!['http:', 'https:'].includes(url.protocol)) throw new Error('protocol')
  } catch {
    providerError.value = 'Base URL 需为完整的 http(s) 地址。'
    return
  }
  providerBusy.value = true
  try {
    const createdProvider = await props.createProvider({ name: providerName.value.trim(), baseUrl: providerUrl.value.trim(), apiKey: providerKey.value.trim() })
    providerName.value = ''
    providerUrl.value = ''
    providerKey.value = ''
    providerFormOpen.value = false
    chooseProvider(createdProvider)
  } catch (cause) {
    providerError.value = cause instanceof Error ? cause.message : '上游接入失败，请重试。'
  } finally {
    providerBusy.value = false
  }
}

async function discoverModels() {
  const current = provider.value
  if (!current || discovering.value) return
  if (!props.demo && !props.discoverModels) return
  discovering.value = true
  discoverError.value = ''
  try {
    discovered.value = props.demo
      ? [
          { upstreamName: 'demo-chat', displayName: '演示通用模型', contextWindow: 128000, maxOutputTokens: 8192, capabilities: ['text'], reasoningEfforts: [], reasoningEffortsKnown: false, rate: 1 },
          { upstreamName: 'demo-reasoner', displayName: '演示推理模型', contextWindow: 200000, maxOutputTokens: 16384, capabilities: ['text', 'reasoning'], reasoningEfforts: ['low', 'medium', 'high'], reasoningEffortsKnown: true, defaultReasoningEffort: 'medium', rate: 3 },
          { upstreamName: 'demo-vision', displayName: '演示视觉模型', contextWindow: 65536, maxOutputTokens: 4096, capabilities: ['text', 'vision'], reasoningEfforts: [], reasoningEffortsKnown: false, rate: 2 },
        ]
      : await props.discoverModels!(current)
  } catch (cause) {
    discoverError.value = cause instanceof Error ? cause.message : '模型发现失败，请检查上游后重试。'
  } finally {
    discovering.value = false
  }
}

function selectModel(model: DiscoveredAiModel | WorkflowAiModel) {
  selectedName.value = model.upstreamName || model.name || ''
  displayName.value = model.displayName ?? model.name ?? model.upstreamName ?? ''
  logoUrl.value = model.logoUrl ?? null
  platformName.value = model.name ?? model.upstreamName ?? ''
  contextWindow.value = model.contextWindow ? String(model.contextWindow) : ''
  maxOutputTokens.value = model.maxOutputTokens ? String(model.maxOutputTokens) : ''
  const defaultCapabilities: AiCapability[] = ['text']
  capabilities.value = [...(model.capabilities?.length ? model.capabilities : defaultCapabilities)]
  reasoningOptions.value = [...(model.reasoningEfforts ?? [])]
  reasoningEfforts.value = [...(model.reasoningEfforts ?? [])]
  reasoningCustom.value = ''
  useUpstreamDefaultReasoning.value = false
  reasoningKnown.value = model.reasoningEffortsKnown ?? Boolean(model.reasoningEfforts?.length)
  const upstreamDefault = model.defaultReasoningEffort
  defaultReasoningEffort.value = upstreamDefault && (model.reasoningEfforts ?? []).includes(upstreamDefault) ? upstreamDefault : ''
  rate.value = String(model.rate ?? 1)
  minPlan.value = model.minPlan ?? ''
  savedName.value = ''
  saveError.value = ''
  step.value = 3
}

function toggleCapability(capability: AiCapability) {
  if (capability === 'text') return
  capabilities.value = capabilities.value.includes(capability) ? capabilities.value.filter((item) => item !== capability) : [...capabilities.value, capability]
  if (capability !== 'reasoning') return
  if (!capabilities.value.includes('reasoning')) {
    reasoningEfforts.value = []
    reasoningCustom.value = ''
    useUpstreamDefaultReasoning.value = false
    defaultReasoningEffort.value = ''
  } else {
    reasoningEfforts.value = [...reasoningOptions.value]
    if (defaultReasoningEffort.value && !effectiveReasoningEfforts.value.includes(defaultReasoningEffort.value)) {
      defaultReasoningEffort.value = ''
    }
  }
}

function toggleEffort(value: string) {
  reasoningEfforts.value = reasoningEfforts.value.includes(value)
    ? reasoningEfforts.value.filter((item) => item !== value)
    : [...reasoningEfforts.value, value]
  if (defaultReasoningEffort.value && !effectiveReasoningEfforts.value.includes(defaultReasoningEffort.value)) {
    defaultReasoningEffort.value = ''
  }
}

function goPrice() {
  saveError.value = ''
  if (!platformName.value.trim() || !validNumbers.value) {
    saveError.value = '模型标识必填；上下文与最大输出留空表示未声明，填写时需为正整数，且最大输出不能超过上下文。'
    return
  }
  if (capabilities.value.includes('reasoning') && !useUpstreamDefaultReasoning.value) {
    if (!effectiveReasoningEfforts.value.length) {
      saveError.value = '请填写或选择思考强度，或勾选“使用上游默认思考设置”。'
      return
    }
    if (defaultReasoningEffort.value && !effectiveReasoningEfforts.value.includes(defaultReasoningEffort.value)) {
      saveError.value = '默认强度必须属于已填写的思考强度列表。'
      return
    }
  }
  step.value = 4
}

async function saveModel() {
  const currentProvider = provider.value
  const currentModel = selected.value
  if (!currentProvider || !currentModel || saving.value || !validPrice.value) return
  if (!props.demo && !props.saveModel) {
    saveError.value = '模型保存接口尚未连接。'
    return
  }
  saving.value = true
  saveError.value = ''
  const hasReasoning = capabilities.value.includes('reasoning')
  const savedEfforts = hasReasoning ? effectiveReasoningEfforts.value : []
  const savedDefaultEffort = hasReasoning && savedEfforts.length && savedEfforts.includes(defaultReasoningEffort.value) ? defaultReasoningEffort.value : null
  const input: SaveWorkflowModelInput = {
    ...(typeof currentModel.id === 'number' ? { id: currentModel.id } : {}),
    providerId: currentProvider.id,
    upstreamName: currentModel.upstreamName ?? currentModel.name ?? '',
    name: platformName.value.trim(),
    displayName: displayName.value.trim(),
    logoUrl: logoUrl.value,
    contextWindow: parsedContext.value,
    maxOutputTokens: parsedMaxOutput.value,
    capabilities: capabilities.value,
    reasoningEfforts: savedEfforts,
    defaultReasoningEffort: savedDefaultEffort,
    rate: Number(rate.value),
    minPlan: minPlan.value || null,
    enabled: true,
  }
  try {
    const model = props.saveModel ? await props.saveModel(input) : {
      ...input, id: currentModel.id ?? Date.now(), updatedBy: 1, updatedAt: new Date().toISOString(), usage: null, providerName: currentProvider.name,
    } as WorkflowAiModel
    const savedModel = {
      ...model,
      ...input,
      id: model.id,
      providerId: model.providerId ?? currentProvider.id,
      upstreamName: model.upstreamName ?? input.upstreamName,
    } as WorkflowAiModel
    created.value = [...created.value.filter((item) => item.id !== savedModel.id), savedModel]
    savedName.value = savedModel.displayName ?? savedModel.name
    emit('saved', savedModel)
  } catch (cause) {
    saveError.value = cause instanceof Error ? cause.message : '模型保存失败，请重试。'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <section class="card overflow-hidden" aria-labelledby="ai-workflow-title" data-od-id="ai-model-workflow">
    <div class="border-b border-line p-4 sm:p-5">
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div class="min-w-0">
          <h2 id="ai-workflow-title" class="font-display text-xl font-medium text-ink">接入模型，一条流程走完</h2>
          <p class="mt-1.5 max-w-2xl text-sm leading-7 text-ink-soft">先确定上游，再发现模型、配置能力，最后确认平台价格。模型始终有明确的上游归属。</p>
        </div>
        <StatusChip v-if="demo" label="演示流程" tone="neutral" />
      </div>
      <ol class="mt-5 grid grid-cols-2 gap-2 sm:grid-cols-4" aria-label="模型接入进度">
        <li v-for="(item, index) in steps" :key="item.label">
          <button
            type="button"
            class="flex min-h-14 w-full items-center gap-2.5 rounded-xl border px-3 text-left transition-colors"
            :class="step === index + 1
              ? 'border-brand/40 bg-brand/[0.06]'
              : index + 1 < step
                ? 'border-line bg-surface hover:bg-ink/[0.03]'
                : 'border-line bg-surface'"
            :aria-current="step === index + 1 ? 'step' : undefined"
            :disabled="index + 1 > step"
            @click="step = index + 1"
          >
            <span
              class="grid size-8 shrink-0 place-items-center rounded-full text-xs font-medium"
              :class="step === index + 1
                ? 'bg-brand text-on-accent'
                : index + 1 < step
                  ? 'bg-ink/[0.08] text-ink'
                  : 'bg-ink/[0.04] text-ink-faint'"
            >
              <Check v-if="index + 1 < step" class="size-4" aria-hidden="true" />
              <template v-else>{{ index + 1 }}</template>
            </span>
            <span class="flex min-w-0 items-center gap-1.5">
              <component :is="item.icon" class="size-4 shrink-0 text-ink-faint" aria-hidden="true" />
              <span class="min-w-0 text-xs font-medium" :class="step === index + 1 ? 'text-brand' : index + 1 < step ? 'text-ink' : 'text-ink-faint'">
                {{ item.label }}
              </span>
            </span>
          </button>
        </li>
      </ol>
    </div>

    <div class="p-4 sm:p-5">
      <div v-show="step === 1" class="space-y-4">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div class="min-w-0">
            <h3 class="font-display text-lg font-medium text-ink">第一步 · 选择上游</h3>
            <p class="mt-1 text-sm leading-6 text-ink-soft">模型必须归属于一个上游 API。选一个已有上游，或先接入新上游。</p>
          </div>
          <button type="button" class="btn-ink min-h-10 shrink-0" @click="providerFormOpen = !providerFormOpen">
            <Plus class="size-4" aria-hidden="true" />接入上游
          </button>
        </div>

        <form v-if="providerFormOpen" class="rounded-xl border border-line bg-paper p-4" @submit.prevent="addProvider">
          <div class="grid gap-4 md:grid-cols-2">
            <label class="block text-xs font-medium text-ink">
              名称
              <input v-model="providerName" class="input mt-1.5" maxlength="60" placeholder="如：模型服务官方">
            </label>
            <label class="block text-xs font-medium text-ink">
              Base URL
              <input v-model="providerUrl" class="input mt-1.5 font-mono text-xs" placeholder="https://api.example.com/v1">
            </label>
          </div>
          <label class="mt-4 block text-xs font-medium text-ink">
            API Key
            <input v-model="providerKey" type="password" autocomplete="new-password" class="input mt-1.5 font-mono" placeholder="只在本次提交中使用">
          </label>
          <p class="mt-2 text-2xs leading-5 text-ink-faint">保存后只显示密钥提示段，不回显明文。</p>
          <p v-if="providerError" class="mt-2 text-xs leading-5 text-danger" role="alert">{{ providerError }}</p>
          <div class="mt-4 flex flex-wrap gap-2">
            <button type="submit" class="btn-brand min-h-10" :disabled="providerBusy">
              <LoaderCircle v-if="providerBusy" class="size-4 animate-spin" />
              {{ providerBusy ? '接入中…' : '保存并选择' }}
            </button>
            <button type="button" class="btn-ghost min-h-10" @click="providerFormOpen = false">取消</button>
          </div>
        </form>

        <EmptyState v-if="!providers.length && !providerFormOpen" :icon="Server" title="还没有上游" desc="先接入上游 API，密钥只用于服务端转发。" />

        <ul v-else class="divide-y divide-line">
          <li v-for="item in providers" :key="item.id">
            <button type="button" class="group flex min-h-16 w-full min-w-0 items-center gap-3 py-3.5 text-left" @click="chooseProvider(item)">
              <span class="grid size-10 shrink-0 place-items-center rounded-xl bg-ink/[0.05] text-ink-soft">
                <Server class="size-4" aria-hidden="true" />
              </span>
              <span class="min-w-0 flex-1">
                <span class="block break-words text-sm font-medium text-ink">{{ item.name }}</span>
                <span class="mt-0.5 block break-words font-mono text-2xs text-ink-faint">{{ item.baseUrlHost }} · {{ item.keyHint }}</span>
              </span>
              <StatusChip :tone="item.enabled ? 'success' : 'neutral'" :label="item.enabled ? '启用中' : '已停用'" dot />
              <ChevronRight class="size-4 shrink-0 text-ink-faint transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
            </button>
          </li>
        </ul>
      </div>

      <div v-show="step === 2" class="space-y-4">
        <button type="button" class="btn-ghost -ml-2 min-h-9 px-2 text-xs" @click="step = 1">
          <ArrowLeft class="size-4" aria-hidden="true" />重新选择上游
        </button>
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div class="min-w-0">
            <h3 class="font-display text-lg font-medium text-ink">第二步 · 发现模型</h3>
            <p class="mt-1 break-words font-mono text-xs text-ink-faint">{{ provider?.name }} · {{ provider?.baseUrlHost }}</p>
          </div>
          <button type="button" class="btn-ink min-h-10 shrink-0" :disabled="discovering || !canDiscover" @click="discoverModels">
            <LoaderCircle v-if="discovering" class="size-4 animate-spin" />
            <ScanSearch v-else class="size-4" aria-hidden="true" />
            {{ discovering ? '正在发现…' : canDiscover ? '发现模型' : '发现接口待接入' }}
          </button>
        </div>
        <p v-if="discoverError" class="text-xs leading-5 text-danger" role="alert">{{ discoverError }}</p>

        <EmptyState
          v-if="!discovered.length && !configured.length"
          :icon="Boxes"
          title="还没有选择模型"
          :desc="canDiscover ? '点击“发现模型”读取这个上游的模型列表。' : '模型发现接口连接后，可在这里读取并选择。'"
        />

        <div v-if="discovered.length">
          <h4 class="text-xs font-medium text-ink">从上游发现 · {{ discovered.length }}</h4>
          <ul class="mt-2 grid gap-2 md:grid-cols-2">
            <li v-for="model in discovered" :key="model.upstreamName">
              <button
                type="button"
                class="min-h-20 w-full min-w-0 rounded-xl border border-line p-3.5 text-left transition-colors hover:border-brand/40 hover:bg-brand/[0.03]"
                @click="selectModel(model)"
              >
                <span class="block break-all font-mono text-sm text-ink">{{ model.upstreamName }}</span>
                <span class="mt-1 block break-words text-xs leading-5 text-ink-faint">
                  {{ model.displayName || '待设置展示名' }}
                  <template v-if="model.contextWindow"> · {{ model.contextWindow.toLocaleString('zh-CN') }} 上下文</template>
                </span>
              </button>
            </li>
          </ul>
        </div>

        <div v-if="configured.length" class="border-t border-line pt-4">
          <h4 class="text-xs font-medium text-ink">此上游已配置 · {{ configured.length }}</h4>
          <ul class="mt-2 divide-y divide-line">
            <li v-for="model in configured" :key="model.id" class="flex flex-wrap items-center gap-3 py-3.5">
              <ModelLogo :src="model.logoUrl ?? null" :name="model.displayName || model.name" size="sm" />
              <span class="min-w-0 flex-1">
                <span class="block break-words text-sm text-ink">{{ model.displayName || model.name }}</span>
                <span class="block break-all font-mono text-2xs text-ink-faint">{{ model.upstreamName || model.name }}</span>
              </span>
              <button type="button" class="btn-ghost min-h-9 shrink-0" @click="selectModel(model)">编辑配置</button>
            </li>
          </ul>
        </div>
      </div>

      <form v-show="step === 3" class="space-y-5" @submit.prevent="goPrice">
        <button type="button" class="btn-ghost -ml-2 min-h-9 px-2 text-xs" @click="step = 2">
          <ArrowLeft class="size-4" aria-hidden="true" />重选模型
        </button>
        <div>
          <h3 class="font-display text-lg font-medium text-ink">第三步 · 能力与上下文</h3>
          <p class="mt-1 break-all font-mono text-xs text-ink-faint">{{ selected?.upstreamName }}</p>
        </div>

        <div class="grid gap-4 md:grid-cols-2">
          <label class="block text-xs font-medium text-ink">
            平台模型标识
            <input v-model="platformName" class="input mt-1.5 font-mono text-xs" maxlength="128" :disabled="Boolean(selected?.id)" required>
          </label>
          <label class="block text-xs font-medium text-ink">
            对学生展示名
            <input v-model="displayName" class="input mt-1.5" maxlength="128" placeholder="留空则学生看到模型标识">
          </label>
          <label class="block text-xs font-medium text-ink">
            上下文 tokens
            <input v-model="contextWindow" type="number" min="1" step="1" class="input mt-1.5">
          </label>
          <label class="block text-xs font-medium text-ink">
            最大输出 tokens
            <input v-model="maxOutputTokens" type="number" min="1" step="1" class="input mt-1.5">
          </label>
        </div>

        <div class="rounded-xl border border-line bg-paper p-4">
          <h4 class="text-xs font-medium text-ink">模型 Logo</h4>
          <p class="mt-1 text-2xs leading-5 text-ink-faint">给学生端的模型选择列表配一张小图标，方便一眼认出模型。</p>
          <div class="mt-3">
            <ModelLogo :key="selectedName || 'new-model'" v-model:src="logoUrl" :name="displayName || platformName" size="lg" editable />
          </div>
        </div>

        <fieldset>
          <legend class="text-xs font-medium text-ink">模型能力</legend>
          <div class="mt-2.5 flex flex-wrap gap-2">
            <label
              v-for="item in capabilityOptions"
              :key="item.key"
              class="flex min-h-11 cursor-pointer items-center gap-2 rounded-lg border px-3.5 text-sm transition-colors"
              :class="capabilities.includes(item.key)
                ? 'border-brand/40 bg-brand/[0.06] text-ink'
                : 'border-line bg-surface text-ink-soft hover:bg-sand/50'"
              :title="item.hint"
            >
              <input
                type="checkbox"
                class="size-4 accent-brand"
                :checked="capabilities.includes(item.key)"
                :disabled="item.key === 'text'"
                @change="toggleCapability(item.key)"
              >
              {{ item.label }}
            </label>
          </div>
          <p class="mt-2 text-2xs leading-5 text-ink-faint">
            「推理」是推理能力与思考强度（reasoning_effort 档位）；「思考开关」是独立协议，勾选后学生端可切换思考，向上游发送 thinking.type: enabled / disabled。两者按上游文档显式声明，互不等同。
          </p>
        </fieldset>

        <div v-if="capabilities.includes('reasoning')" class="rounded-xl border border-line bg-paper p-4">
          <h4 class="text-xs font-medium text-ink">思考协议与强度</h4>
          <p class="mt-1 text-2xs leading-5 text-ink-faint">
            思考控制走上游的 thinking 开关与 reasoning_effort 档位；档位按上游文档显式填写，不会给所有模型预置固定档位。
            {{ reasoningKnown
              ? (reasoningOptions.length ? '以下为上游声明的档位。' : '上游明确声明没有开放档位，可手工填写或使用上游默认设置。')
              : '上游未声明思考强度档位；可手工填写上游文档中的值，或使用上游默认设置。' }}
          </p>

          <div v-if="reasoningOptions.length" class="mt-3">
            <p class="text-2xs text-ink-faint">上游声明的档位</p>
            <div class="mt-2 flex flex-wrap gap-2">
              <label
                v-for="option in reasoningOptions"
                :key="option"
                class="flex min-h-10 cursor-pointer items-center gap-2 rounded-lg border px-3 text-sm transition-colors"
                :class="reasoningEfforts.includes(option)
                  ? 'border-brand/40 bg-brand/[0.06] text-ink'
                  : 'border-line bg-surface text-ink-soft hover:bg-sand/50'"
              >
                <input type="checkbox" class="size-4 accent-brand" :checked="reasoningEfforts.includes(option)" @change="toggleEffort(option)">
                <span class="break-all font-mono text-xs">{{ option }}</span>
              </label>
            </div>
          </div>

          <div class="mt-3">
            <p class="text-2xs text-ink-faint">常用档位（按上游文档选用，点击加入）</p>
            <div class="mt-2 flex flex-wrap gap-2">
              <button
                v-for="option in commonEfforts.filter((item) => !reasoningEfforts.includes(item))"
                :key="option"
                type="button"
                class="btn-ghost min-h-9 px-3 font-mono text-xs"
                :disabled="useUpstreamDefaultReasoning"
                @click="toggleEffort(option)"
              >
                {{ option }}
              </button>
              <span v-if="commonEfforts.every((item) => reasoningEfforts.includes(item))" class="text-2xs leading-9 text-ink-faint">常用档位已全部加入</span>
            </div>
          </div>

          <label class="mt-3 block text-xs font-medium text-ink">
            补充思考强度（以逗号分隔）
            <input
              v-model="reasoningCustom"
              class="input mt-1.5 font-mono text-xs"
              :disabled="useUpstreamDefaultReasoning"
              placeholder="如 low, medium, high, max，以上游文档为准"
            >
          </label>

          <label class="mt-3 flex min-h-11 cursor-pointer items-center gap-2.5 text-sm text-ink-soft">
            <input v-model="useUpstreamDefaultReasoning" type="checkbox" class="size-4 accent-brand">
            使用上游默认思考设置（不发送自定义 effort）
          </label>

          <div class="mt-3 grid gap-4 sm:grid-cols-2">
            <label class="block text-xs font-medium text-ink">
              默认强度
              <select v-model="defaultReasoningEffort" class="input mt-1.5" :disabled="useUpstreamDefaultReasoning">
                <option value="">由平台默认</option>
                <option v-for="option in effectiveReasoningEfforts" :key="option" :value="option">{{ option }}</option>
              </select>
            </label>
          </div>
        </div>

        <p v-if="saveError" class="text-xs leading-5 text-danger" role="alert">{{ saveError }}</p>
        <button type="submit" class="btn-brand min-h-11">
          下一步：设置价格<ArrowRight class="size-4" aria-hidden="true" />
        </button>
      </form>

      <div v-show="step === 4" class="space-y-5">
        <button type="button" class="btn-ghost -ml-2 min-h-9 px-2 text-xs" @click="step = 3">
          <ArrowLeft class="size-4" aria-hidden="true" />返回能力配置
        </button>
        <h3 class="font-display text-lg font-medium text-ink">第四步 · 平台定价与发布</h3>

        <div class="rounded-xl bg-paper p-4">
          <div class="flex items-center gap-3">
            <ModelLogo :src="logoUrl" :name="displayName || platformName" size="md" />
            <div class="min-w-0">
              <p class="break-words text-sm font-medium text-ink">{{ displayName || platformName }}</p>
              <p class="mt-1 break-all font-mono text-2xs text-ink-faint">{{ provider?.name }} / {{ selected?.upstreamName }}</p>
            </div>
          </div>
          <div class="mt-3 flex flex-wrap gap-2">
            <StatusChip v-for="capability in capabilities" :key="capability" :label="capabilityOptions.find((item) => item.key === capability)?.label ?? capability" tone="neutral" />
            <StatusChip :label="parsedContext ? `${parsedContext.toLocaleString('zh-CN')} tokens 上下文` : '上下文未声明'" tone="neutral" />
          </div>
        </div>

        <div class="grid gap-4 sm:grid-cols-2">
          <label class="block text-xs font-medium text-ink">
            平台价格（AF / 1,000 tokens）
            <input v-model="rate" type="number" min="0.0001" step="0.1" class="input mt-1.5" inputmode="decimal">
            <span class="mt-1.5 block text-2xs leading-5 text-ink-faint">沿用现网计费语义：10,000 tokens 约 {{ priceExample }} AF。默认倍率 1，请按运营计价流程确认后保存。</span>
          </label>
          <label class="block text-xs font-medium text-ink">
            可使用档位
            <select v-model="minPlan" class="input mt-1.5">
              <option value="">不限</option>
              <option v-for="(label, key) in planLabels" :key="key" :value="key">{{ label }}</option>
            </select>
          </label>
        </div>

        <p v-if="!validPrice" class="text-xs leading-5 text-danger">价格必须为正数。</p>
        <p v-if="saveError" class="text-xs leading-5 text-danger" role="alert">{{ saveError }}</p>
        <p v-if="savedName" class="flex items-center gap-2 rounded-xl border border-success/30 bg-success/[0.05] px-4 py-3 text-sm text-success" role="status">
          <Check class="size-4 shrink-0" aria-hidden="true" />
          <span class="break-words">{{ demo ? '演示' : '' }}模型「{{ savedName }}」已保存，并明确归属于 {{ provider?.name }}。</span>
        </p>

        <div class="flex flex-wrap gap-2">
          <button type="button" class="btn-brand min-h-11" :disabled="saving || !validPrice || !canSave" @click="saveModel">
            <LoaderCircle v-if="saving" class="size-4 animate-spin" />
            <Check v-else class="size-4" aria-hidden="true" />
            {{ saving ? '保存中…' : canSave ? '保存并启用模型' : '保存接口待接入' }}
          </button>
          <button v-if="savedName" type="button" class="btn-ghost min-h-11" @click="step = 2">继续配置其他模型</button>
        </div>
      </div>
    </div>
  </section>
</template>
