<script setup lang="ts">
import { computed } from 'vue'
import { Check, ImageOff, X } from 'lucide-vue-next'
import MathContent from './MathContent.vue'
import { displayAlt } from './MathContent'
import { numberFillMarkers, type BankFigure, type BankOption, type BankQuestionFormat } from './MathGrading'

const props = withDefaults(
  defineProps<{
    format: BankQuestionFormat
    text: string
    options?: BankOption[]
    figures?: BankFigure[]
    selectedKeys?: string[]
    reveal?: { perOption: Record<string, boolean>; expectedKeys: string[] } | null
    disabled?: boolean
  }>(),
  { options: () => [], figures: () => [], selectedKeys: () => [], reveal: null, disabled: false },
)

const emit = defineEmits<{ toggle: [key: string] }>()

const stemText = computed(() => (props.format === 'fill_blank' ? numberFillMarkers(props.text) : props.text))
const readyFigures = computed(() => props.figures.filter((figure) => figure.status === 'ready'))
const pendingFigures = computed(() => props.figures.filter((figure) => figure.status !== 'ready'))
const inputName = `bank-choice-${Math.random().toString(36).slice(2, 9)}`

function optionState(key: string): 'idle' | 'selected' | 'right' | 'wrong' {
  if (props.reveal) {
    if (props.reveal.expectedKeys.includes(key)) return 'right'
    return props.selectedKeys.includes(key) ? 'wrong' : 'idle'
  }
  return props.selectedKeys.includes(key) ? 'selected' : 'idle'
}

function optionClass(key: string): string {
  const state = optionState(key)
  if (state === 'right') return 'border-success/50 bg-success/[0.07]'
  if (state === 'wrong') return 'border-danger/50 bg-danger/[0.05]'
  if (state === 'selected') return 'border-math bg-math/10'
  return 'border-line hover:border-math/40'
}
</script>

<template>
  <div class="space-y-5">
    <MathContent :source="stemText" />

    <figure v-for="figure in readyFigures" :key="figure.path" class="mx-auto max-w-md">
      <img :src="figure.path" :alt="displayAlt(figure.alt, '题目图形')" class="mx-auto rounded-xl border border-line bg-white" loading="eager" decoding="sync" />
      <figcaption class="mt-1.5 break-words text-center text-xs leading-5 text-ink-soft">{{ displayAlt(figure.alt, '题目图形') }}</figcaption>
    </figure>

    <div
      v-if="pendingFigures.length > 0"
      class="rounded-xl border border-dashed border-warn/50 bg-warn/[0.05] px-4 py-6 text-center"
      role="note"
    >
      <p class="flex items-center justify-center gap-2 text-sm font-medium text-warn">
        <ImageOff class="h-4 w-4" aria-hidden="true" /> 本题含图形条件，图形待补
      </p>
      <p class="mt-1 text-xs leading-5 text-ink-soft">图形补齐前本题不算完整可用，作答时请注意题干中的图形条件。</p>
    </div>

    <div v-if="options.length > 0" class="space-y-2.5" role="radiogroup" :aria-label="format === 'multiple_choice' ? '多选选项' : '单选选项'">
      <label
        v-for="option in options"
        :key="option.key"
        class="flex min-h-11 cursor-pointer items-start gap-3 rounded-xl border px-4 py-3 transition-colors"
        :class="[optionClass(option.key), disabled ? 'cursor-default opacity-90' : '']"
      >
        <input
          class="sr-only"
          :type="format === 'multiple_choice' ? 'checkbox' : 'radio'"
          :name="inputName"
          :value="option.key"
          :checked="selectedKeys.includes(option.key)"
          :disabled="disabled || Boolean(reveal)"
          @change="emit('toggle', option.key)"
        />
        <span
          class="mt-0.5 grid h-6 w-6 shrink-0 place-items-center rounded-full border font-mono text-xs"
          :class="selectedKeys.includes(option.key) ? 'border-math bg-math/10 text-math' : 'border-line text-ink-soft'"
          aria-hidden="true"
        >{{ option.key }}</span>
        <span class="min-w-0 flex-1">
          <MathContent v-if="option.text !== null" :source="option.text" />
          <img
            v-else-if="option.figure && option.figure.status === 'ready'"
            :src="option.figure.path"
            :alt="displayAlt(option.figure.alt, `选项 ${option.key} 图形`)"
            class="max-h-40 rounded-lg border border-line bg-white"
            loading="eager"
            decoding="sync"
          />
          <span
            v-else
            class="flex min-h-16 items-center justify-center rounded-lg border border-dashed border-warn/50 bg-warn/[0.05] px-3 py-3 text-xs text-warn"
          >选项 {{ option.key }} 图形待补</span>
        </span>
        <span v-if="reveal" class="mt-0.5 shrink-0" aria-hidden="true">
          <Check v-if="reveal.expectedKeys.includes(option.key)" class="h-4 w-4 text-success" />
          <X v-else-if="selectedKeys.includes(option.key)" class="h-4 w-4 text-danger" />
        </span>
      </label>
    </div>
  </div>
</template>
