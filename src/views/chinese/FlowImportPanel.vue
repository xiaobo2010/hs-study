<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowDown, ArrowUp, ChevronsRight, ImagePlus, Merge, Plus, Scissors, Trash2, X } from '@lucide/vue'
import OcrInput from '@/components/OcrInput.vue'
import { appendOcrText } from '@/lib/ocr-text'
import { FLOW_PARA_MAX, splitArticleParagraphs, splitFlowImportItem, type FlowImportDest, type FlowImportItem } from './compositionFlow'
import type { WenshuParaMode } from './wenshuTypes'
import { count } from './wenshuEngine'
import { showToast } from './wenshuStore'

const props = withDefaults(defineProps<{ disabled?: boolean; targetKey?: string | number; bodyCount?: number }>(), {
  disabled: false,
  targetKey: 'flow-import',
  bodyCount: 0,
})

const emit = defineEmits<{
  apply: [items: FlowImportItem[], done: (result: { ok: boolean; reason?: string }) => void]
  close: []
}>()

const DEST_LABEL: Record<FlowImportDest, string> = { intro: '开头', body: '主体段', outro: '结尾' }
const MODE_LABEL: Record<WenshuParaMode, string> = { text: '整段输入', slots: '六格模板', transition: '过渡模板' }

const raw = ref('')
const items = ref<FlowImportItem[]>([])
const notice = ref('')
const editors = new Map<string, HTMLTextAreaElement>()
let nextId = 0

const activeItems = computed(() => items.value.filter((item) => item.text.trim()))
const bodyStaged = computed(() => activeItems.value.filter((item) => item.dest === 'body').length)
const projected = computed(() => props.bodyCount + bodyStaged.value)
const overflow = computed(() => projected.value > FLOW_PARA_MAX)
const dirtyStaged = computed(() => items.value.some((item) => item.text.trim()))

watch(() => props.targetKey, () => {
  items.value = []
  raw.value = ''
  notice.value = ''
  editors.clear()
})

function bindEditor(id: string, el: unknown): void {
  if (el instanceof HTMLTextAreaElement) editors.set(id, el)
  else editors.delete(id)
}

function makeItem(text: string, dest: FlowImportDest = 'body'): FlowImportItem {
  return { id: `i${++nextId}`, text, dest, mode: 'text' }
}

function appendSplit(text: string): void {
  const chunks = splitArticleParagraphs(text)
  for (const chunk of chunks) items.value.push(makeItem(chunk))
}

function onRecognized(text: string): void {
  raw.value = appendOcrText(raw.value, text)
  appendSplit(text)
  notice.value = '已按顺序追加并拆成文段，可逐段校对。'
}

function resplit(): void {
  const chunks = splitArticleParagraphs(raw.value)
  if (!chunks.length) {
    notice.value = '还没有可拆分的原文。'
    return
  }
  if (dirtyStaged.value && !window.confirm('重新拆分会替换下面已校对的文段。确定？')) return
  items.value = chunks.map((chunk) => makeItem(chunk))
  notice.value = `拆出 ${chunks.length} 段，可继续改。`
}

function move(index: number, step: number): void {
  const next = index + step
  if (next < 0 || next >= items.value.length) return
  const list = items.value.slice()
  const [item] = list.splice(index, 1)
  list.splice(next, 0, item!)
  items.value = list
}

function splitAt(index: number): void {
  const item = items.value[index]
  if (!item) return
  const at = editors.get(item.id)?.selectionStart ?? -1
  if (at <= 0 || at >= item.text.length) {
    notice.value = '把光标放在段落中间，再点「拆分」。'
    return
  }
  const parts = splitFlowImportItem(item, at)
  if (parts.length !== 2) {
    notice.value = '把光标放在段落中间，再点「拆分」。'
    return
  }
  const list = items.value.slice()
  list.splice(index, 1, ...parts)
  items.value = list
}

