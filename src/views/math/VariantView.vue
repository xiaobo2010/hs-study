<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import {
  AlertTriangle,
  Check,
  ChevronRight,
  CircleCheck,
  CircleX,
  Eye,
  Lightbulb,
  NotebookPen,
  RefreshCw,
  ShieldCheck,
  Sparkles,
} from 'lucide-vue-next'
import type { VariantItem, VariantKind } from '@/mock/types'
import { ApiError } from '@/api/client'
import {
  attemptVariant,
  fetchVariants,
  fetchMathVariants,
  generateVariant,
  type MathVariant,
  type VariantAttemptResult,
} from '@/api/math'
import { useMock } from '@/lib/mode'
import { PageHeader } from 'xiaobo-ui'

const route = useRoute()
const loading = ref(true)
const loadError = ref<ApiError | null>(null)

const mockVariants = ref<VariantItem[]>([])
const activeKind = ref<VariantKind>('isomorphic')
const hintOpen = ref<VariantKind | null>(null)

const realVariants = ref<MathVariant[]>([])
const activeVariantId = ref<string | null>(null)
const realHintOpen = ref(false)
const generating = ref(false)
const generateError = ref<ApiError | null>(null)

const answerOpen = ref(false)
const answerText = ref('')
const submitting = ref(false)
const attemptError = ref<ApiError | null>(null)
const attemptResult = ref<VariantAttemptResult | null>(null)
const answeredVariantIds = ref(new Set<string>())

const sourceItemId = computed(() => {
  const raw = Array.isArray(route.query.source) ? route.query.source[0] : route.query.source
  const n = typeof raw === 'string' ? Number(raw) : Number.NaN
  return Number.isFinite(n) && n > 0 ? n : null
})

const currentMock = computed(() => mockVariants.value.find((v) => v.id === activeKind.value))
const currentReal = computed(
  () => realVariants.value.find((v) => v.id === activeVariantId.value) ?? null,
)

const kinds: { key: VariantKind; title: string; desc: string }[] = [
  { key: 'isomorphic', title: '同构变式', desc: '换壳不换骨，检验方法迁移' },
  { key: 'condition', title: '条件变式', desc: '条件一换，结论跟着变' },
  { key: 'reverse', title: '逆向变式', desc: '恒成立反过来是存在性' },
]

const descText = useMock
  ? '同源错题的三个方向：同构、条件、逆向，做会一道，通一片。'
  : 'AI 基于拍题诊断的题目生成同源变式，做会一道，通一片。'

function toApiError(error: unknown, code: string, message: string): ApiError {
  return error instanceof ApiError ? error : new ApiError(code, message, 0)
}

function resetAnswerState() {
  answerOpen.value = false
  answerText.value = ''
  attemptError.value = null
  attemptResult.value = null
}

