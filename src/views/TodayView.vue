<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { CalendarDays, Camera, CheckCircle2, ChevronRight, Circle, Library, ScrollText } from 'lucide-vue-next'
import type { TodayTask, SubjectKey } from '@/mock/types'
import { fetchTodayBundle, peekTodayBundle } from '@/api/today'
import { useStudyStore } from '@/stores/study'
import { useMock } from '@/lib/mode'
import { PageHeader, ProgressRing, subjectSoft, subjectText } from 'xiaobo-ui'
import StudyCalendar from '@/components/StudyCalendar.vue'

const router = useRouter()
const study = useStudyStore()

const cachedBundle = peekTodayBundle()
const tasks = ref<TodayTask[]>(cachedBundle?.tasks ?? [])
const calendarKey = ref(0)
const loading = ref(!cachedBundle)
const now = ref(cachedBundle ? new Date(cachedBundle.generatedAt) : new Date())
const completing = ref(false)
const completeError = ref('')
const loadError = ref('')

async function applyBundle(force = false) {
  const bundle = await fetchTodayBundle({ force })
  tasks.value = bundle.tasks
  study.setStreak(bundle.streak)
  now.value = new Date(bundle.generatedAt)
}

async function loadToday() {
  loading.value = !peekTodayBundle()
  loadError.value = ''
  try {
    await applyBundle()
  } catch (err) {
    if (!(err instanceof Error && err.name === 'AbortError')) {
      loadError.value = err instanceof Error ? err.message : '今日任务加载失败'
    }
  } finally {
    loading.value = false
  }
}

onMounted(() => void loadToday())

// 真实模式完成任务后服务端重拉 bundle，完成任务会从 pending 列表消失，用会话内完成数补回
const doneGone = computed(() =>
  study.completed.filter((id) => !tasks.value.some((t) => t.id === id)).length,
)

function isTaskDone(task: TodayTask) {
  if (task.subject === 'english') return task.count > 0 && task.doneCount >= task.count
  return study.isDone(task.id)
}

const doneCount = computed(
  () => tasks.value.filter(isTaskDone).length + doneGone.value,
)

const totalTasks = computed(() => tasks.value.length + doneGone.value)

const dateLabel = computed(() => `${now.value.getMonth() + 1} 月 ${now.value.getDate()} 日`)

async function onToggleTask(t: TodayTask) {
  if (completing.value) return
  if (!useMock && t.subject === 'english') {
    if (!isTaskDone(t)) await router.push(t.route)
    return
  }
  completing.value = true
  completeError.value = ''
  try {
    await study.toggleTask(t.id)
    // 真实模式由服务端驱动：完成后重拉 bundle 更新任务/连续天数
    if (!useMock) await applyBundle(true)
    calendarKey.value++
  } catch (err) {
    completeError.value = err instanceof Error ? err.message : '任务完成状态同步失败'
  } finally {
    completing.value = false
  }
}

const greeting = computed(() => {
  const h = new Date().getHours()
  if (h < 6) return '夜深了'
  if (h < 12) return '早上好'
  if (h < 18) return '下午好'
  return '晚上好'
})

const quickEntries = [
  { title: '数学每日一题', desc: '从题库抽一题，随时检验答案', icon: CalendarDays, to: '/math/daily', key: 'math' as SubjectKey },
  { title: '拍题诊断', desc: '拍下不会的题，分层讲解', icon: Camera, to: '/math/diagnose', key: 'math' as SubjectKey },
  { title: '背单词', desc: '识别 · 选择 · 拼写三步走', icon: Library, to: '/english/words', key: 'english' as SubjectKey },
  { title: '默写训练', desc: '逐字对比，标出错字漏字', icon: ScrollText, to: '/chinese/dictation', key: 'chinese' as SubjectKey },
]
</script>

