<script setup lang="ts">
import { Circle, Eraser, Grid2X2, Highlighter, Orbit, PenLine, Redo2, Slash, Square, Trash2, Triangle, Undo2 } from 'lucide-vue-next'
import type { InkAxesKind, InkDash, InkShapeKind } from '@/lib/ink'

export type InkUiTool = 'pen' | 'highlighter' | 'eraser' | InkShapeKind | InkAxesKind

const props = defineProps<{
  tool: InkUiTool
  color: string
  width: number
  lineDash: InkDash
  allowTouch: boolean
  disabled?: boolean
  canUndo: boolean
  canRedo: boolean
}>()
const emit = defineEmits<{
  'update:tool': [tool: InkUiTool]
  'update:color': [color: string]
  'update:width': [width: number]
  'update:lineDash': [dash: InkDash]
  'update:allowTouch': [allow: boolean]
  undo: []
  redo: []
  clear: []
  insertAxes: [kind: InkAxesKind]
}>()
const colors = [
  { value: '#30302e', label: '墨黑' }, { value: '#a54732', label: '赭红' }, { value: '#52634c', label: '深绿' },
  { value: '#876044', label: '暖棕' }, { value: '#326d76', label: '青蓝' }, { value: '#a44e63', label: '莓红' },
]
const widths = [{ value: 2, label: '极细' }, { value: 4, label: '细' }, { value: 7, label: '中' }, { value: 12, label: '粗' }, { value: 20, label: '特粗' }]
const dashes = [{ value: 'solid', label: '实线' }, { value: 'dashed', label: '虚线' }, { value: 'dotted', label: '点线' }] as const
const primaryTools = [
  { value: 'pen', label: '钢笔', icon: PenLine }, { value: 'highlighter', label: '荧光笔', icon: Highlighter }, { value: 'eraser', label: '橡皮', icon: Eraser },
] as const
const shapes = [
  { value: 'line', label: '直线', icon: Slash }, { value: 'rect', label: '矩形', icon: Square }, { value: 'circle', label: '圆', icon: Circle },
  { value: 'ellipse', label: '椭圆', icon: Circle }, { value: 'triangle', label: '三角形', icon: Triangle },
] as const
function selectTool(tool: InkUiTool) { emit('update:tool', tool) }
</script>