function mergeUp(index: number): void {
  if (index <= 0) return
  const prev = items.value[index - 1]!
  const item = items.value[index]!
  const list = items.value.slice()
  list.splice(index - 1, 2, { ...prev, text: [prev.text.trimEnd(), item.text.trimStart()].filter(Boolean).join('\n') })
  items.value = list
}

function dropItem(index: number): void {
  const item = items.value[index]
  if (!item) return
  if (item.text.trim() && !window.confirm('这一段有内容，删掉后不保留。确定删除？')) return
  items.value = items.value.filter((_, i) => i !== index)
}

function setDest(item: FlowImportItem, dest: FlowImportDest): void {
  item.dest = dest
  if (dest !== 'body') item.mode = 'text'
}

function setMode(item: FlowImportItem, mode: WenshuParaMode): void {
  item.mode = mode
}

function clearStaged(): void {
  if (dirtyStaged.value && !window.confirm('清空暂存的文段？还没导入的内容不保留。')) return
  items.value = []
  raw.value = ''
  notice.value = ''
}

function requestApply(): void {
  const rows = items.value
  if (!rows.length) {
    notice.value = '还没有可导入的文段。'
    return
  }
  emit('apply', rows.map((item) => ({ ...item })), (result) => {
    if (result.ok) {
      items.value = []
      notice.value = '已导入到编辑区，原文仍留在上方，可再拆再导。'
    } else {
      notice.value = result.reason || '没有导入，暂存的文段都还在。'
    }
  })
}
</script>

