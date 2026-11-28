<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { BookOpenText, Crosshair, ListTree, LoaderCircle, MessageCircleQuestion, Quote, Sparkles, Target } from 'lucide-vue-next'
import type { TeachingBoard } from './TeachingBlackboard.vue'
import type { CoursewareAskScope, CoursewareOutlineEntry } from '@/api/courseware'
import { useMock } from '@/lib/mode'
import { askCourseware } from '@/api/courseware'

export interface CoursewareAnswer {
  answer: string
  references: Array<{ page: number; quote: string }>
  blackboard: TeachingBoard
}

const SCOPE_BUDGET = 10

const props = defineProps<{
  page: number
  pageText: string
  courseTitle: string
  coursewareId: string
  pageCount: number
  outline: CoursewareOutlineEntry[]
}>()
const emit = defineEmits<{ answer: [answer: CoursewareAnswer] }>()
const question = ref('')
const selectedText = ref('')
const asking = ref(false)
const response = ref<CoursewareAnswer | null>(null)
const transcript = ref<HTMLDivElement | null>(null)
const selectionHint = ref('')
const askError = ref('')
const extraPages = ref<number[]>([])
const scopeHint = ref('')
let controller: AbortController | null = null
let generation = 0

const total = computed(() => Math.max(props.pageCount, props.outline.length || props.pageCount))
const outlineRows = computed<CoursewareOutlineEntry[]>(() => (
  props.outline.length
    ? props.outline
    : Array.from({ length: total.value }, (_, index) => ({ page: index + 1, title: `第 ${index + 1} 页` }))
))
const scopeLabel = computed(() => `${1 + extraPages.value.length} / ${total.value} 页`)

watch(() => [props.page, props.coursewareId], ([nextPage, nextId], previous) => {
  generation += 1
  controller?.abort()
  controller = null
  asking.value = false
  selectedText.value = ''
  selectionHint.value = ''
  askError.value = ''
  response.value = null
  if (previous && previous[1] !== nextId) {
    extraPages.value = []
  } else {
    extraPages.value = extraPages.value.filter((item) => item !== nextPage && item >= 1 && item <= total.value)
  }
  if (!extraPages.value.length) scopeHint.value = ''
})

function togglePage(pageNo: number) {
  if (pageNo === props.page) {
    scopeHint.value = '当前页固定纳入读取，不用再选。'
    return
  }
  if (extraPages.value.includes(pageNo)) {
    extraPages.value = extraPages.value.filter((item) => item !== pageNo)
    scopeHint.value = ''
    return
  }
  if (1 + extraPages.value.length >= SCOPE_BUDGET) {
    scopeHint.value = `读取范围最多 ${SCOPE_BUDGET} 页（含当前页），先去掉一页再加。`
    return
  }
  extraPages.value = [...extraPages.value, pageNo].sort((a, b) => a - b)
  scopeHint.value = ''
}

function scopeCurrentOnly() {
  extraPages.value = []
  scopeHint.value = ''
}

