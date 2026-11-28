<script setup lang="ts">
import { computed } from 'vue'
import { ChevronDown, ChevronUp, Plus, Trash2 } from '@lucide/vue'
import {
  addChild,
  flattenForEdit,
  moveNode,
  removeNode,
  setText,
  MINDMAP_MAX_NODES,
  NODE_TEXT_MAX,
  TONE_BORDER_CLASS,
  TONE_CHIP_CLASS,
  type MindmapDoc,
  type MatchedAnnotation,
} from './outlineMindmap'

const props = withDefaults(
  defineProps<{ doc: MindmapDoc; matched?: Record<string, MatchedAnnotation>; selectedId?: string | null; disabled?: boolean }>(),
  { matched: () => ({}), selectedId: null, disabled: false },
)
const emit = defineEmits<{ change: [doc: MindmapDoc]; select: [id: string] }>()

const rows = computed(() => flattenForEdit(props.doc))
const full = computed(() => rows.value.length >= MINDMAP_MAX_NODES)

function rowLabel(depth: number, index: number): string {
  if (depth === 0) return '中心'
  return depth === 1 ? `分支 ${index + 1}` : '子节点'
}

function onInput(id: string, value: string) {
  const next = setText(props.doc, id, value)
  if (next) emit('change', next)
}

function addChildTo(parentId: string) {
  const added = addChild(props.doc, parentId)
  if (!added) return
  emit('change', added.doc)
  emit('select', added.node.id)
}

function drop(id: string) {
  if (!window.confirm('删掉这个节点？它下面的子节点会一起删。')) return
  const next = removeNode(props.doc, id)
  if (next) emit('change', next)
}

function shift(id: string, delta: number) {
  const next = moveNode(props.doc, id, delta)
  if (next) emit('change', next)
}

function select(id: string) {
  if (props.selectedId !== id) emit('select', id)
}
</script>

<template>
  <div class="min-w-0" data-testid="outline-tree-editor">
    <ul class="space-y-2.5">
      <li
        v-for="row in rows"
        :key="row.id"
        class="rounded-xl border p-3 transition-colors"
        :class="selectedId === row.id ? 'border-focus/60 bg-focus/[0.04]' : 'border-line bg-surface'"
        :style="{ marginLeft: `${Math.min(row.depth, 3) * 0.9}rem` }"
        @click="select(row.id)"
      >
        <div class="flex flex-wrap items-center gap-1.5">
          <span class="chip h-7 border border-line px-2 text-2xs text-ink-soft">{{ rowLabel(row.depth, row.index) }}</span>
          <span v-if="row.depth > 0 && row.childCount" class="text-2xs text-ink-faint">{{ row.childCount }} 个子节点</span>
          <div class="ml-auto flex flex-wrap gap-1">
            <button type="button" class="tree-tool" :disabled="disabled || full" :aria-label="`给${rowLabel(row.depth, row.index)}加子节点`" @click.stop="addChildTo(row.id)">
              <Plus class="h-3.5 w-3.5" />加子节点
            </button>
            <button v-if="row.parentId" type="button" class="tree-tool" :disabled="disabled || row.index === 0" :aria-label="`上移${rowLabel(row.depth, row.index)}`" @click.stop="shift(row.id, -1)">
              <ChevronUp class="h-3.5 w-3.5" />
            </button>
            <button v-if="row.parentId" type="button" class="tree-tool" :disabled="disabled" :aria-label="`下移${rowLabel(row.depth, row.index)}`" @click.stop="shift(row.id, 1)">
              <ChevronDown class="h-3.5 w-3.5" />
            </button>
            <button v-if="row.parentId" type="button" class="tree-tool text-danger/80" :disabled="disabled" :aria-label="`删除${rowLabel(row.depth, row.index)}`" @click.stop="drop(row.id)">
              <Trash2 class="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
        <label class="sr-only" :for="`outline-node-${row.id}`">{{ rowLabel(row.depth, row.index) }}内容</label>
        <textarea
          :id="`outline-node-${row.id}`"
          :value="row.text"
          rows="2"
          class="input mt-2 resize-y !text-sm leading-6"
          :maxlength="NODE_TEXT_MAX"
          :placeholder="row.depth === 0 ? '一句话说清中心论点' : '这个分支要说什么'"
          :disabled="disabled"
          @focus="select(row.id)"
          @input="onInput(row.id, ($event.target as HTMLTextAreaElement).value)"
        />
        <div
          v-if="matched[row.id]"
          class="mt-2 border-l-2 pl-2.5"
          :class="TONE_BORDER_CLASS[matched[row.id].tone]"
          data-testid="outline-node-annotation"
        >
          <div class="flex flex-wrap items-center gap-1.5">
            <span class="chip h-6 px-2 text-2xs" :class="TONE_CHIP_CLASS[matched[row.id].tone]">AI · {{ matched[row.id].verdict }}</span>
          </div>
          <p class="mt-1 break-words text-xs leading-5 text-ink-soft">{{ matched[row.id].comment }}</p>
        </div>
      </li>
    </ul>
    <p v-if="full" class="mt-2 text-2xs text-ink-faint">节点已到上限（{{ MINDMAP_MAX_NODES }} 个），先合并或删掉一些。</p>
  </div>
</template>

<style scoped>
@reference "../../style.css";
.tree-tool {
  @apply inline-flex min-h-8 items-center justify-center gap-0.5 rounded-md border border-transparent px-1.5 text-2xs text-ink-soft transition-colors hover:border-line hover:bg-sand/50 disabled:pointer-events-none disabled:opacity-40 focus-visible:outline-2 focus-visible:outline-brand;
}
</style>
