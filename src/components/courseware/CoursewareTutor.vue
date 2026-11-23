<script setup lang="ts">
import { onBeforeUnmount, ref, watch } from 'vue'
import { BookOpenText, LoaderCircle, MessageCircleQuestion, Quote, Sparkles } from 'lucide-vue-next'
import type { TeachingBoard } from './TeachingBlackboard.vue'
import { useMock } from '@/lib/mode'
import { askCourseware } from '@/api/courseware'

export interface CoursewareAnswer {
  answer: string
  references: Array<{ page: number; quote: string }>
  blackboard: TeachingBoard
}

const props = defineProps<{ page: number; pageText: string; courseTitle: string; coursewareId: string }>()
const emit = defineEmits<{ answer: [answer: CoursewareAnswer] }>()
const question = ref('')
const selectedText = ref('')
const asking = ref(false)
const response = ref<CoursewareAnswer | null>(null)
const transcript = ref<HTMLDivElement | null>(null)
const selectionHint = ref('')
const askError = ref('')
let controller: AbortController | null = null

watch(() => props.page, () => {
  selectedText.value = ''
  selectionHint.value = ''
  response.value = null
})

function captureSelection() {
  const selection = window.getSelection()
  if (!selection || selection.isCollapsed || !transcript.value || !selection.anchorNode || !transcript.value.contains(selection.anchorNode)) return
  const text = selection.toString().trim()
  if (!text) return
  selectedText.value = text.slice(0, 2000)
  selectionHint.value = '已选取文字稿摘录'
}

async function ask() {
  const text = question.value.trim()
  if (!text || asking.value) return
  const excerpt = selectedText.value.trim()
  if (excerpt && !props.pageText.includes(excerpt)) {
    askError.value = '摘录必须与当前页原文完全一致，请重新选取或粘贴。'
    return
  }
  asking.value = true
  askError.value = ''
  controller?.abort()
  controller = new AbortController()
  try {
    if (!useMock) {
      response.value = await askCourseware(props.coursewareId, { question: text, page: props.page, ...(excerpt ? { selectedText: excerpt } : {}) }, { signal: controller.signal, idempotencyKey: crypto.randomUUID() })
    } else {
      await new Promise((resolve) => setTimeout(resolve, 450))
      const quote = excerpt || props.pageText.trim().slice(0, 72) || '本页核心内容'
      response.value = {
        answer: `这是围绕《${props.courseTitle}》第 ${props.page} 页的演示讲解。你问的是“${text}”。先看定义，再回到摘录对应的例子，避免只记结论。`,
        references: [{ page: props.page, quote }],
        blackboard: {
          title: '从原文到理解，分两步走',
          steps: [
            { heading: '先找到依据', body: `回到第 ${props.page} 页，读“${quote}”附近完整上下文，确认概念和条件。` },
            { heading: '再回答问题', body: '把问题拆成“已知什么、要说明什么”，用课件中的定义或图像逐项对应。' },
          ],
          pointers: [{ page: props.page, quote }],
        },
      }
    }
    if (response.value) emit('answer', response.value)
  } catch (cause) {
    if (!controller.signal.aborted) askError.value = cause instanceof Error ? cause.message : '课件问答失败，请重试。'
  } finally {
    asking.value = false
  }
}

onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <aside class="card min-w-0 p-4 sm:p-5" aria-labelledby="courseware-tutor-title" data-od-id="courseware-tutor">
    <div class="flex items-center gap-2">
      <span class="grid size-9 place-items-center rounded-xl bg-brand/[0.07] text-brand"><MessageCircleQuestion class="size-4" aria-hidden="true" /></span>
      <div><h2 id="courseware-tutor-title" class="font-display text-xl font-medium text-ink">问这页课件</h2><p class="text-xs text-ink-faint">{{ useMock ? '演示回复 · 不消耗 AF' : '只引用当前页课件内容' }}</p></div>
    </div>

    <details class="mt-4 rounded-xl border border-line bg-paper p-3">
      <summary class="cursor-pointer text-xs font-medium leading-6 text-ink">选择本页文字作为摘录</summary>
      <div ref="transcript" class="mt-2 max-h-48 select-text overflow-y-auto whitespace-pre-wrap text-sm leading-7 text-ink-soft" tabindex="0" @mouseup="captureSelection" @keyup.shift="captureSelection">{{ pageText || '本页没有可提取的文字。' }}</div>
      <p class="mt-2 text-2xs leading-5 text-ink-faint">隔离课件不允许跨画布读取；可在上方文字稿选文，或直接在下方粘贴。</p>
    </details>

    <label for="courseware-excerpt" class="label mt-3">课件摘录 <span class="font-normal text-ink-faint">· 选填</span></label>
    <div class="relative">
      <Quote class="pointer-events-none absolute left-3 top-3 size-4 text-ink-faint" aria-hidden="true" />
      <textarea id="courseware-excerpt" v-model="selectedText" class="input min-h-20 resize-y pl-9 text-xs leading-6" maxlength="2000" placeholder="选中文字稿后会填入，也可粘贴原文" @input="selectionHint = ''" />
    </div>
    <p v-if="selectionHint" class="mt-1 text-xs text-success" role="status">{{ selectionHint }}</p>

    <form class="mt-4" @submit.prevent="ask">
      <label for="courseware-question" class="label">你的问题</label>
      <textarea id="courseware-question" v-model="question" class="input min-h-24 resize-y text-sm leading-7" maxlength="1200" placeholder="例如：这页为什么先说变化率，再画切线？" />
      <button type="submit" class="btn-brand mt-3 min-h-11 w-full" :disabled="asking || !question.trim()"><LoaderCircle v-if="asking" class="size-4 animate-spin" aria-hidden="true" /><Sparkles v-else class="size-4" aria-hidden="true" />{{ asking ? '正在组织讲解…' : useMock ? '获取演示讲解' : '问 AI' }}</button>
    </form>

    <p v-if="askError" class="mt-3 text-xs leading-6 text-danger" role="alert">{{ askError }}</p>
    <div v-if="response" class="mt-4 border-t border-line pt-4" aria-live="polite">
      <p class="flex items-center gap-1.5 text-xs font-medium text-ink"><BookOpenText class="size-4" aria-hidden="true" />基于第 {{ page }} 页</p>
      <p class="mt-2 whitespace-pre-wrap text-sm leading-7 text-ink-soft">{{ response.answer }}</p>
      <blockquote v-for="reference in response.references" :key="reference.quote" class="mt-3 border-l-2 border-brand/40 pl-3 text-xs leading-6 text-ink-soft">第 {{ reference.page }} 页：“{{ reference.quote }}”</blockquote>
    </div>
  </aside>
</template>
