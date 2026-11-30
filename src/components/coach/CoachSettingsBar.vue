<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Brain, ChevronDown, Globe, Sparkles } from '@lucide/vue'
import ModelLogo from '@/components/ModelLogo.vue'
import { useAuthStore } from '@/stores/auth'
import CoachModelRating from './CoachModelRating.vue'
import {
  coachControls,
  currentModel,
  currentModelName,
  effortLabel,
  effortSelectable,
  loadCoachModels,
  modelBlocked,
  modelLabel,
  modelSelectionMessage,
  modelSelectionState,
  planGateLabel,
  rateCoachModelOption,
  ratingErrorFor,
  ratingPendingFor,
  reasoningAvailable,
  reasoningEfforts,
  reasoningEnabled,
  reasoningEffortValue,
  resetModels,
  setModel,
  setReasoningEnabled,
  setReasoningEffort,
  setUseSearch,
  thinkingToggleAvailable,
  useSearchEnabled,
  withdrawCoachModelOptionRating,
  type CoachModelOption,
} from './coachControls'

const auth = useAuthStore()
const rootRef = ref<HTMLElement | null>(null)
const listOpen = ref(false)

const modelReady = computed(() => modelSelectionState.value === 'ready')

const modelButtonLabel = computed(() =>
  modelReady.value ? modelLabel(currentModel.value) : modelSelectionState.value === 'loading' ? '读取模型中…' : modelSelectionMessage.value || '请选择模型',
)

const capabilitiesOf = (model: CoachModelOption) => {
  const labels: string[] = []
  if (model.capabilities.includes('vision')) labels.push('看图')
  if (model.capabilities.includes('reasoning')) labels.push('推理')
  if (model.capabilities.includes('thinking_toggle')) labels.push('可切思考')
  return labels
}

function contextLabel(model: CoachModelOption): string {
  if (!model.contextWindow) return ''
  return `${Math.round(model.contextWindow / 1000)}K 上下文`
}

function toggleList() {
  listOpen.value = !listOpen.value
  if (listOpen.value) void loadCoachModels({ refresh: true })
}

function choose(model: CoachModelOption) {
  if (modelBlocked(model)) return
  setModel(model.name)
  listOpen.value = false
}

function onDocumentPointer(e: PointerEvent) {
  const el = rootRef.value
  if (!el || el.contains(e.target as Node)) return
  listOpen.value = false
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape') listOpen.value = false
}

watch(() => auth.user?.id ?? null, () => {
  listOpen.value = false
  void loadCoachModels()
})

onMounted(() => {
  document.addEventListener('pointerdown', onDocumentPointer)
  document.addEventListener('keydown', onKeydown)
  void loadCoachModels()
})

onBeforeUnmount(() => {
  document.removeEventListener('pointerdown', onDocumentPointer)
  document.removeEventListener('keydown', onKeydown)
})
</script>

