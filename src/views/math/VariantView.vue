<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ArrowRight, Check, Eye, RefreshCw, ShieldCheck, Sparkles } from '@lucide/vue'
import { useRoute } from 'vue-router'
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'
import OcrInput from '@/components/OcrInput.vue'
import { ApiError } from '@/api/client'
import { attemptVariant, fetchMathVariants, fetchVariants, generateVariant, type MathVariant, type VariantAttemptResult } from '@/api/math'
import { useMock } from '@/lib/mode'
import type { VariantItem, VariantKind } from '@/mock/types'
import { useCoachStore } from '@/stores/coach'
import { questionCoachDraft } from '@/views/questionCoachDraft'

const route = useRoute()
const coach = useCoachStore()
const mocks = ref<VariantItem[]>([])
const variants = ref<MathVariant[]>([])
const loading = ref(true)
const generating = ref(false)
const submitting = ref(false)
const loadError = ref('')
const generateError = ref('')
const generateNote = ref('')
const attemptError = ref('')
const answers = ref<Record<string, string>>({})
const hints = ref<Record<string, boolean>>({})
const results = ref<Record<string, VariantAttemptResult>>({})
const completed = ref(new Set<string>())
const sourceItemId = computed(() => {
  const raw = Array.isArray(route.query.source) ? route.query.source[0] : route.query.source
  const id = typeof raw === 'string' ? Number(raw) : NaN
  return Number.isSafeInteger(id) && id > 0 ? id : null
})
const selectedId = computed(() => typeof route.query.variant === 'string' ? route.query.variant : '')
const items = computed(() => useMock ? mocks.value : variants.value)
const current = computed(() => items.value.find((item) => item.id === selectedId.value))
const result = computed(() => results.value[selectedId.value])
const listPath = computed(() => ({ path: '/math/variant', query: sourceItemId.value === null ? {} : { source: String(sourceItemId.value) } }))
const descriptions: Record<VariantKind, string> = {
  isomorphic: '换一层题面，试试原来的方法。',
  condition: '条件变了，判断哪里需要重新推导。',
  reverse: '把恒成立改为存在性，辨清结论的方向。',
}

let loadSequence = 0
let scope = 0
let attemptSequence = 0
onBeforeUnmount(() => { scope++; loadSequence++; attemptSequence++ })

function message(error: unknown, fallback: string) {
  return error instanceof ApiError ? error.message : fallback
}

async function reload() {
  const sequence = ++loadSequence
  const source = sourceItemId.value
  loading.value = true
  loadError.value = ''
  try {
    if (useMock) {
      const items = await fetchVariants()
      if (sequence === loadSequence) mocks.value = items
    } else {
      const items = await fetchMathVariants(source ?? undefined)
      if (sequence === loadSequence) variants.value = items
    }
  } catch (error) {
    if (sequence === loadSequence) loadError.value = message(error, '变式加载失败，请重试。')
  } finally {
    if (sequence === loadSequence) loading.value = false
  }
}

watch(sourceItemId, () => {
  scope++
  attemptSequence++
  submitting.value = false
  attemptError.value = ''
  generating.value = false
  generateError.value = ''
  generateNote.value = ''
  variants.value = []
  void reload()
}, { immediate: true, flush: 'sync' })

watch(selectedId, () => {
  attemptSequence++
  submitting.value = false
  attemptError.value = ''
}, { flush: 'sync' })

async function onGenerate() {
  const source = sourceItemId.value
  if (source === null || generating.value || submitting.value || loading.value) return
  const requestScope = scope
  generating.value = true
  generateError.value = ''
  generateNote.value = ''
  try {
    await generateVariant(source)
    if (requestScope !== scope) return
    await reload()
    if (requestScope === scope && !loadError.value) generateNote.value = '变式列表已更新。'
  } catch (error) {
    if (requestScope === scope) generateError.value = message(error, '变式生成失败，请重试。')
  } finally {
    if (requestScope === scope) generating.value = false
  }
}

async function onAttempt() {
  const item = current.value
  const answer = item ? answers.value[item.id]?.trim() : ''
  if (!item || !answer || submitting.value || generating.value || result.value) return
  const itemId = useMock ? mocks.value.indexOf(item as VariantItem) + 1 : Number(item.id)
  if (!Number.isSafeInteger(itemId) || itemId <= 0) {
    attemptError.value = '题目暂时无法判分，请重选一道变式。'
    return
  }
  const sequence = ++attemptSequence
  const requestScope = scope
  submitting.value = true
  attemptError.value = ''
  try {
    const out = await attemptVariant(itemId, { answer, hintUsed: !!hints.value[item.id] })
    if (sequence !== attemptSequence || requestScope !== scope) return
    results.value[item.id] = out
    if (out.correct) completed.value.add(item.id)
  } catch (error) {
    if (sequence === attemptSequence && requestScope === scope) attemptError.value = message(error, '作答判分失败，请重试。')
  } finally {
    if (sequence === attemptSequence && requestScope === scope) submitting.value = false
  }
}

