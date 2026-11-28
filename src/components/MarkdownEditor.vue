<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, useSlots, watch } from 'vue'
import { ArrowLeft, Bold, Code2, Columns2, ExternalLink, Eye, Heading2, Italic, List, Minus, PanelRightClose, PanelRightOpen, PenLine, Quote, Save, Sparkles } from '@lucide/vue'
import { SegmentedTabs } from 'xiaobo-ui'
import type { TabItem } from 'xiaobo-ui'
import type { SourceInfo } from '@/lib/sourceLabel'
import MarkdownPreview from './MarkdownPreview.vue'

const props = withDefaults(
  defineProps<{
    open: boolean
    title: string
    content: string
    eyebrow?: string
    titleEditable?: boolean
    titlePlaceholder?: string
    warn?: string
    notice?: string
    error?: string
    source?: SourceInfo | null
    saving?: boolean
    savedLabel?: string
    dirty?: boolean
    editable?: boolean
    pane?: 'content' | 'coach'
  }>(),
  {
    eyebrow: '',
    titleEditable: true,
    titlePlaceholder: '给这条起个标题',
    warn: '',
    notice: '',
    error: '',
    source: null,
    saving: false,
    savedLabel: '',
    dirty: false,
    editable: true,
    pane: 'content',
  },
)

const emit = defineEmits<{
  'update:title': [value: string]
  'update:content': [value: string]
  'update:pane': [value: 'content' | 'coach']
  save: []
  close: []
  'open-source': []
}>()

const COACH_PREF_KEY = 'hs-study-md-coach-open'
const MODE_PREF_KEY = 'hs-study-md-mode'

type Mode = 'edit' | 'preview' | 'split'

function readPref(key: string, fallback: string): string {
  try {
    return localStorage.getItem(key) ?? fallback
  } catch {
    return fallback
  }
}

function writePref(key: string, value: string) {
  try {
    localStorage.setItem(key, value)
  } catch {
  }
}

const storedMode = readPref(MODE_PREF_KEY, 'edit')
const mode = ref<Mode>(storedMode === 'preview' || storedMode === 'split' ? storedMode : 'edit')
const coachOpen = ref(readPref(COACH_PREF_KEY, '1') !== '0')
const isWide = ref(true)
let wideQuery: MediaQueryList | null = null

const textareaRef = ref<HTMLTextAreaElement | null>(null)
const slots = useSlots()
const hasCoach = computed(() => Boolean(slots.coach))

const modeTabs = computed<TabItem[]>(() => {
  const tabs: TabItem[] = [
    { key: 'edit', title: '源码', icon: PenLine },
    { key: 'preview', title: '预览', icon: Eye },
  ]
  if (isWide.value) tabs.push({ key: 'split', title: '并排', icon: Columns2 })
  return tabs
})

const paneTabs = computed<TabItem[]>(() => [
  { key: 'content', title: '正文', icon: PenLine },
  { key: 'coach', title: 'AI 教练', icon: Sparkles },
])

const showEditor = computed(() => mode.value !== 'preview')
const showPreview = computed(() => mode.value !== 'edit')

const asideClass = computed(() => [
  props.pane === 'coach' ? 'flex min-h-0 flex-1' : 'hidden',
  coachOpen.value ? 'lg:flex lg:w-[36%] lg:flex-none' : 'lg:hidden',
])

const statusText = computed(() => {
  if (props.error) return ''
  if (props.saving) return '保存中…'
  if (props.dirty) return '有未保存的修改'
  return props.savedLabel ? `已保存（${props.savedLabel}）` : ''
})

function setMode(next: string) {
  if (next === 'edit' || next === 'preview' || next === 'split') {
    if (next === 'split' && !isWide.value) return
    mode.value = next
    writePref(MODE_PREF_KEY, next)
  }
}

function setPane(next: string) {
  if (next === 'content' || next === 'coach') emit('update:pane', next as 'content' | 'coach')
}

function toggleCoach() {
  coachOpen.value = !coachOpen.value
  writePref(COACH_PREF_KEY, coachOpen.value ? '1' : '0')
}

function syncWide() {
  isWide.value = wideQuery?.matches ?? true
  if (!isWide.value && mode.value === 'split') setMode('edit')
}

let bodyLocked = false
let prevBodyOverflow = ''

function lockBody() {
  if (bodyLocked) return
  bodyLocked = true
  prevBodyOverflow = document.body.style.overflow
  document.body.style.overflow = 'hidden'
}