<template>
  <div ref="rootRef" class="flex min-w-0 flex-wrap items-center gap-2">
    <div class="relative min-w-0">
      <button
        type="button"
        class="btn-ghost h-10 max-w-[15rem] min-w-0 gap-2 px-3"
        :aria-expanded="listOpen"
        @click="toggleList"
      >
        <ModelLogo :src="currentModel?.logoUrl ?? null" :name="modelButtonLabel" size="xs" />
        <span
          class="min-w-0 truncate text-xs font-medium"
          :class="modelReady ? 'text-ink' : 'text-warn'"
        >{{ modelButtonLabel }}</span>
        <ChevronDown class="h-3.5 w-3.5 shrink-0 text-ink-faint" aria-hidden="true" />
      </button>

      <div
        v-if="listOpen"
        class="absolute bottom-full left-0 z-20 mb-2 w-[min(22rem,calc(100vw-2rem))] overflow-hidden rounded-xl border border-line bg-surface shadow-pop"
        role="group"
        aria-label="选择模型"
      >
        <div class="border-b border-line px-4 py-3">
          <p class="font-display text-base font-medium text-ink">选择模型</p>
          <p class="mt-0.5 text-2xs leading-5 text-ink-faint">只影响之后的提问</p>
        </div>
        <p
          v-if="modelSelectionState !== 'ready' && modelSelectionState !== 'loading'"
          class="border-b border-line bg-warn/[0.07] px-4 py-2.5 text-2xs leading-5 text-warn"
          role="alert"
        >{{ modelSelectionMessage }}</p>
        <p v-if="coachControls.modelsLoading" class="px-4 py-5 text-center text-xs text-ink-faint">正在读取模型列表…</p>
        <div v-else-if="coachControls.modelsError" class="space-y-2 px-4 py-5 text-center">
          <p class="text-xs text-danger">模型列表读取失败。</p>
          <button type="button" class="btn-soft h-8 px-3 text-xs" @click="resetModels">重试</button>
        </div>
        <p v-else-if="coachControls.models.length === 0" class="px-4 py-5 text-center text-xs text-ink-faint">
          暂无可用模型，请等管理员配置
        </p>
        <ul v-else class="max-h-[50vh] overflow-y-auto p-1.5">
          <li v-for="model in coachControls.models" :key="model.name" class="rounded-lg px-1 pb-1">
            <button
              type="button"
              class="flex w-full min-w-0 items-start gap-3 rounded-lg px-3 py-2.5 text-left transition-colors"
              :class="[
                currentModelName === model.name ? 'bg-brand/[0.07]' : 'hover:bg-ink/[0.03]',
                modelBlocked(model) ? 'cursor-not-allowed opacity-60' : '',
              ]"
              :aria-pressed="currentModelName === model.name"
              :disabled="modelBlocked(model)"
              @click="choose(model)"
            >
              <ModelLogo :src="model.logoUrl" :name="model.displayName || model.name" size="sm" class="mt-0.5" />
              <span class="min-w-0 flex-1">
                <span class="flex flex-wrap items-center gap-2">
                  <span class="min-w-0 break-words text-sm font-medium text-ink">{{ model.displayName || model.name }}</span>
                  <span
                    v-for="tag in capabilitiesOf(model)"
                    :key="tag"
                    class="chip h-7 shrink-0 bg-ink/[0.05] text-2xs text-ink-soft"
                  >{{ tag }}</span>
                </span>
                <span class="mt-0.5 block break-all font-mono text-2xs text-ink-faint">{{ model.name }}</span>
                <span class="mt-0.5 block text-2xs text-ink-faint">
                  {{ contextLabel(model) }}
                  <span v-if="model.available === false" class="text-warn">渠道暂不可用</span>
                  <span v-else-if="modelBlocked(model)" class="text-warn">需{{ planGateLabel(model.minPlan) }}</span>
                </span>
              </span>
              <span
                v-if="currentModelName === model.name"
                class="mt-1 h-2 w-2 shrink-0 rounded-full bg-brand"
                aria-hidden="true"
              />
            </button>
            <CoachModelRating
              v-if="model.rating"
              :model="model"
              :busy="ratingPendingFor(model)"
              :error="ratingErrorFor(model)"
              @rate="rateCoachModelOption(model, $event)"
              @withdraw="withdrawCoachModelOptionRating(model)"
            />
          </li>
        </ul>
      </div>
    </div>

    <div class="flex h-10 min-w-0 items-center gap-2 rounded-lg border border-line bg-surface px-2.5">
      <span v-if="!modelReady" class="min-w-0 truncate text-2xs text-ink-faint">选择模型后可配置思考</span>
      <template v-else>
        <button
          type="button"
          role="switch"
          class="flex min-w-0 items-center gap-2 text-xs font-medium"
          :class="thinkingToggleAvailable ? (reasoningEnabled ? 'text-brand' : 'text-ink-soft') : 'cursor-not-allowed text-ink-faint'"
          :aria-checked="thinkingToggleAvailable ? reasoningEnabled : false"
          :disabled="!thinkingToggleAvailable"
          :title="thinkingToggleAvailable ? '开启后，教练会先思考再回答' : '模型未声明思考控制'"
          @click="setReasoningEnabled(!reasoningEnabled)"
        >
          <span
            class="grid h-5 w-9 shrink-0 items-center rounded-full px-0.5 transition-colors"
            :class="thinkingToggleAvailable && reasoningEnabled ? 'bg-brand' : 'bg-ink/[0.12]'"
            aria-hidden="true"
          >
            <span
              class="h-4 w-4 rounded-full bg-surface shadow-card transition-transform"
              :class="thinkingToggleAvailable && reasoningEnabled ? 'translate-x-4' : 'translate-x-0'"
            />
          </span>
          <Sparkles v-if="thinkingToggleAvailable && reasoningEnabled" class="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <Brain v-else class="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span class="min-w-0 truncate">思考</span>
        </button>

        <template v-if="effortSelectable && (reasoningEnabled || !thinkingToggleAvailable)">
          <span class="h-4 w-px shrink-0 bg-line" aria-hidden="true" />
          <label class="flex min-w-0 items-center gap-1.5 text-2xs text-ink-faint">
            <span class="shrink-0">强度</span>
            <select
              class="h-8 min-w-0 rounded-lg border border-line bg-paper px-2 text-xs text-ink outline-hidden focus-visible:border-focus/60"
              :value="reasoningEffortValue ?? ''"
              aria-label="思考强度"
              @change="setReasoningEffort(($event.target as HTMLSelectElement).value || null)"
            >
              <option value="">默认</option>
              <option v-for="effort in reasoningEfforts" :key="effort" :value="effort">{{ effortLabel(effort) }}</option>
            </select>
          </label>
        </template>

        <template v-else-if="reasoningAvailable && (reasoningEnabled || !thinkingToggleAvailable)">
          <span class="h-4 w-px shrink-0 bg-line" aria-hidden="true" />
          <span class="min-w-0 truncate text-xs text-ink-soft" title="这个模型没有声明思考档位，强度交给上游默认">上游默认</span>
        </template>

        <template v-else-if="!reasoningAvailable">
          <span class="h-4 w-px shrink-0 bg-line" aria-hidden="true" />
          <span
            class="min-w-0 truncate text-2xs text-ink-faint"
            :title="thinkingToggleAvailable ? '这个模型支持开关思考，但不支持调节强度' : '当前模型未声明思考能力，暂不支持控制思考过程'"
          >{{ thinkingToggleAvailable ? '强度不可调' : '模型未声明思考控制' }}</span>
        </template>
      </template>
    </div>

    <div class="flex h-10 min-w-0 items-center gap-2 rounded-lg border border-line bg-surface px-2.5">
      <button
        type="button"
        role="switch"
        class="flex min-w-0 items-center gap-2 text-xs font-medium"
        :class="useSearchEnabled ? 'text-brand' : 'text-ink-soft'"
        :aria-checked="useSearchEnabled"
        title="开启后，模型可自动联网查资料"
        @click="setUseSearch(!useSearchEnabled)"
      >
        <span
          class="grid h-5 w-9 shrink-0 items-center rounded-full px-0.5 transition-colors"
          :class="useSearchEnabled ? 'bg-brand' : 'bg-ink/[0.12]'"
          aria-hidden="true"
        >
          <span
            class="h-4 w-4 rounded-full bg-surface shadow-card transition-transform"
            :class="useSearchEnabled ? 'translate-x-4' : 'translate-x-0'"
          />
        </span>
        <Globe class="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span class="min-w-0 truncate">联网搜索</span>
      </button>
    </div>
  </div>
</template>