function appendAnswer(id: string, text: string) {
  if (selectedId.value !== id || submitting.value || results.value[id]) return
  answers.value[id] = [answers.value[id], text].filter(Boolean).join('\n')
}

function askCoach() {
  const item = current.value
  if (!item) return
  const content = `题目：${item.stem}\n我的作答：${answers.value[item.id]?.trim() || '尚未作答'}`
  void coach.openWithContext({ subject: 'math', title: `变式训练 · ${item.label} · ${item.id}`, source: route.fullPath, content },
    questionCoachDraft('请引导我解决这道变式，先给一个可以尝试的步骤。', content))
}

const attemptSummary = computed(() => {
  if (!result.value) return ''
  const parts: string[] = []
  if (result.value.mastery !== null) parts.push(`掌握度 Lv.${result.value.mastery}`)
  const next = result.value.nextReviewAt
  if (next) {
    const date = new Date(next)
    parts.push(`下次复习 ${Number.isNaN(date.getTime()) ? next : date.toLocaleString('zh-CN', { month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' })}`)
  } else {
    parts.push(result.value.correct ? '无需排期复习' : '暂无复习排期')
  }
  return parts.join(' · ')
})
</script>

<template>
  <div class="mx-auto max-w-[960px] space-y-5 pb-7">
    <StudyWorkspaceHeader
      eyebrow="数学 · 变式训练"
      :title="current?.label ?? '变式训练'"
      :description="selectedId ? '先独立推导，卡住再看提示，完成后用最终答案判分。' : '从同源题出发，把学过的方法迁移到新条件。'"
      subject="math"
      artwork="/workspace-art/diagnose.webp"
      :back-to="selectedId ? listPath : '/math/diagnose'"
      :back-label="selectedId ? '返回变式列表' : '回到解题'"
    >
      <button v-if="current && !loading && !loadError" type="button" class="btn-ghost mt-2 min-h-11" @click="askCoach"><Sparkles class="h-4 w-4" />请教这一题</button>
      <button v-else-if="!useMock && sourceItemId !== null" type="button" class="btn-brand mt-2 min-h-11" :disabled="generating || loading" @click="onGenerate">
        {{ generating ? '生成中…' : '生成新变式' }}
      </button>
    </StudyWorkspaceHeader>

    <p v-if="generateError" class="mb-4 text-sm text-danger" role="alert">{{ generateError }}</p>
    <p v-if="generateNote" class="mb-4 text-sm text-success" role="status">{{ generateNote }}</p>
    <Transition name="study-load" mode="out-in">
    <p v-if="loading" class="card p-7 text-sm text-ink-soft" role="status">正在加载变式…</p>
    <div v-else-if="loadError" class="card p-6" role="alert">
      <p class="text-sm text-danger">{{ loadError }}</p>
      <button type="button" class="btn-ghost mt-3 min-h-11" @click="reload"><RefreshCw class="h-4 w-4" />重新加载</button>
    </div>

    <section v-else-if="current" :key="current.id" class="card p-5 sm:p-8" aria-label="变式作答">
      <div class="mb-4 flex flex-wrap gap-x-4 gap-y-2 text-sm text-ink-soft">
        <span v-if="'sourceItemId' in current && current.sourceItemId !== null">来源题目 #{{ current.sourceItemId }}</span>
        <span v-if="'verificationStatus' in current" class="inline-flex items-center gap-1.5"><ShieldCheck class="h-4 w-4" />{{ current.verificationStatus === 'verified' ? '已校验' : '待校验' }}</span>
        <span v-if="completed.has(current.id)" class="inline-flex items-center gap-1.5 text-success"><Check class="h-4 w-4" />已完成</span>
      </div>
      <h2 class="sr-only">题目</h2>
      <p class="mt-3 max-w-[65ch] whitespace-pre-wrap break-words text-lg leading-8 text-ink">{{ current.stem }}</p>
      <div v-if="hints[current.id]" class="mt-5 rounded-xl bg-sand/35 p-4">
        <p class="text-sm font-medium text-ink">解题提示</p>
        <p class="mt-1 whitespace-pre-wrap break-words text-sm leading-7 text-ink-soft">{{ current.hint }}</p>
      </div>
      <button v-else-if="current.hint" type="button" class="btn-ghost mt-3 min-h-11" :disabled="submitting" @click="hints[current.id] = true"><Eye class="h-4 w-4" />看提示</button>

      <form v-if="!result" class="mt-6 space-y-3 border-t border-line pt-5" @submit.prevent="onAttempt">
        <label class="block text-sm font-medium text-ink" for="variant-answer">你的最终答案</label>
        <textarea id="variant-answer" v-model="answers[current.id]" class="input min-h-28 resize-y text-base" rows="3" placeholder="例如 a ≥ 1 或 [1, +∞)" :disabled="submitting" />
        <OcrInput :key="current.id" :disabled="submitting" @recognized="appendAnswer(current.id, $event)" />
        <p class="text-sm leading-6 text-ink-soft">图片识别文字会追加到作答，请校对符号和区间端点。{{ hints[current.id] ? ' 本次提交会记录已使用提示。' : '' }}</p>
        <p v-if="attemptError" class="text-sm text-danger" role="alert">{{ attemptError }}</p>
        <button type="submit" class="btn-brand min-h-11 w-full sm:w-auto" :disabled="submitting || generating || !answers[current.id]?.trim()">{{ submitting ? '判分中…' : '提交作答' }}</button>
      </form>

      <section v-else class="mt-6 space-y-2 border-t border-line pt-5" aria-live="polite">
        <h2 class="font-display text-xl font-medium" :class="result.correct ? 'text-success' : 'text-danger'">{{ result.correct ? '回答正确' : '回答有误' }}</h2>
        <p class="text-sm text-ink-soft">{{ attemptSummary }}</p>
        <p v-if="result.analysis" class="whitespace-pre-wrap break-words text-[15px] leading-7 text-ink">{{ result.analysis }}</p>
        <button v-if="!result.correct" type="button" class="btn-brand min-h-11 w-full sm:w-auto" @click="delete results[selectedId]"><RefreshCw class="h-4 w-4" />再试一次</button>
      </section>
      <div class="mt-5 flex flex-wrap items-center gap-2">
        <RouterLink to="/math/mistakes" class="btn-ghost min-h-11">去错题本</RouterLink>
        <RouterLink v-if="useMock || sourceItemId !== null" to="/math/diagnose" class="btn-ghost min-h-11">回到解题</RouterLink>
      </div>
    </section>

    <section v-else class="space-y-4" aria-label="变式列表">
      <p v-if="selectedId" class="text-sm text-ink-soft" role="status">这道变式不在当前列表，可从下方重新选择。</p>
      <p v-if="useMock" class="max-w-[65ch] text-sm leading-7 text-ink-soft">源题为 f(x) = ln x − ax + 1 的恒成立问题。三道变式分别练习方法迁移、条件转换和逆向思考。</p>
      <p v-else-if="sourceItemId !== null" class="text-sm text-ink-soft">来自解题诊断 · 来源题目 #{{ sourceItemId }}</p>
      <ul v-if="items.length" class="divide-y divide-line border-y border-line">
        <li v-for="item in items" :key="item.id">
          <RouterLink :to="{ ...listPath, query: { ...listPath.query, variant: item.id } }" class="group grid min-h-20 grid-cols-[minmax(0,1fr)_auto] items-center gap-4 rounded-lg px-3 py-4 transition-colors hover:bg-sand/35 sm:px-5">
            <span class="min-w-0">
              <span class="flex flex-wrap items-center gap-3 font-display text-xl text-ink">{{ item.label }}<Check v-if="completed.has(item.id)" class="h-4 w-4 text-success" aria-label="已完成" /></span>
              <span class="mt-1 line-clamp-2 break-words text-sm leading-6 text-ink-soft">{{ useMock ? descriptions[item.id as VariantKind] : item.stem }}</span>
            </span>
            <ArrowRight class="h-4 w-4 text-ink-soft" aria-hidden="true" />
          </RouterLink>
        </li>
      </ul>
      <div v-else class="card p-6 text-sm leading-7 text-ink-soft">
        {{ sourceItemId === null ? '还没有变式题。完成解题诊断后，可用题面生成变式。' : '这道题还没有变式，可用上方「生成新变式」创建。' }}
      </div>
    </section>
    </Transition>
  </div>
</template>
