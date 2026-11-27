<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { Check, CheckCircle2, Eye, EyeOff, LogIn, RefreshCw, Sparkles, X } from 'lucide-vue-next'
import { Skeleton } from 'xiaobo-ui'
import type { WordItem } from '@/mock/types'
import { fetchWordSession, submitWordAttempt, type WordAttemptResult, type WordAttemptStage } from '@/api/english'
import { isSessionExpired, loginAgain } from '@/api/client'
import SpeakButton from '@/components/audio/SpeakButton.vue'
import { browserTtsSupported } from '@/lib/voice'
import { useMock } from '@/lib/mode'
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'
import { useCoachStore } from '@/stores/coach'

const coach = useCoachStore()
const words = ref<WordItem[]>([])
const loading = ref(true)
const loadError = ref('')
const needLogin = ref(false)
const idx = ref(0)
const stage = ref<'recog' | 'choose' | 'spell' | 'done'>('recog')
const revealed = ref(false)
const choosePick = ref<number | null>(null)
const chooseResult = ref<'correct' | 'wrong' | null>(null)
const spellInput = ref('')
const spellResult = ref<'correct' | 'wrong' | null>(null)
const checkedSpelling = ref('')
const spellAnswerVisible = ref(false)
const spellAnswerHidden = computed(() => stage.value === 'spell' && !spellAnswerVisible.value)
const canShareWord = computed(() => {
  if (stage.value === 'recog') return revealed.value
  if (stage.value === 'choose') return chooseResult.value !== null
  if (stage.value === 'spell') return spellResult.value === 'correct' || spellAnswerVisible.value
  return true
})
const steps = [
  { key: 'recog', label: '认词', hint: '先回忆，再看词义' },
  { key: 'choose', label: '选义', hint: '选出最贴切的意思' },
  { key: 'spell', label: '拼写', hint: '看释义，独立拼写' },
] as const
const stepIndex = computed(() => steps.findIndex((step) => step.key === stage.value))
const previousWord = ref('')
const wordHeading = ref<HTMLElement | null>(null)

// 真实模式作答同步：按 wordId 记录服务端返回的调度状态
const attemptResults = reactive(new Map<string, WordAttemptResult>())
const attemptError = ref('')
const attemptNeedLogin = ref(false)
const attemptStats = reactive({ success: 0, failed: 0, pending: 0 })
let attemptRound = 0
const stageStartedAt = ref(Date.now())
let attemptQueue = Promise.resolve()

const wordSpeakRef = ref<InstanceType<typeof SpeakButton> | null>(null)
const wordSpeakError = ref('')
const exampleSpeakRef = ref<InstanceType<typeof SpeakButton> | null>(null)
const exampleSpeakError = ref('')

async function load() {
  loading.value = true
  loadError.value = ''
  needLogin.value = false
  try {
    words.value = await fetchWordSession()
    resetAll()
  } catch (error) {
    needLogin.value = isSessionExpired(error)
    loadError.value = error instanceof Error ? error.message : '词单加载失败，请稍后重试'
  } finally {
    loading.value = false
  }
}

onMounted(load)

const current = computed(() => words.value[idx.value])

const options = computed(() => {
  const w = words.value
  const n = w.length
  if (!n || !current.value) return []
  const idxs = [idx.value]
  for (let offset = 1; offset < n && idxs.length < 4; offset++) {
    const candidate = (idx.value + offset) % n
    if (!idxs.some((i) => w[i].meaning === w[candidate].meaning)) idxs.push(candidate)
  }
  const rot = idx.value % idxs.length
  const ordered = [...idxs.slice(rot), ...idxs.slice(0, rot)]
  return ordered.map((i) => ({ text: w[i].meaning, correct: i === idx.value }))
})

const newCount = computed(() => words.value.filter((w) => w.isNew).length)
const reviewCount = computed(() => words.value.filter((w) => !w.isNew).length)

function startChoose() {
  if (stage.value !== 'recog') return
  void submitStage('recognize', !revealed.value)
  stage.value = 'choose'
  stageStartedAt.value = Date.now()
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
  if (!current.value || !spellInput.value.trim() || spellResult.value === 'correct') return
  checkedSpelling.value = spellInput.value.trim()
  const ok = checkedSpelling.value.toLowerCase() === current.value.word.toLowerCase()
  spellResult.value = ok ? 'correct' : 'wrong'
  // 拼写步
  void submitStage('spell', ok)
}

