<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { ArrowUpRight, CalendarDays, Camera, ChevronRight, Library, ScrollText } from 'lucide-vue-next'
import type { LearningActivity, TodayTask } from '@/mock/types'
import { fetchTodayBundle, peekTodayBundle } from '@/api/today'
import { useStudyStore } from '@/stores/study'
import { useMock } from '@/lib/mode'
import { PageHeader } from 'xiaobo-ui'
import StudyCalendar from '@/components/StudyCalendar.vue'

const study = useStudyStore()
const cachedBundle = peekTodayBundle()
const tasks = ref<TodayTask[]>(cachedBundle?.tasks ?? [])
const activity = ref<LearningActivity | null>(cachedBundle?.activity ?? null)
const activityRange = ref<'today' | 'total'>('today')
const loading = ref(!cachedBundle)
const now = ref(cachedBundle ? new Date(cachedBundle.generatedAt) : new Date())
const loadError = ref('')

async function loadToday() {
  loading.value = !peekTodayBundle()
  loadError.value = ''
  try {
    const bundle = await fetchTodayBundle()
    tasks.value = bundle.tasks
    activity.value = bundle.activity ?? null
    study.setStreak(bundle.streak)
    now.value = new Date(bundle.generatedAt)
  } catch (err) {
    if (!(err instanceof Error && err.name === 'AbortError')) {
      loadError.value = err instanceof Error ? err.message : '学习记录加载失败'
    }
  } finally {
    loading.value = false
  }
}

onMounted(() => void loadToday())

const selectedActivity = computed(() => activity.value?.[activityRange.value])
const hasTodayActivity = computed(() => {
  const today = activity.value?.today
  return Boolean(today && (today.attempts > 0 || today.words > 0 || today.writingVersions > 0))
})
const activityRanges = [
  { key: 'today', label: '今日' },
  { key: 'total', label: '累计' },
] as const
const activityMetrics = [
  { key: 'attempts', label: '题目作答', unit: '次' },
  { key: 'words', label: '练过的词', unit: '个' },
  { key: 'writingVersions', label: '写作版本', unit: '版' },
] as const
const numberFormat = new Intl.NumberFormat('zh-CN')

function metricDetail(key: (typeof activityMetrics)[number]['key']) {
  if (key === 'attempts') return '每次作答都记录，不限对错'
  if (key === 'words') return activityRange.value === 'today' ? '今天练过的单词，重复只记一次' : '历史练过的单词，重复只记一次'
  return '每次提交的写作版本'
}

const dateLabel = computed(() => new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', month: 'long', day: 'numeric',
}).format(now.value))

const greeting = computed(() => {
  const h = new Date().getHours()
  if (h < 6) return '夜深了'
  if (h < 12) return '早上好'
  if (h < 18) return '下午好'
  return '晚上好'
})

const quickEntries = [
  { title: '数学每日一题', desc: '从题库抽一题，随时检验答案', icon: CalendarDays, to: '/math/daily' },
  { title: '拍题诊断', desc: '拍下不会的题，分层讲解', icon: Camera, to: '/math/diagnose' },
  { title: '背单词', desc: '识别、选择、拼写，温故知新', icon: Library, to: '/english/words' },
  { title: '默写训练', desc: '逐字对比，标出错字漏字', icon: ScrollText, to: '/chinese/dictation' },
]
</script>