function formatReviewAt(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const now = new Date()
  const pad = (n: number) => String(n).padStart(2, '0')
  const date = `${d.getFullYear() === now.getFullYear() ? '' : `${d.getFullYear()}/`}${d.getMonth() + 1}/${d.getDate()}`
  return `${date} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

const attemptSummary = computed(() => {
  const result = attemptResult.value
  if (!result) return ''
  const parts: string[] = []
  if (result.mastery !== null) parts.push(`掌握度 Lv.${result.mastery}`)
  if (result.nextReviewAt) parts.push(`下次复习 ${formatReviewAt(result.nextReviewAt)}`)
  else parts.push(result.correct ? '无需排期复习' : '暂无复习排期')
  return parts.join(' · ')
})

async function reloadReal() {
  loadError.value = null
  try {
    const items = await fetchMathVariants(sourceItemId.value ?? undefined)
    realVariants.value = items
    if (!items.some((v) => v.id === activeVariantId.value)) {
      activeVariantId.value = items[0]?.id ?? null
    }
    realHintOpen.value = false
    resetAnswerState()
  } catch (error) {
    loadError.value = toApiError(error, 'variants_load_failed', '变式加载失败')
  }
}

onMounted(async () => {
  if (useMock) {
    mockVariants.value = await fetchVariants()
  } else {
    await reloadReal()
  }
  loading.value = false
})

function selectVariant(id: string) {
  activeVariantId.value = id
  realHintOpen.value = false
  resetAnswerState()
}

async function onAttempt() {
  const variant = currentReal.value
  const answer = answerText.value.trim()
  if (variant === null || !answer || submitting.value || generating.value) return
  const itemId = Number(variant.id)
  if (!Number.isInteger(itemId) || itemId <= 0) {
    attemptError.value = new ApiError('variant_id_invalid', '变式题 ID 无法用于作答判分', 0)
    return
  }
  submitting.value = true
  attemptError.value = null
  try {
    const result = await attemptVariant(itemId, {
      answer,
      hintUsed: realHintOpen.value,
    })
    attemptResult.value = result
    answerOpen.value = false
    if (result.correct) answeredVariantIds.value.add(variant.id)
  } catch (error) {
    attemptError.value = toApiError(error, 'variant_attempt_failed', '作答判分失败')
  } finally {
    submitting.value = false
  }
}

function retryAttempt() {
  attemptResult.value = null
  answerOpen.value = true
}

async function onGenerate() {
  if (sourceItemId.value === null || generating.value) return
  generating.value = true
  generateError.value = null
  try {
    await generateVariant(sourceItemId.value)
    await reloadReal()
  } catch (error) {
    generateError.value = toApiError(error, 'variant_generate_failed', '变式生成失败')
  } finally {
    generating.value = false
  }
}
</script>

<template>
  <div>
    <PageHeader
      eyebrow="数学 · 变式训练"
      title="变式训练"
      :desc="descText"
      accent="math"
    />

    <div v-if="loading" class="card p-8 text-center text-sm text-ink-faint">正在加载变式…</div>

    <template v-else-if="useMock">
      <div class="card mb-4 flex items-center gap-3 bg-math/[0.03] p-4">
        <Lightbulb class="h-4 w-4 shrink-0 text-math" />
        <p class="text-[15px] leading-7 text-ink-soft">
          源自错题：f(x) = ln x − ax + 1 的恒成立问题。三道变式分别检验方法迁移、条件转换与逆向思维。
        </p>
      </div>

      <div class="grid gap-2.5 sm:grid-cols-3">
        <button
          v-for="k in kinds"
          :key="k.key"
            class="card p-3.5 text-left transition-colors"
            :class="activeKind === k.key ? 'border-math/40' : 'hover:border-math/25'"
            :aria-pressed="activeKind === k.key"
          @click="activeKind = k.key; hintOpen = null"
        >
          <p class="text-sm font-medium" :class="activeKind === k.key ? 'text-math' : 'text-ink'">{{ k.title }}</p>
          <p class="mt-0.5 text-xs text-ink-faint">{{ k.desc }}</p>
        </button>
      </div>

      <div v-if="currentMock" class="card mt-4 overflow-hidden">
        <div class="h-1 bg-math" />
        <div class="p-5 md:p-6">
          <span class="chip bg-math/[0.06] text-math">{{ currentMock.label }}</span>
          <p class="mt-3 text-[18px] leading-8 text-ink">{{ currentMock.stem }}</p>

          <div v-if="hintOpen === currentMock.id" class="mt-4 rounded-xl border-l-2 border-math bg-math/[0.03] p-3.5">
            <p class="text-xs font-medium text-math">提示</p>
            <p class="mt-1 text-[15px] leading-7 text-ink-soft">{{ currentMock.hint }}</p>
          </div>
          <button v-else class="btn-ghost mt-4" @click="hintOpen = currentMock.id">
            <Eye class="h-4 w-4" />看提示
          </button>

          <div class="mt-5 flex flex-wrap gap-2 border-t border-line pt-4">
            <button class="btn-ink" @click="$router.push('/math/diagnose')">
                回到解题<ChevronRight class="h-4 w-4" />
            </button>
            <button class="btn-ghost" @click="$router.push('/math/mistakes')">
              <NotebookPen class="h-4 w-4" />做对了，去错题本销账
            </button>
          </div>
        </div>
      </div>
    </template>

    <template v-else>
      <div
        v-if="loadError"
        class="card mb-4 rounded-xl border-l-2 border-danger bg-danger/[0.04] p-3.5"
        role="alert"
      >
        <div class="flex items-center gap-1.5">
          <AlertTriangle class="h-4 w-4 text-danger" />
          <p class="text-xs font-medium text-danger">{{ loadError.code }}</p>
        </div>
        <p class="mt-1 text-[15px] leading-7 text-ink-soft">{{ loadError.message }}</p>
        <button type="button" class="btn-ghost mt-3" @click="reloadReal"><RefreshCw class="h-4 w-4" />重新加载</button>
      </div>

      <div v-else class="card mb-4 flex flex-wrap items-center justify-between gap-3 bg-math/[0.03] p-4">
        <div class="flex min-w-0 items-center gap-3">
          <Lightbulb class="h-4 w-4 shrink-0 text-math" />
          <p class="text-[15px] leading-7 text-ink-soft">
            {{ sourceItemId === null ? '全部 AI 变式' : '基于刚才的解题诊断，练习把方法用到新题上。' }}
          </p>
        </div>
        <RouterLink v-if="sourceItemId === null" to="/math/diagnose" class="btn-ghost h-10">
          去解题<ChevronRight class="h-4 w-4" />
        </RouterLink>
        <button
          v-else
          class="btn-ink h-10 shrink-0"
          :disabled="generating || submitting"
          @click="onGenerate"
        >
          <Sparkles class="h-4 w-4" />
          {{ generating ? '生成中…（约几十秒）' : '生成新变式' }}
        </button>
      </div>

      <div
        v-if="generateError"
        class="card mb-4 rounded-xl border-l-2 border-danger bg-danger/[0.04] p-3.5"
      >
        <div class="flex items-center gap-1.5">
          <AlertTriangle class="h-4 w-4 text-danger" />
          <p class="text-xs font-medium text-danger">{{ generateError.code }}</p>
        </div>
        <p class="mt-1 text-[15px] leading-7 text-ink-soft">{{ generateError.message }}</p>
      </div>

      <div v-if="!loadError && realVariants.length === 0" class="card grid place-items-center p-10 text-center">
        <NotebookPen class="h-8 w-8 text-ink-faint/60" />
        <p class="mt-3 text-sm text-ink-soft">{{ sourceItemId === null ? '还没有变式题。先完成一道解题，再用它的题面生成变式。' : '这道题还没有变式，点击上方「生成新变式」试试。' }}</p>
      </div>

      <template v-else-if="!loadError">
        <div class="flex flex-wrap gap-2">
          <button
            v-for="v in realVariants"
            :key="v.id"
            class="chip border"
            :class="activeVariantId === v.id ? 'border-math/40 bg-math/[0.06] text-math' : 'border-line text-ink-faint hover:text-ink'"
            :aria-pressed="activeVariantId === v.id"
            :disabled="submitting || generating"
            @click="selectVariant(v.id)"
          >
            <Check v-if="answeredVariantIds.has(v.id)" class="h-3.5 w-3.5 text-success" />
            {{ v.label }}
          </button>
        </div>

        <div v-if="currentReal" class="card mt-4 overflow-hidden">
          <div class="h-1 bg-math" />
          <div class="p-5 md:p-6">
            <div class="flex flex-wrap items-center gap-2">
              <span class="chip bg-math/[0.06] text-math">{{ currentReal.label }}</span>
              <span v-if="currentReal.verificationStatus === 'verified'" class="chip bg-success/10 text-success">
                <ShieldCheck class="h-3.5 w-3.5" />已校验
              </span>
              <span v-else class="chip border border-line text-ink-faint">待校验</span>
              <span v-if="answeredVariantIds.has(currentReal.id)" class="chip bg-success/10 text-success">
                <Check class="h-3.5 w-3.5" />已完成
              </span>
            </div>
            <p class="mt-3 text-[18px] leading-8 text-ink">{{ currentReal.stem }}</p>

            <div v-if="realHintOpen" class="mt-4 rounded-xl border-l-2 border-math bg-math/[0.03] p-3.5">
              <p class="text-xs font-medium text-math">提示</p>
              <p class="mt-1 text-[15px] leading-7 text-ink-soft">{{ currentReal.hint }}</p>
            </div>
            <button v-else class="btn-ghost mt-4" @click="realHintOpen = true">
              <Eye class="h-4 w-4" />看提示
            </button>

            <div class="mt-5 flex flex-wrap gap-2 border-t border-line pt-4">
              <button
                v-if="!answerOpen && !attemptResult"
                class="btn-ink"
                :disabled="generating"
                @click="answerOpen = true"
              >
                <NotebookPen class="h-4 w-4" />作答判分
              </button>
              <button class="btn-ghost" @click="$router.push('/math/mistakes')">
                <RefreshCw class="h-4 w-4" />去错题本
              </button>
              <RouterLink v-if="sourceItemId !== null" to="/math/diagnose" class="btn-ghost">回到解题</RouterLink>
            </div>

            <form v-if="answerOpen" class="mt-4 rounded-xl border border-line p-3.5" @submit.prevent="onAttempt">
              <label class="label" for="variant-answer">你的作答</label>
              <input
                id="variant-answer"
                v-model="answerText"
                class="input"
                placeholder="输入最终答案，如 a ≥ 1 或 [1, +∞)"
                :disabled="submitting || generating"
              />
              <p v-if="realHintOpen" class="mt-1.5 text-xs text-ink-faint">
                已看过提示，本次提交将标记为「用过提示」。
              </p>
              <div class="mt-2.5 flex flex-wrap gap-2">
                <button
                  type="submit"
                  class="btn-ink"
                  :disabled="submitting || generating || answerText.trim() === ''"
                >
                  <NotebookPen class="h-4 w-4" />{{ submitting ? '判分中…' : '提交作答' }}
                </button>
                <button type="button" class="btn-ghost" :disabled="submitting" @click="answerOpen = false">
                  收起
                </button>
              </div>
            </form>

            <div
              v-if="attemptError"
              class="mt-4 rounded-xl border-l-2 border-danger bg-danger/[0.04] p-3.5"
            >
              <div class="flex items-center gap-1.5">
                <AlertTriangle class="h-4 w-4 text-danger" />
                <p class="text-xs font-medium text-danger">{{ attemptError.code }}</p>
              </div>
              <p class="mt-1 text-[15px] leading-7 text-ink-soft">{{ attemptError.message }}</p>
            </div>

            <div
              v-if="attemptResult"
              class="mt-4 rounded-xl border-l-2 p-3.5"
              :class="attemptResult.correct ? 'border-success bg-success/[0.04]' : 'border-danger bg-danger/[0.04]'"
            >
              <div class="flex flex-wrap items-center gap-1.5">
                <CircleCheck v-if="attemptResult.correct" class="h-4 w-4 text-success" />
                <CircleX v-else class="h-4 w-4 text-danger" />
                <p class="text-xs font-medium" :class="attemptResult.correct ? 'text-success' : 'text-danger'">
                  {{ attemptResult.correct ? '回答正确' : '回答有误' }}
                </p>
                <p class="text-xs text-ink-faint">{{ attemptSummary }}</p>
              </div>
              <p v-if="attemptResult.analysis" class="mt-1 text-[15px] leading-7 text-ink-soft">
                {{ attemptResult.analysis }}
              </p>
              <button v-if="!attemptResult.correct" class="btn-ghost mt-2" @click="retryAttempt">
                <RefreshCw class="h-4 w-4" />再试一次
              </button>
            </div>
          </div>
        </div>
      </template>
    </template>
  </div>
</template>