// 真实模式：每个作答步产生一次 attempt 调用；失败不阻断练习但必须可见提示
async function submitStage(stageName: WordAttemptStage, correct: boolean) {
  if (useMock || !current.value) return
  const wordId = current.value.id
  const round = attemptRound
  const durationS = Math.max(0, Math.round((Date.now() - stageStartedAt.value) / 1000))
  attemptStats.pending += 1
  attemptQueue = attemptQueue.then(async () => {
    try {
      const result = await submitWordAttempt({ wordId, correct, stage: stageName, durationS })
      if (round !== attemptRound) return
      attemptResults.set(wordId, result)
      attemptStats.success += 1
    } catch (err) {
      if (round !== attemptRound) return
      attemptStats.failed += 1
      attemptNeedLogin.value = isSessionExpired(err)
      attemptError.value = err instanceof Error ? err.message : '复习状态同步失败'
    } finally {
      if (round === attemptRound) attemptStats.pending = Math.max(0, attemptStats.pending - 1)
    }
  })
}

const currentAttempt = computed(() => {
  const id = current.value?.id
  return id ? (attemptResults.get(id) ?? null) : null
})

function attemptHint(r: WordAttemptResult): string {
  const stateLabel = r.state === 'new' ? '新词' : r.state === 'learning' ? '巩固中' : '复习巩固'
  if (!r.dueAt) return `已同步 · ${stateLabel}，复习时间以服务端为准`
  const days = Math.max(1, Math.ceil((new Date(r.dueAt).getTime() - Date.now()) / 86400000))
  return `${stateLabel} · ${days} 天后复习`
}

async function nextWord() {
  previousWord.value = current.value?.word ?? ''
  resetWord()
  if (idx.value >= words.value.length - 1) {
    stage.value = 'done'
  } else {
    idx.value++
    stage.value = 'recog'
    await nextTick()
    wordHeading.value?.focus()
  }
}

function resetAll() {
  attemptRound += 1
  attemptResults.clear()
  attemptStats.success = 0
  attemptStats.failed = 0
  attemptStats.pending = 0
  attemptError.value = ''
  attemptNeedLogin.value = false
  idx.value = 0
  stage.value = 'recog'
  previousWord.value = ''
  resetWord()
}

function resetWord() {
  stageStartedAt.value = Date.now()
  revealed.value = false
  choosePick.value = null
  chooseResult.value = null
  spellInput.value = ''
  spellResult.value = null
  checkedSpelling.value = ''
  spellAnswerVisible.value = false
  wordSpeakError.value = ''
  exampleSpeakError.value = ''
}

function askCoach() {
  const word = canShareWord.value ? current.value : undefined
  const prompt = word
    ? `我正在记单词 ${word.word}。\n词义：${word.meaning}\n${word.example ? `例句：${word.example}\n` : ''}${word.collocation ? `搭配：${word.collocation}\n` : ''}请用词根、联想或一个简短情境帮我记住这个词，并让我用它造句。词源拿不准时请省略。`
    : '我正在练习回忆词义和拼写。请给我一个可以立刻试的记忆方法。'
  void coach.openWithContext({
    subject: 'english',
    title: word ? `单词助记 · ${word.word}` : '单词记忆方法',
    source: word ? `/english/words#${word.id}` : '/english/words',
  }, prompt)
}

const maskedExample = computed(() => {
  if (!current.value) return ''
  const escaped = current.value.word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  return current.value.example.replace(new RegExp(escaped, 'ig'), '______')
})

// 完成页复习文案：mock 保留原演示文案；真实模式按服务端成功同步结果计算
const doneSummary = computed(() => {
  if (useMock) return '这批词将在 2 天后进入下一轮复习。'
  const { success, failed, pending } = attemptStats
  if (pending > 0) return `还有 ${pending} 次作答正在同步，完成后显示复习安排。`
  if (failed > 0 && success === 0) {
    return `本次 ${failed} 次作答均未同步，未记录复习安排；可稍后重试。`
  }
  if (failed > 0) {
    return `已同步 ${success} 次作答，${failed} 次失败未记录；复习时间仅按成功同步的作答计算。`
  }
  if (success === 0) return '本次没有可同步的作答，未记录复习安排。'
  const dueList = [...attemptResults.values()]
    .map((r) => (r.dueAt ? new Date(r.dueAt).getTime() : null))
    .filter((t): t is number => t !== null)
  if (!dueList.length) return `已同步 ${success} 次作答，复习时间以服务端为准。`
  const days = Math.max(1, Math.ceil((Math.min(...dueList) - Date.now()) / 86400000))
  return `已同步 ${success} 次作答；最近的词 ${days} 天后复习。`
})
</script>