function buildScope(): CoursewareAskScope | undefined {
  const pages = [...new Set([props.page, ...extraPages.value])].sort((a, b) => a - b).slice(0, SCOPE_BUDGET)
  return pages.length > 1 ? { pages } : undefined
}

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
  const gen = generation
  asking.value = true
  askError.value = ''
  controller?.abort()
  const ctl = new AbortController()
  controller = ctl
  const scope = buildScope()
  try {
    let result: CoursewareAnswer | null = null
    if (!useMock) {
      result = await askCourseware(
        props.coursewareId,
        { question: text, page: props.page, ...(excerpt ? { selectedText: excerpt } : {}), ...(scope ? { scope } : {}) },
        { signal: ctl.signal, idempotencyKey: crypto.randomUUID() },
      )
    } else {
      await new Promise((resolve) => setTimeout(resolve, 450))
      const quote = excerpt || props.pageText.trim().slice(0, 72) || '本页核心内容'
      const scopeNote = scope ? `（读取范围：第 ${scope.pages?.join('、')} 页）` : ''
      result = {
        answer: `这是围绕《${props.courseTitle}》第 ${props.page} 页的演示讲解${scopeNote}。你问的是“${text}”。先看定义，再回到摘录对应的例子，避免只记结论。`,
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
    if (gen !== generation || ctl.signal.aborted || !result) return
    response.value = result
    emit('answer', result)
  } catch (cause) {
    if (gen === generation && !ctl.signal.aborted) askError.value = cause instanceof Error ? cause.message : '课件问答失败，请重试。'
  } finally {
    if (gen === generation) asking.value = false
  }
}

onBeforeUnmount(() => controller?.abort())
</script>

<template>
  <aside class="card min-w-0 p-4 sm:p-5" aria-labelledby="courseware-tutor-title" data-od-id="courseware-tutor">
    <div class="flex items-center gap-2">
      <span class="grid size-9 place-items-center rounded-xl bg-brand/[0.07] text-brand"><MessageCircleQuestion class="size-4" aria-hidden="true" /></span>
      <div><h2 id="courseware-tutor-title" class="font-display text-xl font-medium text-ink">问这页课件</h2><p class="text-xs text-ink-faint">{{ useMock ? '演示回复 · 不消耗 AF' : '只读取选中范围的课件内容' }}</p></div>
    </div>

    <section class="mt-4 rounded-xl border border-line bg-paper p-3" aria-labelledby="courseware-scope-title">
      <div class="flex flex-wrap items-center gap-2">
        <h3 id="courseware-scope-title" class="flex items-center gap-2 text-xs font-medium leading-6 text-ink"><Target class="size-4 text-brand" aria-hidden="true" />AI 读取范围</h3>
        <span class="text-2xs text-ink-faint">已选 {{ scopeLabel }} · 最多 {{ SCOPE_BUDGET }} 页</span>
        <button type="button" class="chip ml-auto border border-line text-ink-soft" :disabled="!extraPages.length" @click="scopeCurrentOnly"><Crosshair class="size-3.5" aria-hidden="true" />只读当前页</button>
      </div>
      <div class="mt-2 flex flex-wrap gap-1.5">
        <button
          v-for="entry in outlineRows"
          :key="entry.page"
          type="button"
          class="chip max-w-full border"
          :class="entry.page === page || extraPages.includes(entry.page) ? 'border-brand/30 bg-brand/[0.06] text-brand' : 'border-line text-ink-soft'"
          :aria-pressed="entry.page === page || extraPages.includes(entry.page)"
          :title="entry.title"
          @click="togglePage(entry.page)"
        ><span class="tabular-nums">p{{ entry.page }}</span><span class="max-w-[11rem] truncate">{{ entry.title }}</span><span v-if="entry.page === page" class="rounded-full bg-brand/15 px-1.5 text-2xs">当前</span></button>
      </div>
      <p class="mt-2 text-2xs leading-5 text-ink-faint">当前页固定读取；再点选其他页一起读，总共不超过 {{ SCOPE_BUDGET }} 页。</p>
      <p v-if="scopeHint" class="mt-1 text-2xs leading-5 text-warn" role="status">{{ scopeHint }}</p>
    </section>

    <details class="mt-3 rounded-xl border border-line bg-paper p-3">
      <summary class="flex cursor-pointer items-center gap-2 text-xs font-medium leading-6 text-ink"><ListTree class="size-4 text-ink-soft" aria-hidden="true" />看大纲和标题</summary>
      <ol class="mt-2 max-h-56 overflow-y-auto text-xs leading-6">
        <li v-for="entry in outlineRows" :key="`outline-${entry.page}`" class="py-0.5">
          <span class="text-ink"><b class="tabular-nums font-normal text-ink-faint">p{{ entry.page }}</b> {{ entry.title }}</span>
          <ul v-if="entry.headings?.length" class="ml-6 mt-0.5 space-y-0.5 border-l border-line pl-2 text-ink-soft">
            <li v-for="(heading, hIndex) in entry.headings" :key="`${entry.page}-${hIndex}-${heading.text}`" :style="{ paddingLeft: `${Math.max(0, (heading.level || 1) - 1) * 0.5}rem` }" class="truncate" :title="heading.text">{{ heading.text }}</li>
          </ul>
        </li>
      </ol>
      <p class="mt-2 text-2xs leading-5 text-ink-faint">AI 按大纲和标题定位后再精读正文，减少整篇灌入。</p>
    </details>

    <details class="mt-3 rounded-xl border border-line bg-paper p-3">
      <summary class="cursor-pointer text-xs font-medium leading-6 text-ink">选择本页文字作为摘录</summary>
      <div ref="transcript" class="mt-2 max-h-48 select-text overflow-y-auto whitespace-pre-wrap text-sm leading-7 text-ink-soft" tabindex="0" @mouseup="captureSelection" @keyup.shift="captureSelection">{{ pageText || '本页没有可提取的文字。' }}</div>
      <p class="mt-2 text-2xs leading-5 text-ink-faint">隔离课件不能跨画布读取，可从上方文字稿选文或直接粘贴。</p>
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
