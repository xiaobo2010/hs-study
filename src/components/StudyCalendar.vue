<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { CalendarDays, ChevronLeft, ChevronRight } from 'lucide-vue-next'
import type { CalendarDay } from '@/mock/types'
import { fetchCalendar } from '@/api/profile'

const props = withDefaults(defineProps<{ refreshKey?: number | string }>(), { refreshKey: 0 })

const now = new Date()
function monthString(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

const month = ref(monthString(now))
const days = ref<CalendarDay[]>([])
const summary = computed(() => {
  const count = days.value.reduce((total, day) => total + day.count, 0)
  const active = days.value.filter(day => day.count > 0).length
  return `本月积累 ${count} 条学习记录，学习 ${active} 天（作答与写作）。`
})
const loading = ref(true)
const error = ref('')
let requestId = 0

const WEEK_LABELS = ['一', '二', '三', '四', '五', '六', '日']

const cellStyle = {
  active: 'bg-success/[0.08] text-success',
  none: 'bg-ink/[0.03] text-ink-faint/70',
  future: 'text-ink-faint/40',
}

function activityStyle(day: CalendarDay): string {
  if (day.count > 0) return cellStyle.active
  return day.state === 'future' ? cellStyle.future : cellStyle.none
}

const monthParts = computed(() => month.value.split('-').map(Number))
const monthTitle = computed(() => {
  const [y, m] = monthParts.value
  return `${y} 年 ${m} 月`
})
const leadingDays = computed(() => {
  const [y, m] = monthParts.value
  const first = new Date(y, m - 1, 1).getDay()
  return first === 0 ? 6 : first - 1
})
const isCurrentMonth = computed(() => month.value === monthString(now))
const todayDate = now.getDate()

function shiftMonth(delta: number) {
  const [y, m] = monthParts.value
  month.value = monthString(new Date(y, m - 1 + delta, 1))
}

async function load() {
  const id = ++requestId
  loading.value = true
  error.value = ''
  try {
    const c = await fetchCalendar(month.value)
    if (id !== requestId) return
    days.value = c.days
  } catch (err) {
    if (id !== requestId) return
    error.value = err instanceof Error ? err.message : String(err)
  } finally {
    if (id === requestId) loading.value = false
  }
}

watch(month, () => void load())
watch(
  () => props.refreshKey,
  () => void load(),
)
onMounted(() => void load())
</script>

<template>
  <div class="card p-5">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div class="flex min-w-0 flex-wrap items-center gap-2">
        <CalendarDays class="h-4 w-4 text-ink-faint" aria-hidden="true" />
        <h2 class="font-display text-lg font-medium text-ink">学习月历</h2>
        <span class="text-[13px] tabular-nums text-ink-faint">{{ monthTitle }}</span>
      </div>
      <div class="flex items-center gap-1.5">
        <button class="btn-ghost h-8 w-8 px-0" aria-label="上一个月" :disabled="loading" @click="shiftMonth(-1)">
          <ChevronLeft class="h-4 w-4" aria-hidden="true" />
        </button>
        <button class="btn-ghost h-8 w-8 px-0" aria-label="下一个月" :disabled="loading" @click="shiftMonth(1)">
          <ChevronRight class="h-4 w-4" aria-hidden="true" />
        </button>
      </div>
    </div>

    <div v-if="loading" class="mt-6 text-center text-sm text-ink-faint">正在加载月历…</div>

    <div
      v-else-if="error"
      class="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3 text-[13px] text-danger"
      aria-live="polite"
    >
      <span>月历加载失败：{{ error }}</span>
      <button class="btn-soft h-8 px-3" @click="load">重试</button>
    </div>

    <template v-else>
      <div class="mt-4 grid grid-cols-7 gap-1.5 text-center text-[13px] text-ink-faint">
        <span v-for="w in WEEK_LABELS" :key="w">{{ w }}</span>
      </div>
      <div class="mt-1.5 grid grid-cols-7 gap-1.5">
        <span v-for="i in leadingDays" :key="'lead-' + i" />
        <div
          v-for="d in days"
          :key="d.date"
          :title="`${month}-${String(d.date).padStart(2, '0')}：${d.count > 0 ? `积累 ${d.count} 条学习记录` : '暂无学习记录'}`"
          class="relative grid aspect-square place-items-center rounded-lg text-[14px] tabular-nums"
          :class="[activityStyle(d), isCurrentMonth && d.date === todayDate ? 'ring-2 ring-brand/40' : '']"
        >
          <div class="flex flex-col items-center leading-tight">
            <span>{{ d.date }}</span>
            <span v-if="d.count > 0" class="text-[10px] leading-tight">{{ d.count }} 条</span>
          </div>
        </div>
      </div>
      <div class="mt-4 flex flex-wrap items-center gap-3 text-[13px] text-ink-faint">
        <span class="flex items-center gap-1"><span class="h-2 w-2 rounded-sm bg-success/60" />有学习记录</span>
        <span class="flex items-center gap-1"><span class="h-2 w-2 rounded-sm bg-ink/15" />暂无学习记录</span>
      </div>
      <p class="mt-3 rounded-xl bg-ink/[0.03] p-3 text-[15px] leading-7 text-ink-soft">{{ summary }}</p>
    </template>
  </div>
</template>
