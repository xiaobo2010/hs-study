<script setup lang="ts">
import { computed, ref } from 'vue'
import { Delete, History, RotateCcw } from 'lucide-vue-next'
import { createCalculationHistoryEntry, evaluateCalculation, pushCalculationHistory, type AngleMode, type CalculationHistoryEntry } from '@/lib/math-lab'

export type CalculatorAngleMode = AngleMode
export interface CalculatorState { expression: string; angleMode: CalculatorAngleMode }
export type CalculationHistoryItem = CalculationHistoryEntry

const props = defineProps<{ initial?: CalculatorState }>()
const emit = defineEmits<{ change: [state: CalculatorState] }>()
const expression = ref(props.initial?.expression ?? '')
const angleMode = ref<CalculatorAngleMode>(props.initial?.angleMode ?? 'rad')
const result = ref('')
const error = ref('')
const history = ref<CalculationHistoryItem[]>([])
const display = computed(() => result.value || expression.value || '0')
const keys = [
  ['sin(', 'cos(', 'tan(', '('],
  ['ln(', 'log(', 'sqrt(', ')'],
  ['7', '8', '9', '/'],
  ['4', '5', '6', '*'],
  ['1', '2', '3', '-'],
  ['0', '.', 'pi', '+'],
  ['e', '^', 'abs(', 'exp('],
]

function changed() {
  result.value = ''
  error.value = ''
  emit('change', { expression: expression.value, angleMode: angleMode.value })
}

function append(value: string) {
  expression.value += value
  changed()
}

function backspace() {
  expression.value = expression.value.slice(0, -1)
  changed()
}

function clear() {
  expression.value = ''
  result.value = ''
  error.value = ''
  emit('change', { expression: '', angleMode: angleMode.value })
}

function setAngleMode(mode: CalculatorAngleMode) {
  angleMode.value = mode
  changed()
}

function evaluateExpression(source = expression.value, record = true) {
  const evaluated = evaluateCalculation(source, angleMode.value)
  expression.value = evaluated.expression
  result.value = evaluated.display
  error.value = evaluated.error ?? ''
  if (evaluated.ok && record) {
    const entry = createCalculationHistoryEntry(evaluated)
    if (entry) history.value = pushCalculationHistory(history.value, entry)
  }
  emit('change', { expression: evaluated.expression, angleMode: angleMode.value })
  return evaluated.ok ? evaluated.display : null
}

function restore(item: CalculationHistoryItem) {
  expression.value = item.expression
  angleMode.value = item.angleMode
  result.value = item.display
  error.value = ''
  emit('change', { expression: item.expression, angleMode: item.angleMode })
}

function applyProposal(state: CalculatorState) {
  expression.value = state.expression
  angleMode.value = state.angleMode
  evaluateExpression()
}

function restoreHistory(entries: CalculationHistoryItem[]) {
  history.value = entries.filter((item) => typeof item.expression === 'string' && typeof item.display === 'string').slice(0, 50)
}

defineExpose({ applyProposal, evaluateExpression, restoreHistory, snapshot: (): CalculatorState => ({ expression: expression.value, angleMode: angleMode.value }), history })
</script>

