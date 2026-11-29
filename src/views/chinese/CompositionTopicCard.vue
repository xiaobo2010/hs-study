<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { RefreshCw } from '@lucide/vue'
import { fetchCompositionTopics } from '@/api/chinese'
import type { CompositionTopic } from '@/mock/types'
import { writingErrorText } from './writingDraft'
import OcrInput from '@/components/OcrInput.vue'
import { appendOcrText } from '@/lib/ocr-text'

const props = defineProps<{ disabled?: boolean; presetTopic?: string }>()
const emit = defineEmits<{ changed: [initial?: boolean] }>()
const selection = defineModel<CompositionTopic | null>({ required: true })
const topicText = defineModel<string>('topicText', { required: true })
const customText = ref('')
const targetVersion = ref(0)
const topics = ref<CompositionTopic[]>([])
const index = computed(() => topics.value.findIndex((topic) => topic.id === selection.value?.id))
const loading = ref(true)
const error = ref('')
let active = true
onBeforeUnmount(() => { active = false })

async function loadTopics() {
  loading.value = true
  error.value = ''
  try {
    topics.value = await fetchCompositionTopics()
    if (!active) return
    if (props.presetTopic && !customText.value && targetVersion.value === 0) {
      customText.value = props.presetTopic
      selection.value = null
      topicText.value = props.presetTopic
      emit('changed', true)
      return
    }
    if (!props.disabled && !customText.value && targetVersion.value === 0) {
      selection.value = topics.value[0] ?? null
      if (selection.value) emit('changed', true)
    }
  } catch (err) {
    error.value = writingErrorText(err)
  } finally {
    loading.value = false
  }
}

function nextTopic() {
  if (props.disabled || !topics.value.length) return
  if (!selection.value && customText.value.trim() && !window.confirm('切换为题库题目？自拟题目会保留，之后可以继续编辑。')) return
  selection.value = topics.value[(index.value + 1) % topics.value.length] ?? null
  emit('changed')
}

watch(selection, (topic) => {
  targetVersion.value++
  topicText.value = topic ? [topic.material, ...topic.requirements].filter(Boolean).join('\n') : customText.value
}, { flush: 'sync' })

function editCustom(value: string) {
  if (props.disabled || value === customText.value) return
  customText.value = value
  topicText.value = value
  emit('changed')
}

function useCustom() {
  if (props.disabled) return
  targetVersion.value++
  selection.value = null
  topicText.value = customText.value
  emit('changed')
}

onMounted(loadTopics)
</script>

<template>
  <section class="card paper-workspace min-w-0 p-4 sm:p-5" aria-label="作文题目">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <h2 class="font-display text-lg font-medium text-ink">作文题目</h2>
      <button
        v-if="topics.length > 1 || (!selection && topics.length)"
        type="button"
        class="btn-ghost h-8 px-2.5 text-xs"
        :disabled="disabled"
        @click="nextTopic"
      >
        <RefreshCw class="h-3.5 w-3.5" aria-hidden="true" /> {{ selection ? '换一道题' : '使用题库题目' }}
      </button>
      <button
        v-else-if="topics.length && !selection"
        type="button"
        class="btn-ghost h-8 px-2.5 text-xs"
        :disabled="disabled"
        @click="nextTopic"
      >使用题目</button>
    </div>
    <p class="mt-2 text-xs leading-6 text-ink-soft">本平台统一练习议论文：提出观点，用论据和分析展开，说明必要的条件与边界。原题文体不限时，也按此要求练习。</p>
    <p v-if="loading" class="mt-3 text-sm text-ink-faint" role="status">正在加载题目…</p>
    <p v-else-if="error" class="mt-3 text-sm text-danger" role="alert">
      题目加载失败：{{ error }}
      <button type="button" :disabled="disabled" class="ml-1 rounded-sm underline" @click="loadTopics">重试</button>
    </p>
    <template v-if="selection">
      <p class="mt-3 whitespace-pre-line break-words text-sm leading-7 text-ink-soft">{{ selection.material }}</p>
      <ul class="mt-2 space-y-1 text-xs leading-6 text-ink-faint">
        <li v-for="requirement in selection.requirements" :key="requirement">· {{ requirement }}</li>
      </ul>
      <details v-if="selection.angleHints.length" class="mt-3 border-t border-line pt-3">
        <summary class="cursor-pointer text-xs font-medium text-ink-soft">查看思考角度（{{ selection.angleHints.length }}）</summary>
        <div class="mt-2 flex flex-wrap gap-1.5">
          <span
            v-for="hint in selection.angleHints"
            :key="hint"
            class="rounded-full border border-chinese/20 bg-chinese/[0.04] px-2.5 py-0.5 text-xs leading-5 text-chinese"
          >{{ hint }}</span>
        </div>
      </details>
      <button type="button" :disabled="disabled" class="btn-ghost mt-4 min-h-11 text-xs" @click="useCustom">录入自己的题目</button>
    </template>
    <div v-else class="mt-3">
      <label for="composition-custom-topic" class="label">题目、材料与写作要求</label>
      <textarea id="composition-custom-topic" :value="customText" rows="6" maxlength="20000" class="input block resize-y text-base" placeholder="输入完整作文题，也可以拍照识别。" :disabled="disabled" @input="editCustom(($event.target as HTMLTextAreaElement).value)" />
      <OcrInput :target-key="targetVersion" :disabled="disabled" :current-text="customText" :max-length="20000" @recognized="editCustom(appendOcrText(customText, $event))" />
      <p class="mt-2 text-xs leading-6 text-ink-soft">题面随稿提交，可改</p>
    </div>
  </section>
</template>