<template>
  <div class="rounded-xl border border-line bg-surface p-2" aria-label="笔记工具栏">
    <div class="flex min-w-0 flex-wrap items-center gap-1 pb-1" role="toolbar" aria-label="笔与图形工具">
      <button v-for="item in primaryTools" :key="item.value" type="button" class="ink-tool" :class="tool === item.value ? 'ink-tool-active' : ''" :aria-pressed="tool === item.value" :disabled="disabled" @click="selectTool(item.value)"><component :is="item.icon" class="size-4" aria-hidden="true" /><span>{{ item.label }}</span></button>
      <span class="mx-1 h-6 w-px shrink-0 bg-line" aria-hidden="true" />
      <details class="group relative shrink-0">
        <summary class="ink-tool list-none" :class="shapes.some(item => item.value === tool) ? 'ink-tool-active' : ''" :aria-label="`图形工具，当前${shapes.find(item => item.value === tool)?.label ?? '未选择'}`"><Square class="size-4" aria-hidden="true" />图形</summary>
        <div class="absolute left-0 top-full z-30 mt-1 grid w-56 grid-cols-2 gap-1 rounded-xl border border-line bg-surface p-2 shadow-pop">
          <button v-for="item in shapes" :key="item.value" type="button" class="ink-tool" :class="tool === item.value ? 'ink-tool-active' : ''" :disabled="disabled" @click="selectTool(item.value); ($event.currentTarget as HTMLButtonElement).closest('details')?.removeAttribute('open')"><component :is="item.icon" class="size-4" aria-hidden="true" />{{ item.label }}</button>
        </div>
      </details>
      <details class="relative shrink-0">
        <summary class="ink-tool list-none" aria-label="插入坐标系"><Grid2X2 class="size-4" aria-hidden="true" />坐标系</summary>
        <div class="absolute left-0 top-full z-30 mt-1 w-48 rounded-xl border border-line bg-surface p-2 shadow-pop">
          <button type="button" class="ink-tool w-full" :disabled="disabled" @click="emit('insertAxes', 'cartesian'); ($event.currentTarget as HTMLButtonElement).closest('details')?.removeAttribute('open')"><Grid2X2 class="size-4" />二维平面坐标系</button>
          <button type="button" class="ink-tool mt-1 w-full" :disabled="disabled" @click="emit('insertAxes', 'polar'); ($event.currentTarget as HTMLButtonElement).closest('details')?.removeAttribute('open')"><Orbit class="size-4" />极坐标系</button>
        </div>
      </details>
      <span class="ml-auto flex shrink-0 gap-1 pl-1">
        <button type="button" class="ink-icon" aria-label="撤销" :disabled="disabled || !canUndo" @click="emit('undo')"><Undo2 class="size-4" /></button>
        <button type="button" class="ink-icon" aria-label="重做" :disabled="disabled || !canRedo" @click="emit('redo')"><Redo2 class="size-4" /></button>
        <button type="button" class="ink-icon text-danger" aria-label="清空全部笔迹和图形" :disabled="disabled" @click="emit('clear')"><Trash2 class="size-4" /></button>
      </span>
    </div>

    <div class="mt-1 flex flex-wrap items-center gap-x-3 gap-y-2 border-t border-line pt-2">
      <fieldset class="flex items-center gap-1" :disabled="disabled"><legend class="sr-only">笔色</legend><button v-for="item in colors" :key="item.value" type="button" class="grid size-9 place-items-center rounded-full transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-focus" :class="color === item.value ? 'bg-sand' : 'hover:bg-sand/50'" :aria-label="item.label" :aria-pressed="color === item.value" @click="emit('update:color', item.value)"><span class="size-4 rounded-full" :class="color === item.value ? 'ring-2 ring-ink/80' : 'ring-1 ring-ink/45'" :style="{ backgroundColor: item.value }" /></button></fieldset>
      <label class="flex min-h-9 items-center gap-1.5 text-xs text-ink-soft">粗细<select class="ink-select" :value="width" :disabled="disabled" @change="emit('update:width', Number(($event.target as HTMLSelectElement).value))"><option v-for="item in widths" :key="item.value" :value="item.value">{{ item.label }}</option></select></label>
      <label class="flex min-h-9 items-center gap-1.5 text-xs text-ink-soft">线型<select class="ink-select" :value="lineDash" :disabled="disabled" @change="emit('update:lineDash', ($event.target as HTMLSelectElement).value as InkDash)"><option v-for="item in dashes" :key="item.value" :value="item.value">{{ item.label }}</option></select></label>
      <label class="ml-auto flex min-h-9 cursor-pointer items-center gap-2 text-xs text-ink-soft"><input type="checkbox" class="size-4 accent-brand" :checked="allowTouch" :disabled="disabled" @change="emit('update:allowTouch', ($event.target as HTMLInputElement).checked)" />触摸绘画</label>
    </div>
    <p class="sr-only" role="status">当前工具 {{ props.tool }}</p>
  </div>
</template>

<style scoped>
.ink-tool { @apply inline-flex min-h-10 shrink-0 cursor-pointer items-center justify-center gap-1.5 rounded-lg px-2.5 text-xs text-ink-soft transition-colors hover:bg-sand/60 hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-focus disabled:cursor-not-allowed disabled:opacity-40; }
.ink-tool-active { @apply bg-sand font-medium text-ink; }
.ink-icon { @apply grid size-10 shrink-0 place-items-center rounded-full text-ink-soft transition-colors hover:bg-sand/60 hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-focus disabled:opacity-30; }
.ink-select { @apply h-9 rounded-lg border border-line bg-surface px-2 text-xs text-ink focus:border-brand focus:outline-none; }
</style>
