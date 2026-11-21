<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { Check, CheckCircle2, Eye, EyeOff, RefreshCw, X } from 'lucide-vue-next'
import { PageHeader, Skeleton } from 'xiaobo-ui'
import type { WordItem } from '@/mock/types'
import { fetchWordSession, submitWordAttempt, type WordAttemptResult, type WordAttemptStage } from '@/api/english'
import SpeakButton from '@/components/audio/SpeakButton.vue'
import { browserTtsSupported } from '@/lib/voice'
import { useMock } from '@/lib/mode'

const words = ref<WordItem[]>([])
const loading = ref(true)
const idx = ref(0)
const stage = ref<'recog' | 'choose' | 'spell' | 'done'>('recog')
const revealed = ref(false)
const choosePick = ref<number | null>(null)
const chooseResult = ref<'correct' | 'wrong' | null>(null)
const spellInput = ref('')
const spellResult = ref<'correct' | 'wrong' | null>(null)
const spellAnswerVisible = ref(false)
const spellAnswerHidden = computed(() => stage.value === 'spell' && !spellAnswerVisible.value)

// 真实模式作答同步：按 wordId 记录服务端返回的调度状态
const attemptResults = reactive(new Map<string, WordAttemptResult>())
const attemptError = ref('')
const stageStartedAt = ref(Date.now())

const wordSpeakRef = ref<InstanceType<typeof SpeakButton> | null>(null)
const wordSpeakError = ref('')
const exampleSpeakRef = ref<InstanceType<typeof SpeakButton> | null>(null)
const exampleSpeakError = ref('')

onMounted(async () => {
  words.value = await fetchWordSession()
  loading.value = false
})

const current = computed(() => words.value[idx.value])

const options = computed(() => {
  const w = words.value
  const n = w.length
  if (!n || !current.value) return []
  const idxs = [idx.value, (idx.value + 2) % n, (idx.value + 4) % n, (idx.value + 6) % n]
  const rot = idx.value % 4
  const ordered = [...idxs.slice(rot), ...idxs.slice(0, rot)]
  return ordered.map((i) => ({ text: w[i].meaning, correct: i === idx.value }))
})

const newCount = computed(() => words.value.filter((w) => w.isNew).length)
const reviewCount = computed(() => words.value.filter((w) => !w.isNew).length)

function startChoose() {
  stage.value = 'choose'
  stageStartedAt.value = Date.now()
  void submitStage('recognize', !revealed.value)
}

function pickOption(i: number) {
  if (chooseResult.value) return
  choosePick.value = i
  const correct = options.value[i].correct
  chooseResult.value = correct ? 'correct' : 'wrong'
  // 词义选择步
  void submitStage('recall', correct)
}

function enterSpell() {
  stage.value = 'spell'
  stageStartedAt.value = Date.now()
}

function checkSpell() {
  if (!current.value) return
  const ok = spellInput.value.trim().toLowerCase() === current.value.word.toLowerCase()
  spellResult.value = ok ? 'correct' : 'wrong'
  // 拼写步
  void submitStage('spell', ok)
}

// 真实模式：每个作答步产生一次 attempt 调用；失败不阻断练习但必须可见提示
async function submitStage(stageName: WordAttemptStage, correct: boolean) {
  if (useMock || !current.value) return
  const wordId = current.value.id
  const durationS = Math.max(0, Math.round((Date.now() - stageStartedAt.value) / 1000))
  try {
    const result = await submitWordAttempt({ wordId, correct, stage: stageName, durationS })
    attemptResults.set(wordId, result)
    attemptError.value = ''
  } catch (err) {
    attemptError.value = err instanceof Error ? err.message : '复习状态同步失败'
  }
}

const currentAttempt = computed(() => {
  const id = current.value?.id
  return id ? (attemptResults.get(id) ?? null) : null
})