<template>
  <section class="rounded-2xl border border-chinese/25 bg-chinese/[0.03] p-3.5 sm:p-4" aria-label="拍照导入文章" data-testid="flow-import-panel">
    <div class="flex flex-wrap items-center gap-2">
      <b class="text-sm font-medium text-ink"><ImagePlus class="mr-1 inline h-4 w-4 text-chinese" aria-hidden="true" />拍照导入文章</b>
      <span class="chip border border-line text-ink-soft">识别与粘贴都先进暂存，点「导入」才进编辑区</span>
      <button type="button" class="tree-tool ml-auto text-danger/80" :disabled="disabled" aria-label="关闭导入面板" @click="emit('close')">
        <X class="h-3.5 w-3.5" />收起
      </button>
    </div>

    <div class="mt-3 space-y-2">
      <label for="flow-import-raw" class="label">识别／粘贴的文章原文</label>
      <textarea
        id="flow-import-raw"
        v-model="raw"
        rows="4"
        class="input block resize-y !text-base"
        placeholder="拍照识别会按上传顺序追加到这里，也可以直接粘贴整篇文章。"
        :disabled="disabled"
      />
      <OcrInput :target-key="targetKey" :disabled="disabled" :current-text="raw" :max-length="200000" @recognized="onRecognized" />
      <div class="flex flex-wrap gap-2">
        <button type="button" class="btn-ghost h-9" :disabled="disabled || !raw.trim()" @click="resplit">按原文重新拆成文段</button>
        <button type="button" class="btn-ghost h-9" :disabled="disabled" @click="items.push(makeItem(''))">
          <Plus class="h-3.5 w-3.5" aria-hidden="true" />手动加一段
        </button>
        <button type="button" class="btn-ghost h-9 text-danger" :disabled="disabled || (!items.length && !raw)" @click="clearStaged">取消本次导入</button>
      </div>
    </div>

    <ol v-if="items.length" class="mt-4 space-y-2.5">
      <li v-for="(item, index) in items" :key="item.id" class="rounded-xl border border-line bg-surface p-3">
        <div class="flex flex-wrap items-center gap-1.5">
          <span class="chip h-6 px-2 text-2xs text-ink-faint">第 {{ index + 1 }} 段 · {{ count(item.text) }} 字</span>
          <label :for="`flow-import-dest-${item.id}`" class="sr-only">第 {{ index + 1 }} 段导入到</label>
          <select
            :id="`flow-import-dest-${item.id}`"
            class="input h-8 min-w-24 !text-xs"
            :value="item.dest"
            :disabled="disabled"
            @change="setDest(item, ($event.target as HTMLSelectElement).value as FlowImportDest)"
          >
            <option v-for="(label, key) in DEST_LABEL" :key="key" :value="key">{{ label }}</option>
          </select>
          <template v-if="item.dest === 'body'">
            <label :for="`flow-import-mode-${item.id}`" class="sr-only">第 {{ index + 1 }} 段写法</label>
            <select
              :id="`flow-import-mode-${item.id}`"
              class="input h-8 min-w-24 !text-xs"
              :value="item.mode"
              :disabled="disabled"
              @change="setMode(item, ($event.target as HTMLSelectElement).value as WenshuParaMode)"
            >
              <option v-for="(label, key) in MODE_LABEL" :key="key" :value="key">{{ label }}</option>
            </select>
          </template>
          <span class="ml-auto flex flex-wrap items-center gap-0.5">
            <button type="button" class="tree-tool" :disabled="disabled || index === 0" :aria-label="`第 ${index + 1} 段上移`" @click="move(index, -1)"><ArrowUp class="h-3.5 w-3.5" /></button>
            <button type="button" class="tree-tool" :disabled="disabled || index === items.length - 1" :aria-label="`第 ${index + 1} 段下移`" @click="move(index, 1)"><ArrowDown class="h-3.5 w-3.5" /></button>
            <button type="button" class="tree-tool" :disabled="disabled" :aria-label="`拆分第 ${index + 1} 段`" title="把光标放在段落中间，从这里拆开" @click="splitAt(index)"><Scissors class="h-3.5 w-3.5" /></button>
            <button type="button" class="tree-tool" :disabled="disabled || index === 0" :aria-label="`第 ${index + 1} 段并到上一段`" @click="mergeUp(index)"><Merge class="h-3.5 w-3.5" /></button>
            <button type="button" class="tree-tool text-danger/80" :disabled="disabled" :aria-label="`删除第 ${index + 1} 段`" @click="dropItem(index)"><Trash2 class="h-3.5 w-3.5" /></button>
          </span>
        </div>
        <label :for="`flow-import-text-${item.id}`" class="sr-only">第 {{ index + 1 }} 段内容</label>
        <textarea
          :id="`flow-import-text-${item.id}`"
          :ref="(el) => bindEditor(item.id, el)"
          v-model="item.text"
          rows="3"
          class="input mt-2 block resize-y !text-base"
          placeholder="这一段的正文，可直接改。"
          :disabled="disabled"
        />
        <p v-if="item.dest === 'body' && item.mode === 'transition'" class="mt-1 text-2xs leading-5 text-ink-faint">
          过渡模板：这段会作为「过渡句」（必填），上文论点／下文论点导入后可补。
        </p>
      </li>
    </ol>

    <p v-if="notice" class="mt-3 text-xs leading-6 text-ink-soft" role="status">{{ notice }}</p>

    <div class="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3">
      <span class="text-xs tabular-nums" :class="overflow ? 'text-danger' : 'text-ink-faint'">
        暂存 {{ items.length }} 段 · 主体段预计 {{ projected }} / {{ FLOW_PARA_MAX }}
      </span>
      <span class="text-xs text-ink-faint">开头、结尾各最多导入一段；已有内容不会被悄悄覆盖。</span>
      <button type="button" class="btn-ink ml-auto h-10" :disabled="disabled || !items.length" @click="requestApply">
        <ChevronsRight class="h-4 w-4" aria-hidden="true" />导入到编辑区
      </button>
    </div>
  </section>
</template>

<style scoped>
@reference "../../style.css";
.tree-tool {
  @apply inline-flex min-h-8 items-center justify-center gap-0.5 rounded-md border border-transparent px-1.5 text-2xs text-ink-soft transition-colors hover:border-line hover:bg-sand/50 disabled:pointer-events-none disabled:opacity-40 focus-visible:outline-2 focus-visible:outline-brand;
}
</style>