<template>
  <div>
    <PageHeader
      :eyebrow="`今日学习 · ${dateLabel}`"
      :title="`${greeting}，今天也拾级而上`"
      desc="从一道题、一个词或一段文字开始。每一次真实练习，都在慢慢积累。"
      accent="brand"
    />

    <div v-if="loading" class="card p-8 text-center text-sm text-ink-faint" role="status">正在加载学习记录…</div>
    <div v-else-if="loadError" class="card flex flex-wrap items-center justify-between gap-3 p-5 text-sm text-danger" aria-live="polite">
      <p>学习记录加载失败：{{ loadError }}</p>
      <button class="btn-soft min-h-11 px-4" @click="loadToday">重试</button>
    </div>

    <template v-else>
      <section class="card mb-9 overflow-hidden" aria-labelledby="learning-activity-title">
        <div class="flex flex-wrap items-center justify-between gap-x-4 gap-y-3 px-5 pt-5 sm:px-7 sm:pt-6">
          <div class="flex flex-wrap items-center gap-x-3 gap-y-2">
            <h2 id="learning-activity-title" class="font-display text-2xl font-medium leading-[1.4] text-ink">学习积累</h2>
            <span v-if="useMock" class="rounded-md bg-sand/70 px-2 py-1 text-[13px] tracking-[0.02em] text-ink-soft">演示数据</span>
          </div>
          <div class="inline-flex rounded-xl bg-sand/60 p-1" role="group" aria-label="学习记录时间范围">
            <button
              v-for="range in activityRanges"
              :key="range.key"
              class="min-h-11 rounded-lg px-5 text-sm tracking-[0.02em] transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink-soft"
              :class="activityRange === range.key ? 'bg-surface text-ink shadow-[0_0_0_1px_rgb(var(--c-ring)/0.16)]' : 'text-ink-soft hover:bg-sand/70'"
              :aria-pressed="activityRange === range.key"
              @click="activityRange = range.key"
            >{{ range.label }}</button>
          </div>
        </div>

        <div v-if="selectedActivity" aria-live="polite" aria-atomic="true">
          <p class="sr-only">{{ activityRange === 'today' ? '今日' : '累计' }}学习记录</p>
          <dl class="grid px-5 py-4 min-[480px]:grid-cols-3 min-[480px]:py-7 sm:px-7 sm:py-8">
            <div
              v-for="metric in activityMetrics"
              :key="metric.key"
              class="grid min-w-0 grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 border-b border-line py-3 last:border-0 min-[480px]:block min-[480px]:border-b-0 min-[480px]:border-r min-[480px]:px-4 min-[480px]:py-0 min-[480px]:first:pl-0 min-[480px]:last:pr-0 sm:px-6"
            >
              <dt class="text-sm text-ink-soft">{{ metric.label }}</dt>
              <dd class="row-span-2 flex min-w-0 flex-wrap items-baseline gap-x-2 gap-y-1 min-[480px]:mt-2">
                <span class="break-all font-display text-[32px] font-medium leading-[1.2] tracking-[-0.02em] tabular-nums text-ink sm:text-[38px]">{{ numberFormat.format(selectedActivity[metric.key]) }}</span>
                <span class="text-sm text-ink-soft">{{ metric.unit }}</span>
              </dd>
              <dd class="mt-1 text-[13px] leading-relaxed tracking-[0.01em] text-ink-faint min-[480px]:mt-3">{{ metricDetail(metric.key) }}</dd>
            </div>
          </dl>
          <div v-if="!hasTodayActivity" class="flex flex-wrap items-center justify-between gap-3 border-t border-line bg-sand/25 px-5 py-4 sm:px-7">
            <p class="text-sm leading-7 text-ink-soft">今天还没留下练习记录，先做一道题就好。</p>
            <RouterLink
              to="/math/daily"
              class="btn-brand min-h-11 gap-2 px-4 tracking-[0.02em]"
            >开始练习 <ArrowUpRight class="h-4 w-4" aria-hidden="true" /></RouterLink>
          </div>
        </div>
        <p v-else class="px-5 py-7 text-sm leading-7 text-ink-soft sm:px-7">学习记录暂时无法显示，你仍可以从下面的入口开始练习。</p>
      </section>

      <div class="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_280px]">
        <div class="min-w-0">
          <section aria-labelledby="today-review-title">
            <div class="mb-4 flex flex-wrap items-baseline gap-x-3 gap-y-1 md:justify-between">
              <h2 id="today-review-title" class="font-display text-2xl font-medium leading-[1.4] text-ink">到期复习</h2>
              <span v-if="tasks.length" class="text-[13px] text-ink-faint">{{ tasks.length }} 个复习入口</span>
            </div>

            <div class="card overflow-hidden">
              <RouterLink
                v-for="task in tasks"
                :key="task.id"
                :to="task.route"
                class="group flex min-h-[88px] items-center gap-3 border-b border-line p-4 transition-colors last:border-b-0 hover:bg-sand/40 focus-visible:bg-sand/40 focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ink-soft sm:gap-4 sm:p-5"
              >
                <span class="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-sand/60 text-ink-soft">
                  <component :is="task.subject === 'math' ? Camera : task.subject === 'english' ? Library : ScrollText" class="h-5 w-5" :stroke-width="1.7" aria-hidden="true" />
                </span>
                <span class="min-w-0 flex-1">
                  <span class="block text-base font-medium leading-7 text-ink">{{ task.title }}</span>
                  <span class="mt-1 block text-sm leading-6 text-ink-faint">{{ task.detail }}</span>
                </span>
                <ChevronRight class="h-4 w-4 shrink-0 text-ink-faint transition-transform group-hover:translate-x-0.5 motion-reduce:transform-none" aria-hidden="true" />
              </RouterLink>
              <div v-if="!tasks.length" class="px-5 py-8 sm:px-6">
                <p class="font-display text-lg font-medium text-ink">今天没有到期复习</p>
                <p class="mt-2 text-sm leading-7 text-ink-soft">可以挑一道新题，或回顾想巩固的内容。</p>
              </div>
            </div>
          </section>

          <section class="mt-9" aria-labelledby="quick-entries-title">
            <h2 id="quick-entries-title" class="font-display text-2xl font-medium leading-[1.4] text-ink">快捷练习</h2>
            <div class="mt-4 grid gap-3 sm:grid-cols-2">
              <RouterLink
                v-for="entry in quickEntries"
                :key="entry.title"
                :to="entry.to"
                class="rounded-xl border border-line bg-surface p-5 transition-colors hover:bg-sand/30 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink-soft"
              >
                <span class="flex items-center justify-between text-ink-soft">
                  <component :is="entry.icon" class="h-5 w-5" :stroke-width="1.7" aria-hidden="true" />
                  <ArrowUpRight class="h-4 w-4 text-ink-faint" aria-hidden="true" />
                </span>
                <span class="mt-5 block font-display text-lg font-medium leading-relaxed text-ink">{{ entry.title }}</span>
                <span class="mt-1 block text-sm leading-6 text-ink-faint">{{ entry.desc }}</span>
              </RouterLink>
            </div>
          </section>
        </div>

        <aside class="lg:sticky lg:top-8">
          <StudyCalendar />
        </aside>
      </div>
    </template>
  </div>
</template>