<template>
  <div class="min-w-0" data-od-id="scientific-calculator">
    <div class="rounded-2xl border border-line bg-paper p-4 sm:p-5">
      <div class="flex items-center justify-between gap-3">
        <span class="text-xs font-medium tracking-[0.02em] text-ink-soft">科学计算器</span>
        <div class="flex rounded-lg border border-line bg-surface p-0.5" role="group" aria-label="角度单位">
          <button type="button" class="min-h-8 rounded-md px-3 text-xs" :class="angleMode === 'rad' ? 'bg-math/10 font-medium text-math' : 'text-ink-soft'" :aria-pressed="angleMode === 'rad'" @click="setAngleMode('rad')">弧度</button>
          <button type="button" class="min-h-8 rounded-md px-3 text-xs" :class="angleMode === 'deg' ? 'bg-math/10 font-medium text-math' : 'text-ink-soft'" :aria-pressed="angleMode === 'deg'" @click="setAngleMode('deg')">角度</button>
        </div>
      </div>
      <label for="calculator-expression" class="sr-only">计算式</label>
      <textarea id="calculator-expression" v-model="expression" rows="2" class="mt-4 block min-h-20 w-full resize-y rounded-xl border border-line bg-surface px-3 py-2 text-right font-mono text-lg leading-8 text-ink focus:border-math focus:outline-none" maxlength="160" spellcheck="false" placeholder="例如 sin(pi/6)+2i" @input="changed" @keydown.ctrl.enter.prevent="evaluateExpression()" />
      <output class="mt-3 block min-h-10 break-all text-right font-display text-3xl font-medium leading-[1.4] tabular-nums text-ink" aria-live="polite" aria-label="计算结果">{{ display }}</output>
      <p v-if="error" class="mt-2 text-right text-xs leading-6 text-danger" role="alert">{{ error }}</p>
      <p v-else class="mt-2 text-right text-xs leading-6 text-ink-faint">支持 + − × ÷、幂、三角、对数、根式与复数主值（如 2i）；Ctrl / Command + Enter 计算</p>
    </div>

    <div class="mt-4" role="group" aria-label="计算器键盘">
      <div class="grid grid-cols-4 gap-2">
        <template v-for="row in keys" :key="row.join('-')">
          <button v-for="key in row" :key="key" type="button" class="min-h-11 whitespace-nowrap rounded-lg border border-line bg-surface px-1 font-mono text-sm text-ink transition-colors hover:bg-sand/60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-math" @click="append(key)">{{ key }}</button>
        </template>
      </div>
      <div class="mt-2 grid grid-cols-3 gap-2">
        <button type="button" class="min-h-11 whitespace-nowrap rounded-lg border border-line bg-surface px-1 font-mono text-sm text-ink transition-colors hover:bg-sand/60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-math" @click="append('i')">i</button>
        <button type="button" class="btn-ghost min-h-11 whitespace-nowrap px-1" @click="backspace"><Delete class="size-4" aria-hidden="true" /><span>退格</span></button>
        <button type="button" class="btn-ghost min-h-11 whitespace-nowrap px-1" @click="clear"><RotateCcw class="size-4" aria-hidden="true" /><span>清空</span></button>
      </div>
      <button type="button" class="btn-brand mt-2 min-h-11 w-full whitespace-nowrap bg-math text-on-accent hover:bg-math/90" aria-label="计算（Ctrl 或 Command 加 Enter）" @click="evaluateExpression()">计算 <span class="hidden text-xs opacity-80 sm:inline">Ctrl / Cmd ↵</span></button>
    </div>

    <section class="mt-6 border-t border-line pt-4" aria-labelledby="calculator-history-title">
      <h3 id="calculator-history-title" class="flex items-center gap-2 text-sm font-medium text-ink"><History class="size-4 text-ink-faint" aria-hidden="true" />计算历史 <span class="font-normal text-ink-faint">{{ history.length }} / 50</span></h3>
      <p v-if="!history.length" class="mt-3 text-sm leading-7 text-ink-soft">完成一次计算后，可从这里带回表达式继续探究。</p>
      <ol v-else class="mt-3 divide-y divide-line">
        <li v-for="item in history" :key="`${item.createdAt}-${item.expression}`">
          <button type="button" class="group flex min-h-14 w-full min-w-0 items-center justify-between gap-3 py-2 text-left" @click="restore(item)">
            <span class="min-w-0"><span class="block truncate font-mono text-xs text-ink-soft">{{ item.expression }}</span><span class="mt-0.5 block text-2xs text-ink-faint">{{ item.angleMode === 'deg' ? '角度' : '弧度' }}</span></span>
            <span class="shrink-0 font-mono text-sm tabular-nums text-ink group-hover:text-math">= {{ item.display }}</span>
          </button>
        </li>
      </ol>
    </section>
  </div>
</template>