<template>
  <div class="mx-auto max-w-5xl space-y-4">
    <StudyWorkspaceHeader
      eyebrow="英语 · 背单词"
      title="背单词"
      description="先认词，再选义，最后试着拼出来。"
      subject="english"
      back-to="/"
      back-label="返回今日学习"
    >
      <button class="btn-ghost mt-3 min-h-11" @click="askCoach"><Sparkles class="h-4 w-4" aria-hidden="true" />{{ canShareWord && current ? 'AI 助记' : 'AI 记忆方法' }}</button>
    </StudyWorkspaceHeader>

    <div v-if="loading" class="card overflow-hidden">
      <div class="skeleton h-44 w-full" />
      <div class="space-y-3 p-5">
        <Skeleton variant="text" :lines="3" />
      </div>
    </div>

    <div v-else-if="loadError" class="card p-6">
      <h2 class="font-display text-xl font-medium text-ink">词单暂时没有加载成功</h2>
      <p class="mt-2 text-sm leading-6 text-danger" role="alert">{{ loadError }}</p>
      <button class="btn-ink mt-4" @click="load"><RefreshCw class="h-4 w-4" aria-hidden="true" />重新加载</button>
      <button v-if="needLogin" class="btn-ghost mt-2" type="button" @click="loginAgain">
        <LogIn class="h-4 w-4" aria-hidden="true" />重新登录
      </button>
    </div>

    <div v-else-if="!words.length" class="card p-8 text-center">
      <CheckCircle2 class="mx-auto h-9 w-9 text-english" aria-hidden="true" />
      <h2 class="mt-4 font-display text-2xl font-medium text-ink">暂时没有待练单词</h2>
      <p class="mt-2 text-sm leading-6 text-ink-soft">暂无新词或到期复习，稍后再来，或请 AI 梳理记忆方法。</p>
      <button class="btn-ghost mt-5" @click="load"><RefreshCw class="h-4 w-4" aria-hidden="true" />刷新词单</button>
    </div>

    <template v-else>
      <div class="mx-auto flex max-w-3xl flex-wrap items-center gap-2 text-xs">
        <span class="chip bg-english/[0.06] text-english">新词 {{ newCount }}</span>
        <span class="chip bg-warn/10 text-warn">到期复习 {{ reviewCount }}</span>
        <span class="ml-auto tabular-nums text-ink-faint">进度 {{ stage === 'done' ? words.length : idx + 1 }} / {{ words.length }}</span>
      </div>
      <div
        class="mx-auto h-1 max-w-3xl overflow-hidden rounded-full bg-ink/[0.06]"
        role="progressbar"
        aria-label="词单进度"
        :aria-valuenow="stage === 'done' ? words.length : idx"
        :aria-valuemax="words.length"
      >
        <div
          class="h-full rounded-full bg-english"
          :style="{ width: `${((stage === 'done' ? words.length : idx) / words.length) * 100}%` }"
        />
      </div>

      <p
        v-if="attemptError"
        class="mx-auto max-w-3xl rounded-xl border border-danger/25 bg-surface p-3 text-[13px] text-danger"
        aria-live="polite"
      >
        复习状态同步失败（{{ attemptStats.failed }} 次）：{{ attemptError }}
        <button
          v-if="attemptNeedLogin"
          type="button"
          class="ml-2 inline-flex min-h-8 items-center gap-1 underline underline-offset-2"
          @click="loginAgain"
        >
          <LogIn class="h-3.5 w-3.5" aria-hidden="true" />重新登录
        </button>
      </p>

      <div v-if="stage === 'done'" class="card mx-auto max-w-3xl p-8 text-center">
        <CheckCircle2 class="mx-auto h-10 w-10 text-success" />
        <p class="mt-3 font-display text-xl font-medium text-ink">今日词单完成</p>
        <p class="mt-1.5 text-[15px] text-ink-faint">
          新学 {{ newCount }} 词 · 复习 {{ reviewCount }} 词。{{ doneSummary }}
        </p>
        <button class="btn-ink mt-5" @click="resetAll"><RefreshCw class="h-4 w-4" />再练这组</button>
      </div>

      <div v-else-if="current" class="mx-auto max-w-3xl space-y-4">
        <p v-if="previousWord && stage === 'recog'" class="text-sm leading-6 text-ink-soft" role="status">已完成 {{ previousWord }}，现在开始第 {{ idx + 1 }} 个词。</p>
        <ol class="grid grid-cols-3 border-y border-line py-4" aria-label="当前单词练习步骤">
          <li v-for="(step, i) in steps" :key="step.key" class="flex min-w-0 items-start gap-2 px-2 sm:px-4" :aria-current="stage === step.key ? 'step' : undefined">
            <span class="flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs tabular-nums" :class="i <= stepIndex ? 'bg-ink text-surface' : 'bg-ink/[0.05] text-ink-faint'">
              <Check v-if="i < stepIndex" class="h-3.5 w-3.5" aria-hidden="true" /><template v-else>{{ i + 1 }}</template>
            </span>
            <div class="min-w-0"><p class="text-sm font-medium" :class="stage === step.key ? 'text-ink' : 'text-ink-faint'">{{ step.label }}</p><p class="mt-1 hidden text-xs leading-5 text-ink-faint sm:block">{{ step.hint }}</p></div>
          </li>
        </ol>
        <div class="card overflow-hidden">
          <div class="relative overflow-hidden border-b border-line bg-ink/[0.02] px-5 pb-8 pt-16 text-center md:pb-10">
            <span
              class="absolute left-4 top-4 chip"
              :class="current.isNew ? 'bg-english/[0.06] text-english' : 'bg-warn/10 text-warn'"
            >
              {{ current.isNew ? '新词' : '到期复习' }}
            </span>
            <SpeakButton
              :key="current.id"
              ref="wordSpeakRef"
              class="absolute right-4 top-4"
              :text="current.word"
              label="朗读单词"
              @error="(message: string) => (wordSpeakError = message)"
            />
            <h2 ref="wordHeading" class="scroll-mt-20 break-words font-display text-[clamp(2rem,7vw,3.5rem)] font-medium leading-tight tracking-[-0.02em] text-ink" tabindex="-1">
              <span
                id="word-spelling-answer"
                lang="en"
                :class="{ 'inline-block select-none blur-xl': spellAnswerHidden }"
                :aria-hidden="spellAnswerHidden"
              >{{ current.word }}</span>
            </h2>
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
                <p class="min-w-0 flex-1 break-words text-[15px] leading-7 text-ink-soft" lang="en">{{ current.example }}</p>
                <SpeakButton
                  :key="current.id"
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
            <div class="mt-4 flex flex-wrap justify-center gap-2">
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
                :disabled="chooseResult !== null"
                @click="pickOption(i)"
              >
                <span class="min-w-0 break-words">{{ o.text }}</span>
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
            <div v-if="chooseResult" class="mt-4 flex flex-wrap items-center justify-between gap-3">
              <p
                class="flex items-center gap-1.5 text-[15px]"
                :class="chooseResult === 'correct' ? 'text-success' : 'text-danger'"
                aria-live="polite"
              >
                <Check v-if="chooseResult === 'correct'" class="h-4 w-4" aria-hidden="true" />
                <X v-else class="h-4 w-4" aria-hidden="true" />
                {{ chooseResult === 'correct' ? '词义选对了，接下来试试拼写。' : '正确词义已标出，记住后再试试拼写。' }}
              </p>
              <button class="btn-ink shrink-0" @click="enterSpell">进入拼写</button>
            </div>
          </div>

          <div v-else-if="stage === 'spell'" class="p-5">
            <p class="text-[17px] font-medium text-ink">{{ current.meaning }}</p>
            <p class="mt-2 text-[16px] leading-8 text-ink-soft">{{ maskedExample }}</p>
            <p class="mt-1 text-[15px] text-ink-faint">{{ current.exampleZh }}</p>
            <label for="word-spelling" class="label mt-4">我的拼写</label>
            <div class="flex gap-2">
              <input
                id="word-spelling"
                v-model="spellInput"
                class="input min-w-0 flex-1"
                lang="en"
                autocomplete="off"
                autocapitalize="off"
                :spellcheck="false"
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
              <div v-else class="rounded-xl bg-danger/[0.04] p-3">
                <p class="flex items-center gap-1.5 text-[15px] text-danger">
                  <X class="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span class="min-w-0 break-words">拼写有误：{{ checkedSpelling }}<template v-if="spellAnswerVisible"> → 正确为 {{ current.word }}</template></span>
                </p>
              </div>
              <p v-if="!useMock && currentAttempt" class="mt-1.5 text-[13px] text-ink-faint">
                {{ attemptHint(currentAttempt) }}
              </p>
              <div class="mt-4 flex flex-wrap gap-2">
                <button class="btn-ink" @click="nextWord">
                  {{ idx >= words.length - 1 ? '完成今日词单' : '下一个词' }}
                </button>
                <button v-if="canShareWord" class="btn-ghost" @click="askCoach"><Sparkles class="h-4 w-4" aria-hidden="true" />请 AI 帮我记住</button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>