function unlockBody() {
  if (!bodyLocked) return
  bodyLocked = false
  document.body.style.overflow = prevBodyOverflow
  prevBodyOverflow = ''
}

watch(
  () => props.open,
  (open) => {
    if (open) {
      lockBody()
      void nextTick(() => textareaRef.value?.focus())
    } else {
      unlockBody()
    }
  },
  { immediate: true },
)

function onKeydown(e: KeyboardEvent) {
  if (!props.open) return
  if (e.key !== 'Escape' || e.defaultPrevented) return
  if (e.isComposing) return
  e.preventDefault()
  emit('close')
}

onBeforeUnmount(() => {
  unlockBody()
  document.removeEventListener('keydown', onKeydown)
  wideQuery?.removeEventListener('change', syncWide)
})

document.addEventListener('keydown', onKeydown)
if (typeof window.matchMedia === 'function') {
  wideQuery = window.matchMedia('(min-width: 768px)')
  wideQuery.addEventListener('change', syncWide)
  syncWide()
}

function selection(): { text: string; start: number; end: number } {
  const el = textareaRef.value
  if (!el) return { text: '', start: 0, end: 0 }
  return { text: props.content.slice(el.selectionStart, el.selectionEnd), start: el.selectionStart, end: el.selectionEnd }
}

function applyEdit(next: string, selStart: number, selEnd: number) {
  emit('update:content', next)
  void nextTick(() => {
    const el = textareaRef.value
    if (!el) return
    el.focus()
    el.setSelectionRange(selStart, selEnd)
  })
}

function insertBlock(prefix: string, placeholder: string) {
  if (!props.editable) return
  const el = textareaRef.value
  if (!el) return
  const start = el.selectionStart
  const end = el.selectionEnd
  const selected = props.content.slice(start, end) || placeholder
  const before = props.content.slice(0, start)
  const lead = before === '' || before.endsWith('\n') ? '' : '\n'
  const chunk = `${lead}${prefix}${selected}`
  const next = `${before}${chunk}${props.content.slice(end)}`
  const caret = start + chunk.length
  applyEdit(next, caret, caret)
}

function wrapSelection(marker: string, placeholder: string) {
  if (!props.editable) return
  const el = textareaRef.value
  if (!el) return
  const start = el.selectionStart
  const end = el.selectionEnd
  const selected = props.content.slice(start, end) || placeholder
  const chunk = `${marker}${selected}${marker}`
  const next = `${props.content.slice(0, start)}${chunk}${props.content.slice(end)}`
  const caret = start + marker.length + selected.length
  applyEdit(next, caret, caret)
}

function insertCodeBlock() {
  if (!props.editable) return
  const el = textareaRef.value
  if (!el) return
  const start = el.selectionStart
  const end = el.selectionEnd
  const selected = props.content.slice(start, end) || '在这里写代码'
  const before = props.content.slice(0, start)
  const lead = before === '' || before.endsWith('\n') ? '' : '\n\n'
  const chunk = `${lead}\`\`\`\n${selected}\n\`\`\``
  const next = `${before}${chunk}${props.content.slice(end)}`
  const caret = start + chunk.length
  applyEdit(next, caret, caret)
}

function onTextareaInput(e: Event) {
  emit('update:content', (e.target as HTMLTextAreaElement).value)
}

defineExpose({ selection })
</script>