function attemptHint(r: WordAttemptResult): string {
  const stateLabel = r.state === 'new' ? '新词' : r.state === 'learning' ? '巩固中' : '复习巩固'
  if (!r.dueAt) return `已记录作答 · ${stateLabel}，复习时间以服务端调度为准`
  const days = Math.max(1, Math.ceil((new Date(r.dueAt).getTime() - Date.now()) / 86400000))
  return `${stateLabel} · ${days} 天后复习`
}

function nextWord() {
  revealed.value = false
  choosePick.value = null
  chooseResult.value = null
  spellInput.value = ''
  spellResult.value = null
  spellAnswerVisible.value = false
  stageStartedAt.value = Date.now()
  if (idx.value >= words.value.length - 1) {
    stage.value = 'done'
  } else {
    idx.value++
    stage.value = 'recog'
  }
}

function resetAll() {
  idx.value = 0
  stage.value = 'recog'
  nextResetOnly()
}

function nextResetOnly() {
  revealed.value = false
  choosePick.value = null
  chooseResult.value = null
  spellInput.value = ''
  spellResult.value = null
  spellAnswerVisible.value = false
}

const maskedExample = computed(() => {
  if (!current.value) return ''
  return current.value.example.replace(new RegExp(current.value.word, 'ig'), '______')
})

// 完成页复习文案：mock 保留原演示文案；真实模式由服务端 dueAt 计算
const doneSummary = computed(() => {
  if (useMock) return '这批词将在 2 天后进入下一轮复习。'
  const dueList = [...attemptResults.values()]
    .map((r) => (r.dueAt ? new Date(r.dueAt).getTime() : null))
    .filter((t): t is number => t !== null)
  if (!dueList.length) return '作答已记录，复习安排以服务端调度为准。'
  const days = Math.max(1, Math.ceil((Math.min(...dueList) - Date.now()) / 86400000))
  return `按记忆曲线分别调度，最近的词 ${days} 天后到期复习。`
})
</script>

