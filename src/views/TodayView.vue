<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Camera, CheckCircle2, ChevronRight, Circle, Flame, Library, ScrollText } from 'lucide-vue-next'
import type { TodayTask, SubjectKey } from '@/mock/types'
import { fetchTodayBundle } from '@/api/today'
import { useStudyStore } from '@/stores/study'
import { useMock } from '@/lib/mode'
import { streakRecent } from '@/mock/today'
import { PageHeader, ProgressRing, subjectBg, subjectSoft, subjectText } from 'xiaobo-ui'

const router = useRouter()
const study = useStudyStore()

const tasks = ref<TodayTask[]>([])
const streak = ref(0)
const loading = ref(true)
const now = ref(new Date())
const completing = ref(false)
const completeError = ref('')

async function applyBundle() {
  const bundle = await fetchTodayBundle()
  tasks.value = bundle.tasks
  streak.value = bundle.streak
  study.setStreak(bundle.streak)
  now.value = new Date(bundle.generatedAt)
}

onMounted(async () => {
  try {
    await applyBundle()
  } finally {
    loading.value = false
  }
})

// 真实模式完成任务后服务端重拉 bundle，完成任务会从 pending 列表消失，用会话内完成数补回
const doneGone = computed(() =>
  study.completed.filter((id) => !tasks.value.some((t) => t.id === id)).length,
)

const doneCount = computed(
  () => tasks.value.filter((t) => study.isDone(t.id)).length + doneGone.value,
)

const totalTasks = computed(() => tasks.value.length + doneGone.value)

const dateLabel = computed(() => `${now.value.getMonth() + 1} 月 ${now.value.getDate()} 日`)

async function onToggleTask(t: TodayTask) {
  if (completing.value) return
  completing.value = true
  completeError.value = ''
  try {
    await study.toggleTask(t.id)
    // 真实模式由服务端驱动：完成后重拉 bundle 更新任务/连续天数
    if (!useMock) await applyBundle()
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
      :desc="`诊断 — 训练 — 反馈 — 复习，四步循环，今天共 ${totalTasks} 项任务。`"
      accent="brand"
    />

    <div v-if="loading" class="card p-8 text-center text-sm text-ink-faint">正在加载今日任务…</div>

    <div v-else class="grid gap-4 lg:grid-cols-3">
      <div class="space-y-4 lg:col-span-2">
        <div
          v-for="t in tasks"
          :key="t.id"
          class="card group flex cursor-pointer items-center gap-3.5 p-4 transition-shadow hover:shadow-pop"
          @click="router.push(t.route)"
        >
          <span class="grid h-10 w-10 shrink-0 place-items-center rounded-xl" :class="subjectSoft[t.subject]">
            <component :is="t.subject === 'math' ? Camera : t.subject === 'english' ? Library : ScrollText" class="h-5 w-5" :class="subjectText[t.subject]" />
          </span>
          <div class="min-w-0 flex-1">
            <div class="flex items-center gap-2">
              <p class="truncate text-[17px] font-medium text-ink">{{ t.title }}</p>
              <span v-if="t.count > 1" class="chip shrink-0 bg-ink/[0.04] text-ink-faint">
                {{ study.isDone(t.id) ? t.count : t.doneCount }}/{{ t.count }}
              </span>
            </div>
            <p class="mt-0.5 truncate text-[15px] text-ink-faint">{{ t.detail }}</p>
          </div>
          <button
            class="grid h-7 w-7 shrink-0 place-items-center"
            :aria-label="useMock && study.isDone(t.id) ? '标记未完成' : '标记完成'"
            :disabled="completing"
            @click.stop="onToggleTask(t)"
          >
            <CheckCircle2 v-if="study.isDone(t.id)" class="h-6 w-6 text-success" />
            <Circle v-else class="h-6 w-6 text-ink-faint/50 transition-colors group-hover:text-ink-faint" />
          </button>
          <ChevronRight class="h-4 w-4 shrink-0 text-ink-faint/50" />
        </div>

        <p
          v-if="completeError"
          class="card border-l-2 border-danger p-3 text-[13px] text-danger"
          aria-live="polite"
        >任务完成状态同步失败：{{ completeError }}</p>

        <div class="card p-4">
          <p class="text-[15px] font-medium text-ink-soft">快捷入口</p>
          <div class="mt-3 grid gap-2 sm:grid-cols-3">
            <button
              v-for="q in quickEntries"
              :key="q.title"
              class="flex items-center gap-2.5 rounded-xl border border-line px-3 py-2.5 text-left transition-colors hover:bg-ink/[0.03]"
              @click="router.push(q.to)"
            >
              <span class="grid h-8 w-8 place-items-center rounded-lg" :class="subjectSoft[q.key]">
                <component :is="q.icon" class="h-4 w-4" :class="subjectText[q.key]" />
              </span>
              <span>
                <span class="block text-[15px] font-medium text-ink">{{ q.title }}</span>
                <span class="block text-[13px] text-ink-faint">{{ q.desc }}</span>
              </span>
            </button>
          </div>
        </div>
      </div>

      <div class="space-y-4">
        <div class="card flex items-center gap-4 p-5">
          <ProgressRing :value="doneCount" :total="totalTasks" class="text-brand">
            <span class="font-display text-xl font-semibold tabular-nums text-ink">{{ doneCount }}/{{ totalTasks }}</span>
          </ProgressRing>
          <div>
            <p class="text-[17px] font-medium text-ink">今日进度</p>
            <p class="mt-1 text-xs leading-5 text-ink-faint">
              {{ doneCount === totalTasks ? '全部完成，明天的任务已在路上。' : `还剩 ${totalTasks - doneCount} 项，先从最难的下手。` }}
            </p>
          </div>
        </div>

        <div class="card p-5">
          <div class="flex items-center gap-2">
            <Flame class="h-4 w-4 text-warn" />
            <p class="text-[17px] font-medium text-ink">连续学习 {{ streak }} 天</p>
          </div>
          <div class="mt-3.5 flex items-center gap-1.5">
            <span
              v-for="(d, i) in streakRecent"
              :key="i"
              class="h-2.5 flex-1 rounded-full"
              :class="d ? 'bg-warn/80' : 'bg-ink/[0.07]'"
            />
          </div>
          <p class="mt-2 text-[13px] text-ink-faint">近 7 天 · 中断一天就重新计数，别断了</p>
        </div>

        <div class="card overflow-hidden">
          <div class="h-1" :class="subjectBg.brand" />
          <div class="p-5">
            <p class="text-[15px] font-medium text-ink-soft">今日一句</p>
            <p class="mt-2 font-display text-[17px] leading-8 text-ink">不积跬步，无以至千里；不积小流，无以成江海。</p>
            <p class="mt-1 text-[13px] text-ink-faint">《劝学》· 恰好是你今天要默写的一句</p>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