<template>
  <Teleport to="body">
    <Transition name="md-full">
      <div
        v-if="open"
        class="fixed inset-0 z-[60] flex flex-col bg-paper"
        role="dialog"
        aria-modal="true"
        :aria-label="title || '全屏编辑'"
      >
        <header class="flex shrink-0 flex-wrap items-center gap-2 border-b border-line px-3 py-2.5 md:px-6 md:py-3">
          <button type="button" class="btn-ghost min-h-10 shrink-0 px-2.5" @click="emit('close')">
            <ArrowLeft class="size-4" /><span class="hidden text-sm sm:inline">返回</span>
          </button>
          <div class="min-w-0 flex-1">
            <p v-if="eyebrow" class="truncate text-2xs text-ink-faint">{{ eyebrow }}</p>
            <input
              v-if="titleEditable"
              class="w-full truncate border-0 bg-transparent p-0 font-display text-lg font-medium leading-[1.4] text-ink outline-hidden placeholder:text-ink-faint md:text-xl"
              :value="title"
              :placeholder="titlePlaceholder"
              maxlength="80"
              :readonly="!editable"
              @input="emit('update:title', ($event.target as HTMLInputElement).value)"
            />
            <p v-else class="truncate font-display text-lg font-medium leading-[1.4] text-ink md:text-xl">{{ title || titlePlaceholder }}</p>
          </div>
          <div class="flex shrink-0 items-center gap-1.5">
            <slot name="chips" />
            <button
              v-if="source?.href && source.actionLabel"
              type="button"
              class="btn-ghost min-h-10 shrink-0 px-2.5"
              @click="emit('open-source')"
            >
              <ExternalLink class="size-4" /><span class="hidden text-sm md:inline">{{ source.actionLabel }}</span>
            </button>
            <button
              v-if="hasCoach && !coachOpen"
              type="button"
              class="btn-soft hidden min-h-10 shrink-0 px-2.5 lg:inline-flex"
              @click="toggleCoach"
            >
              <Sparkles class="size-4" /><span class="hidden text-sm md:inline">AI 教练</span>
            </button>
            <button
              type="button"
              class="btn-ink min-h-10 shrink-0 px-3"
              :disabled="saving || !dirty || !editable"
              @click="emit('save')"
            >
              <Save class="size-4" />{{ saving ? '保存中…' : '保存修改' }}
            </button>
          </div>
        </header>

        <div class="flex min-h-0 flex-1 flex-col lg:flex-row">
          <section class="flex min-h-0 min-w-0 flex-1 flex-col" :class="pane === 'coach' ? 'hidden lg:flex' : ''">
            <div class="flex shrink-0 flex-wrap items-center gap-2 border-b border-line px-3 py-2 md:px-6">
              <SegmentedTabs :tabs="modeTabs" :model-value="mode" aria-label="编辑模式" @update:model-value="setMode" />
              <span class="ml-auto text-2xs tabular-nums text-ink-faint">{{ content.length }} 字</span>
              <span v-if="statusText" class="text-2xs" :class="dirty ? 'text-ink-faint' : 'text-success'">{{ statusText }}</span>
            </div>

            <p v-if="warn" class="mx-3 mt-3 shrink-0 rounded-xl border-l-2 border-warn bg-warn/[0.04] p-3.5 text-sm leading-6 text-ink-soft md:mx-6">
              {{ warn }}
            </p>
            <p v-if="notice" class="mx-3 mt-2 shrink-0 text-2xs leading-5 text-ink-soft md:mx-6" role="status">{{ notice }}</p>
            <p v-if="error" class="mx-3 mt-2 shrink-0 text-2xs leading-5 text-danger md:mx-6" role="alert">{{ error }}</p>

            <div v-if="$slots.top" class="mx-3 mt-3 shrink-0 space-y-3 md:mx-6">
              <slot name="top" />
            </div>

            <div class="flex min-h-0 flex-1 flex-col md:flex-row">
              <div
                v-if="showEditor"
                class="flex min-h-0 min-w-0 flex-col"
                :class="mode === 'split' ? 'md:w-1/2 md:border-r md:border-line' : 'flex-1'"
              >
                <div v-if="mode !== 'preview'" class="flex shrink-0 flex-wrap items-center gap-1 px-3 py-1.5 md:px-6" role="toolbar" aria-label="Markdown 工具">
                  <button type="button" class="btn-ghost h-8 w-8 p-0" title="标题" aria-label="插入标题" @click="insertBlock('## ', '小标题')"><Heading2 class="size-4" /></button>
                  <button type="button" class="btn-ghost h-8 w-8 p-0" title="加粗" aria-label="加粗选中文字" @click="wrapSelection('**', '加粗')"><Bold class="size-4" /></button>
                  <button type="button" class="btn-ghost h-8 w-8 p-0" title="斜体" aria-label="斜体选中文字" @click="wrapSelection('*', '斜体')"><Italic class="size-4" /></button>
                  <button type="button" class="btn-ghost h-8 w-8 p-0" title="列表" aria-label="插入列表项" @click="insertBlock('- ', '列表项')"><List class="size-4" /></button>
                  <button type="button" class="btn-ghost h-8 w-8 p-0" title="引用" aria-label="插入引用" @click="insertBlock('> ', '引用一句')"><Quote class="size-4" /></button>
                  <button type="button" class="btn-ghost h-8 w-8 p-0" title="代码块" aria-label="插入代码块" @click="insertCodeBlock"><Code2 class="size-4" /></button>
                  <button type="button" class="btn-ghost h-8 w-8 p-0" title="分隔线" aria-label="插入分隔线" @click="insertBlock('---', '')"><Minus class="size-4" /></button>
                </div>
                <textarea
                  v-if="editable"
                  ref="textareaRef"
                  class="min-h-0 w-full flex-1 resize-none border-0 bg-transparent px-3 py-3 font-mono text-[15px] leading-7 text-ink outline-hidden md:px-6"
                  :value="content"
                  spellcheck="false"
                  aria-label="Markdown 正文"
                  @input="onTextareaInput"
                />
                <div v-else class="min-h-0 flex-1 overflow-auto px-3 py-3 md:px-6">
                  <MarkdownPreview :source="content" empty-text="（正文不可编辑）" />
                </div>
              </div>
              <div
                v-if="showPreview"
                class="min-h-0 min-w-0 overflow-y-auto overscroll-contain px-3 py-3 md:px-6"
                :class="mode === 'split' ? 'md:w-1/2' : 'flex-1'"
              >
                <MarkdownPreview :source="content" />
              </div>
            </div>

            <div v-if="source || $slots.meta" class="shrink-0 max-h-[38%] overflow-y-auto overscroll-contain border-t border-line bg-surface px-3 py-3 md:px-6">
              <div v-if="source" class="rounded-xl border border-line bg-paper p-3.5">
                <p class="text-2xs text-ink-faint">出处</p>
                <p class="mt-1 text-sm font-medium text-ink">{{ source.label }}</p>
                <p v-if="source.detail" class="mt-1 text-xs leading-6 text-ink-soft">{{ source.detail }}</p>
                <button
                  v-if="source.href && source.actionLabel"
                  type="button"
                  class="btn-soft mt-2.5 min-h-9 px-3 text-xs"
                  @click="emit('open-source')"
                >
                  {{ source.actionLabel }}
                </button>
              </div>
              <div v-if="$slots.meta" class="mt-3">
                <slot name="meta" />
              </div>
            </div>
          </section>

          <aside
            v-if="hasCoach"
            class="min-h-0 min-w-0 flex-col border-line lg:min-w-[20rem] lg:max-w-[30rem] lg:border-l"
            :class="asideClass"
          >
            <div class="flex shrink-0 items-center gap-2 border-b border-line px-3 py-2 lg:px-4">
              <Sparkles class="size-4 text-brand" aria-hidden="true" />
              <p class="text-sm font-medium text-ink">AI 教练</p>
              <button
                type="button"
                class="btn-ghost ml-auto hidden h-8 w-8 p-0 lg:inline-flex"
                :title="coachOpen ? '收起教练' : '展开教练'"
                :aria-label="coachOpen ? '收起 AI 教练' : '展开 AI 教练'"
                @click="toggleCoach"
              >
                <PanelRightClose v-if="coachOpen" class="size-4" />
                <PanelRightOpen v-else class="size-4" />
              </button>
            </div>
            <div class="min-h-0 flex-1 px-2 pb-[max(0.5rem,env(safe-area-inset-bottom))] pt-2 lg:px-3">
              <slot name="coach" />
            </div>
          </aside>
        </div>

        <nav v-if="hasCoach" class="flex shrink-0 gap-1.5 border-t border-line px-3 py-2 lg:hidden" role="tablist" aria-label="编辑与教练">
          <button
            v-for="t in paneTabs"
            :key="t.key"
            type="button"
            role="tab"
            class="chip min-h-9 flex-1 justify-center border text-sm"
            :class="pane === t.key ? 'border-brand/30 bg-brand/[0.06] font-medium text-brand' : 'border-line bg-surface text-ink-soft'"
            :aria-selected="pane === t.key"
            @click="setPane(t.key)"
          >
            <component :is="t.icon" class="mr-1 inline size-3.5" aria-hidden="true" />{{ t.title }}
          </button>
        </nav>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.md-full-enter-active,
.md-full-leave-active {
  transition: opacity var(--dur-base) var(--ease-soft), transform var(--dur-base) var(--ease-soft);
}
.md-full-enter-from,
.md-full-leave-to {
  opacity: 0;
  transform: translateY(8px) scale(0.99);
}
</style>
