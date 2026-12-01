<script setup lang="ts">
import FilterResults from '@/components/FilterResults.vue'
import ChineseOvenLoader from './ChineseOvenLoader.vue'
import { computed, onMounted, ref } from 'vue'
import { ChevronDown } from '@lucide/vue'
import { fetchWritingMaterials } from '@/api/chinese'
import type { WritingMaterial } from '@/mock/types'
import { writingErrorText } from './writingDraft'

const props = defineProps<{ disabled?: boolean; max?: number }>()
const selected = defineModel<number[]>({ required: true })
const materials = ref<WritingMaterial[]>([])
const loading = ref(true)
const error = ref('')
const limitReached = computed(() => props.max !== undefined && selected.value.length >= props.max)

async function loadMaterials() {
  loading.value = true
  error.value = ''
  try {
    materials.value = await fetchWritingMaterials({ limit: 50 })
  } catch (err) {
    error.value = writingErrorText(err)
  } finally {
    loading.value = false
  }
}

onMounted(loadMaterials)
</script>

<template>
  <details class="group rounded-xl border border-line bg-surface">
    <summary class="flex min-h-11 cursor-pointer list-none items-center justify-between gap-2 rounded-xl px-3.5 py-2 text-sm font-medium text-ink-soft marker:content-none [&::-webkit-details-marker]:hidden">
      <span>引用素材 <span class="text-xs text-ink-faint">{{ selected.length ? `· 已选 ${selected.length} 条` : '（可选）' }}</span></span>
      <ChevronDown class="h-4 w-4 shrink-0 group-open:rotate-180" aria-hidden="true" />
    </summary>
    <div class="px-3.5 pb-3.5">
      <ChineseOvenLoader v-if="loading" compact />
      <p v-else-if="error" role="alert" class="text-xs text-danger">
        素材加载失败：{{ error }}
        <button type="button" class="ml-1 rounded-sm underline" @click="loadMaterials">重试</button>
      </p>
      <p v-else-if="!materials.length" class="text-xs text-ink-faint">
        还没有素材。<RouterLink to="/chinese/materials" class="rounded-sm text-chinese underline">前往素材库</RouterLink>
      </p>
      <FilterResults v-else class="flex max-h-48 flex-wrap gap-2 overflow-y-auto p-1">
        <label
          v-for="material in materials"
          :key="material.id"
          class="inline-flex max-w-full items-baseline gap-1.5 rounded-xl border px-2.5 py-1 text-xs"
          :class="selected.includes(material.id) ? 'border-chinese/40 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
        >
          <input
            v-model="selected"
            type="checkbox"
            :value="material.id"
            :disabled="disabled || (limitReached && !selected.includes(material.id))"
            class="self-center accent-chinese"
          />
          <span class="min-w-0 break-words">
            {{ material.title }}
            <span v-if="material.origin === 'ai' && material.verification !== 'verified'" class="text-warn">（AI·未核实）</span>
          </span>
        </label>
      </FilterResults>
      <p v-if="limitReached" class="mt-2 text-xs text-ink-faint">最多引用 {{ max }} 条素材。</p>
    </div>
  </details>
</template>