<template>
  <div>
    <PageHeader
      :eyebrow="`今日学习 · ${dateLabel}`"
      :title="`${greeting}，今天也拾级而上`"
      :desc="`诊断、训练、反馈、复习。不赶进度，把今天的 ${totalTasks} 项任务逐项弄懂。`"
      accent="brand"
    />

    <div v-if="loading" class="card p-8 text-center text-sm text-ink-faint">正在加载今日任务…</div>
    <p v-else-if="loadError" class="card p-4 text-sm text-danger" aria-live="polite">今日任务加载失败：{{ loadError }} <button class="btn-soft h-8 px-3" @click="loadToday">重试</button></p>

    <div v-else class="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_280px]">
      <div class="min-w-0">
        <section aria-labelledby="today-tasks-title">
          <div class="mb-4 flex items-end justify-between gap-4">
            <div>
              <p class="text-[13px] leading-5 text-ink-faint">学习清单</p>
              <h2 id="today-tasks-title" class="mt-1 font-display text-xl font-medium text-ink">一项一项，向上走</h2>
            </div>
            <p class="shrink-0 text-[13px] tabular-nums text-ink-faint">{{ doneCount }} / {{ totalTasks }} 已完成</p>
          </div>

          <div class="card overflow-hidden">
            <div
              v-for="t in tasks"
              :key="t.id"
              class="group flex items-center gap-2 border-b border-line p-3 last:border-b-0 sm:gap-3 sm:p-4"
            >
              <button
                class="flex min-w-0 flex-1 items-center gap-3 rounded-lg py-1 text-left sm:gap-4"
                @click="router.push(t.route)"
              >
                <span class="grid h-11 w-11 shrink-0 place-items-center rounded-xl" :class="subjectSoft[t.subject]">
                  <component :is="t.subject === 'math' ? Camera : t.subject === 'english' ? Library : ScrollText" class="h-5 w-5" :class="subjectText[t.subject]" :stroke-width="1.7" />
                </span>
                <span class="min-w-0 flex-1">
                  <span class="flex items-center gap-2">
                    <span class="truncate text-[17px] font-medium text-ink">{{ t.title }}</span>
                    <span v-if="t.count > 1" class="chip h-6 shrink-0 bg-sand/70 px-2 text-[13px] text-ink-soft">
                      {{ isTaskDone(t) ? t.count : t.doneCount }}/{{ t.count }}
                    </span>
                  </span>
                  <span class="mt-1 block truncate text-[14px] leading-6 text-ink-faint">{{ t.detail }}</span>
                </span>
              </button>
              <button
                class="grid h-11 w-11 shrink-0 place-items-center rounded-lg transition-colors hover:bg-sand/60"
                :aria-label="t.subject === 'english' && !useMock ? '去完成单词复习' : useMock && isTaskDone(t) ? '标记未完成' : '标记完成'"
                :disabled="completing"
                @click="onToggleTask(t)"
              >
                <CheckCircle2 v-if="isTaskDone(t)" class="h-6 w-6 text-success" />
                <Circle v-else class="h-6 w-6 text-ink-faint/50 transition-colors group-hover:text-ink-faint" />
              </button>
              <ChevronRight class="hidden h-4 w-4 shrink-0 text-ink-faint/60 sm:block" />
            </div>
            <p v-if="!tasks.length" class="px-6 py-10 text-center text-sm text-ink-faint">今天的清单已清空，可以从容复习，也可以早点休息。</p>
          </div>

          <p
            v-if="completeError"
            class="mt-3 rounded-xl border border-danger/20 bg-danger/[0.04] p-3 text-[13px] text-danger"
            aria-live="polite"
          >任务完成状态同步失败：{{ completeError }}</p>
        </section>

        <section class="mt-9" aria-labelledby="quick-entries-title">
          <h2 id="quick-entries-title" class="font-display text-xl font-medium text-ink">想换个节奏</h2>
          <p class="mt-1 text-[14px] text-ink-faint">从一道题、一个词或一段课文开始。</p>
          <div class="mt-4 grid gap-3 sm:grid-cols-3">
            <button
              v-for="q in quickEntries"
              :key="q.title"
              class="rounded-xl border border-line bg-surface p-4 text-left transition-shadow hover:shadow-pop"
              @click="router.push(q.to)"
            >
              <component :is="q.icon" class="h-5 w-5" :class="subjectText[q.key]" :stroke-width="1.7" />
              <span class="mt-4 block font-display text-lg font-medium text-ink">{{ q.title }}</span>
              <span class="mt-1 block text-[13px] leading-5 text-ink-faint">{{ q.desc }}</span>
            </button>
          </div>
        </section>
      </div>

      <aside class="space-y-5 lg:sticky lg:top-8">
        <section class="border-y border-line py-6" aria-labelledby="today-progress-title">
          <div class="flex items-center gap-5">
            <ProgressRing :value="doneCount" :total="totalTasks" class="text-brand">
              <span class="font-display text-xl font-medium tabular-nums text-ink">{{ doneCount }}/{{ totalTasks }}</span>
            </ProgressRing>
            <div>
              <h2 id="today-progress-title" class="font-display text-xl font-medium text-ink">今日进度</h2>
              <p class="mt-2 text-[13px] leading-5 text-ink-faint">
                {{ totalTasks === 0 ? '今天暂无到期任务。' : doneCount === totalTasks ? '全部完成，明天的任务已在路上。' : `还剩 ${totalTasks - doneCount} 项，先从最难的下手。` }}
              </p>
            </div>
          </div>
        </section>

        <StudyCalendar :refresh-key="calendarKey" />
      </aside>
    </div>
  </div>
</template>