<template>
  <div>
    <PageHeader
      eyebrow="英语 · 背单词"
      title="背单词"
      desc="今日新词与到期复习混编，识别、选择、拼写三步记牢一个词。"
      accent="english"
    />

    <div v-if="loading" class="card overflow-hidden">
      <div class="skeleton h-44 w-full" />
      <div class="space-y-3 p-5">
        <Skeleton variant="text" :lines="3" />
      </div>
    </div>

    <template v-else>
      <div class="mb-4 flex flex-wrap items-center gap-2 text-xs">
        <span class="chip bg-english/[0.06] text-english">新词 {{ newCount }}</span>
        <span class="chip bg-warn/10 text-warn">到期复习 {{ reviewCount }}</span>
        <span class="ml-auto tabular-nums text-ink-faint">进度 {{ stage === 'done' ? words.length : idx + 1 }} / {{ words.length }}</span>
      </div>
      <div
        class="mb-4 h-1 overflow-hidden rounded-full bg-ink/[0.06]"
        role="progressbar"
        aria-label="词单进度"
        :aria-valuenow="stage === 'done' ? words.length : idx + 1"
        :aria-valuemax="words.length"
      >
        <div
          class="h-full rounded-full bg-english transition-all"
          :style="{ width: `${((stage === 'done' ? words.length : idx) / words.length) * 100}%` }"
        />
      </div>

      <p
        v-if="attemptError"
        class="card border-l-2 border-danger p-3 text-[13px] text-danger"
        aria-live="polite"
      >复习状态同步失败：{{ attemptError }}</p>

      <div v-if="stage === 'done'" class="card p-8 text-center">
        <CheckCircle2 class="mx-auto h-10 w-10 text-success" />
        <p class="mt-3 font-display text-xl font-medium text-ink">今日词单完成</p>
        <p class="mt-1.5 text-[15px] text-ink-faint">
          新学 {{ newCount }} 词 · 复习 {{ reviewCount }} 词。{{ doneSummary }}
        </p>
        <button class="btn-ink mt-5" @click="resetAll"><RefreshCw class="h-4 w-4" />再来一组</button>
      </div>

      <div v-else-if="current" class="space-y-4">
        <div class="card overflow-hidden">
          <div class="h-1 bg-english" />
          <div class="relative overflow-hidden border-b border-line bg-ink/[0.02] px-6 py-8 text-center md:py-10">
            <span
              v-if="!spellAnswerHidden"
              class="pointer-events-none absolute -bottom-3 right-4 select-none font-display text-8xl leading-none text-ink/[0.04]"
              aria-hidden="true"
            >{{ current.word.charAt(0) }}</span>
            <span
              class="absolute left-4 top-4 chip"
              :class="current.isNew ? 'bg-english/[0.06] text-english' : 'bg-warn/10 text-warn'"
            >
              {{ current.isNew ? '新词' : '到期复习' }}
            </span>
            <SpeakButton
              ref="wordSpeakRef"
              class="absolute right-4 top-4"
              :text="current.word"
              label="朗读单词"
              @error="(message: string) => (wordSpeakError = message)"
            />
            <p class="font-display text-[40px] font-medium tracking-wide text-ink">
              <span
                id="word-spelling-answer"
                lang="en"
                :class="{ 'inline-block select-none blur-xl': spellAnswerHidden }"
                :aria-hidden="spellAnswerHidden"
              >{{ current.word }}</span>
            </p>
            <p class="mt-2 text-base text-ink-soft">{{ current.phonetic }} <span class="text-ink-faint">· {{ current.pos }}</span></p>
            <button
              v-if="stage === 'spell'"
              type="button"
              class="btn-ghost mt-3 min-h-11"
              :aria-pressed="spellAnswerVisible"
              aria-controls="word-spelling-answer"
              @click="spellAnswerVisible = !spellAnswerVisible"
            >
              <EyeOff v-if="spellAnswerVisible" class="h-4 w-4" aria-hidden="true" />
              <Eye v-else class="h-4 w-4" aria-hidden="true" />
              {{ spellAnswerVisible ? '隐藏答案' : '显示答案' }}
            </button>
            <p
              v-if="wordSpeakError"
              class="mt-2 text-2xs text-danger"
              aria-live="polite"
            >
              {{ wordSpeakError }}
              <button
                v-if="!useMock && browserTtsSupported"
                type="button"
                class="ml-1 underline underline-offset-2 hover:text-danger/80"
                @click="wordSpeakRef?.speakBrowser()"
              >改用浏览器朗读</button>
            </p>
          </div>

          <div v-if="stage === 'recog'" class="p-5 text-center">
            <p class="text-[15px] text-ink-faint">先在心里回忆词义，再选择下一步</p>
            <div v-if="revealed" class="mt-4 space-y-2 rounded-xl bg-ink/[0.02] p-4 text-left">
              <p class="text-[17px] font-medium text-ink">{{ current.meaning }}</p>
              <div v-if="current.example" class="flex items-start gap-1.5">
                <p class="min-w-0 flex-1 text-[15px] leading-7 text-ink-soft">{{ current.example }}</p>
                <SpeakButton
                  ref="exampleSpeakRef"
                  :text="current.example"
                  label="朗读例句"
                  @error="(message: string) => (exampleSpeakError = message)"
                />
              </div>
              <p
                v-if="exampleSpeakError"
                class="text-2xs text-danger"
                aria-live="polite"
              >
                {{ exampleSpeakError }}
                <button
                  v-if="!useMock && browserTtsSupported"
                  type="button"
                  class="ml-1 underline underline-offset-2 hover:text-danger/80"
                  @click="exampleSpeakRef?.speakBrowser()"
                >改用浏览器朗读</button>
              </p>
              <p class="text-[15px] text-ink-faint">{{ current.exampleZh }}</p>
              <p class="text-[15px] text-english">{{ current.collocation }}</p>
            </div>
            <div class="mt-4 flex justify-center gap-2">
              <button v-if="!revealed" class="btn-ghost" @click="revealed = true"><Eye class="h-4 w-4" />不认识，看词义</button>
              <button class="btn-ink" @click="startChoose">进入词义选择</button>
            </div>
          </div>

          <div v-else-if="stage === 'choose'" class="p-5">
            <p class="text-center text-[15px] text-ink-faint">选出「{{ current.word }}」的核心词义</p>
            <div class="mt-4 grid gap-2">
              <button
                v-for="(o, i) in options"
                :key="i"
                class="flex items-center justify-between gap-2 rounded-xl border px-4 py-3 text-left text-sm transition-colors"
                :class="
                  choosePick === i
                    ? o.correct
                      ? 'border-success/50 bg-success/[0.06] text-success'
                      : 'border-danger/50 bg-danger/[0.06] text-danger'
                    : o.correct && chooseResult
                      ? 'border-success/50 bg-success/[0.06] text-success'
                      : 'border-line text-ink-soft hover:border-english/30 hover:text-ink'
                "
                :aria-disabled="chooseResult !== null"
                @click="pickOption(i)"
              >
                <span>{{ o.text }}</span>
                <Check
                  v-if="chooseResult && o.correct"
                  class="h-4 w-4 shrink-0 text-success"
                  aria-hidden="true"
                />
                <X
                  v-else-if="chooseResult && choosePick === i && !o.correct"
                  class="h-4 w-4 shrink-0 text-danger"
                  aria-hidden="true"
                />
              </button>
            </div>
            <div v-if="chooseResult" class="mt-4 flex items-center justify-between gap-2">
              <p
                class="flex items-center gap-1.5 text-[15px]"
                :class="chooseResult === 'correct' ? 'text-success' : 'text-danger'"
                aria-live="polite"
              >
                <Check v-if="chooseResult === 'correct'" class="h-4 w-4" aria-hidden="true" />
                <X v-else class="h-4 w-4" aria-hidden="true" />
                {{ chooseResult === 'correct' ? '对了。去拼写把它焊牢。' : '不对，正确词义已标出，去拼写巩固。' }}
              </p>
              <button class="btn-ink shrink-0" @click="enterSpell">进入拼写</button>
            </div>
          </div>

          <div v-else-if="stage === 'spell'" class="p-5">
            <p class="text-[17px] font-medium text-ink">{{ current.meaning }}</p>
            <p class="mt-2 text-[16px] leading-8 text-ink-soft">{{ maskedExample }}</p>
            <p class="mt-1 text-[15px] text-ink-faint">{{ current.exampleZh }}</p>
            <div class="mt-4 flex gap-2">
              <input
                v-model="spellInput"
                class="input flex-1"
                placeholder="拼写出这个单词…"
                :disabled="spellResult === 'correct'"
                aria-label="拼写输入框"
                @keydown.enter="checkSpell"
              />
              <button
                v-if="spellResult !== 'correct'"
                class="btn-ink"
                :disabled="!spellInput.trim()"
                @click="checkSpell"
              >检查</button>
            </div>
            <div v-if="spellResult" class="mt-3" aria-live="polite">
              <p v-if="spellResult === 'correct'" class="flex items-center gap-1.5 text-[15px] font-medium text-success">
                <Check class="h-4 w-4" aria-hidden="true" />
                <span>拼写正确<template v-if="spellAnswerVisible"> · {{ current.word }} {{ current.phonetic }} · {{ current.collocation }}</template></span>
              </p>
              <div v-else class="rounded-xl border-l-2 border-danger bg-danger/[0.04] p-3">
                <p class="flex items-center gap-1.5 text-[15px] text-danger">
                  <X class="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>拼写有误：{{ spellInput }}<template v-if="spellAnswerVisible"> → 正确为 {{ current.word }}</template></span>
                </p>
              </div>
              <p v-if="!useMock && currentAttempt" class="mt-1.5 text-[13px] text-ink-faint">
                {{ attemptHint(currentAttempt) }}
              </p>
              <button class="btn-ink mt-3" @click="nextWord">
                {{ idx >= words.length - 1 ? '完成今日词单' : '下一个词' }}
              </button>
            </div>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
