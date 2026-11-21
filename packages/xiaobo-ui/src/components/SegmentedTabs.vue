<script setup lang="ts">
import { ref } from 'vue'
import type { SubjectKey } from '../lib/subject'
import type { TabItem } from '../lib/ui'

const props = withDefaults(
  defineProps<{
    tabs: TabItem[]
    modelValue: string
    accent?: SubjectKey
    ariaLabel?: string
  }>(),
  { accent: 'brand', ariaLabel: '标签页' },
)

const emit = defineEmits<{ 'update:modelValue': [key: string] }>()

const activeCls: Record<SubjectKey, string> = {
  brand: 'border-brand/30 bg-brand/[0.06] font-medium text-brand',
  chinese: 'border-chinese/30 bg-chinese/[0.06] font-medium text-chinese',
  math: 'border-math/30 bg-math/[0.06] font-medium text-math',
  english: 'border-english/30 bg-english/[0.06] font-medium text-english',
}

const btnRefs = ref<(HTMLElement | null)[]>([])

function setBtnRef(el: unknown, i: number) {
  btnRefs.value[i] = (el as HTMLElement | null) ?? null
}

function isActive(key: string) {
  return key === props.modelValue
}

function select(key: string) {
  if (key !== props.modelValue) emit('update:modelValue', key)
}

function onKeydown(e: KeyboardEvent, i: number) {
  const n = props.tabs.length
  let j = -1
  if (e.key === 'ArrowRight') j = (i + 1) % n
  else if (e.key === 'ArrowLeft') j = (i - 1 + n) % n
  else if (e.key === 'Home') j = 0
  else if (e.key === 'End') j = n - 1
  if (j < 0) return
  e.preventDefault()
  btnRefs.value[j]?.focus()
  select(props.tabs[j].key)
}
</script>

<template>
  <div role="tablist" :aria-label="ariaLabel" class="flex gap-1.5 overflow-x-auto pb-1">
    <button
      v-for="(t, i) in tabs"
      :key="t.key"
      :ref="(el) => setBtnRef(el, i)"
      type="button"
      role="tab"
      class="chip shrink-0 border transition-colors"
      :class="isActive(t.key) ? activeCls[accent] : 'border-line bg-surface text-ink-faint hover:text-ink'"
      :aria-selected="isActive(t.key)"
      :tabindex="isActive(t.key) ? 0 : -1"
      @click="select(t.key)"
      @keydown="onKeydown($event, i)"
    >
      <component :is="t.icon" v-if="t.icon" class="h-3.5 w-3.5" />
      {{ t.title }}
    </button>
  </div>
</template>
