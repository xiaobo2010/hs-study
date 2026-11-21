<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RefreshCw } from 'lucide-vue-next'
import { fetchCompositionTopics } from '@/api/chinese'
import type { CompositionTopic } from '@/mock/types'
import { writingErrorText } from './writingDraft'

defineProps<{ disabled?: boolean }>()
const selection = defineModel<CompositionTopic | null>({ required: true })
const topics = ref<CompositionTopic[]>([])
const index = computed(() => topics.value.findIndex((topic) => topic.id === selection.value?.id))
const loading = ref(true)
const error = ref('')

async function loadTopics() {
  loading.value = true
  error.value = ''
  try {
    topics.value = await fetchCompositionTopics()
    selection.value = topics.value[0] ?? null
  } catch (err) {
    error.value = writingErrorText(err)
  } finally {
    loading.value = false
  }
}

function nextTopic() {
  if (!topics.value.length) return
  selection.value = topics.value[(index.value + 1) % topics.value.length] ?? null
}

onMounted(loadTopics)
</script>

<template>
  <section class="card min-w-0 p-4 sm:p-5" aria-label="作文题目">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h2 class="font-display text-lg font-medium text-ink">作文题目</h2>
      <button
        v-if="topics.length > 1"
        type="button"
        class="btn-ghost h-8 px-2.5 text-xs"
        :disabled="disabled"
        @click="nextTopic"
      >
        <RefreshCw class="h-3.5 w-3.5" aria-hidden="true" /> 换一道题
      </button>
      <button
        v-else-if="topics.length && !selection"
        type="button"
        class="btn-ghost h-8 px-2.5 text-xs"
        :disabled="disabled"
        @click="nextTopic"
      >使用题目</button>
    </div>
    <p v-if="loading" class="mt-3 text-sm text-ink-faint" role="status">正在加载题目…</p>
    <p v-else-if="error" class="mt-3 text-sm text-danger" role="alert">
      题目加载失败：{{ error }}
      <button type="button" :disabled="disabled" class="ml-1 rounded underline" @click="loadTopics">重试</button>
    </p>
    <template v-else-if="selection">
      <p class="mt-3 whitespace-pre-line break-words text-sm leading-7 text-ink-soft">{{ selection.material }}</p>
      <ul class="mt-2 space-y-1 text-xs leading-6 text-ink-faint">
        <li v-for="requirement in selection.requirements" :key="requirement">· {{ requirement }}</li>
      </ul>
      <div v-if="selection.angleHints.length" class="mt-3 border-t border-line pt-3">
        <p class="mb-2 text-xs font-medium text-ink-soft">思考角度</p>
        <div class="flex flex-wrap gap-1.5">
          <span
            v-for="hint in selection.angleHints"
            :key="hint"
            class="rounded-full border border-chinese/20 bg-chinese/[0.04] px-2.5 py-0.5 text-xs leading-5 text-chinese"
          >{{ hint }}</span>
        </div>
      </div>
      <button type="button" :disabled="disabled" class="mt-3 rounded text-xs text-ink-faint underline disabled:opacity-50" @click="selection = null">改为自拟题目</button>
    </template>
    <p v-else class="mt-3 text-sm text-ink-faint">当前使用自拟题目。</p>
  </section>
</template>
