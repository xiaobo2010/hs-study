<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { storeToRefs } from 'pinia'
import { CalendarDays, Check, ChevronRight, Flame, NotebookPen, PenLine, Settings2, ShieldCheck, TrendingUp } from 'lucide-vue-next'
import type { CalendarDay, MasteryGroup, StudyStats } from '@/mock/types'
import { fetchCalendar, fetchMastery, fetchStats } from '@/api/profile'
import { useAuthStore } from '@/stores/auth'
import { useUserStore } from '@/stores/user'
import { useMock } from '@/lib/mode'
import { markUnwired } from '@/lib/unwired'
import { PageHeader, subjectBg, subjectText } from 'xiaobo-ui'

const userStore = useUserStore()
const { profile } = storeToRefs(userStore)
const auth = useAuthStore()

onMounted(() => {
  void auth.loadSession().catch(() => {})
})

const mastery = ref<MasteryGroup[]>([])
const stats = ref<StudyStats | null>(null)
const days = ref<CalendarDay[]>([])
const summary = ref('')
const loading = ref(true)
const savedTip = ref(false)
const saving = ref(false)
const saveError = ref('')
const profileError = ref('')

function errMsg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

onMounted(async () => {
  if (useMock) {
    const [m, s, c] = await Promise.all([fetchMastery(), fetchStats(), fetchCalendar()])
    mastery.value = m
    stats.value = s
    days.value = c.days
    summary.value = c.summary
  } else {
    // 真实模式：档案配置走 GET /profile；掌握度/统计/日历后端暂无端点，显式标记未接入（不伪造数据）
    try {
      await userStore.loadProfile()
    } catch (err) {
      profileError.value = errMsg(err)
    }
    markUnwired()
  }
  loading.value = false
})

async function save() {
  if (saving.value) return
  saving.value = true
  saveError.value = ''
  try {
    await userStore.saveProfile()
    savedTip.value = true
    setTimeout(() => {
      savedTip.value = false
    }, 1800)
  } catch (err) {
    saveError.value = errMsg(err)
  } finally {
    saving.value = false
  }
}

// 后端 grade/province/textbook 为自由字符串，当前值不在预设列表时保留原值，避免静默改写
function withCurrent(options: string[], current: string): string[] {
  if (current && !options.includes(current)) return [...options, current]
  return options
}

const gradeOptions = computed(() => withCurrent(['高一', '高二', '高三'], profile.value.grade))
const provinceOptions = computed(() =>
  withCurrent(['江苏', '浙江', '广东', '北京', '上海', '山东'], profile.value.province),
)
const textbookOptions = computed(() => withCurrent(['人教版', '苏教版', '北师大版', '外研版'], profile.value.textbook))

const now = new Date()
const calendarTitle = `${now.getFullYear()} 年 ${now.getMonth() + 1} 月`
const todayDate = now.getDate()

const leadingDays = computed(() => {
  const first = new Date(now.getFullYear(), now.getMonth(), 1).getDay()
  return first === 0 ? 6 : first - 1
})

const cellStyle: Record<CalendarDay['state'], string> = {
  done: 'bg-success/[0.08] text-success',
  partial: 'bg-warn/[0.08] text-warn',
  none: 'bg-ink/[0.03] text-ink-faint/70',
  future: 'text-ink-faint/40',
}

const statCards = computed(() => {
  if (!stats.value) return []
  return [
    {
      icon: NotebookPen,
      value: String(stats.value.mistakesTotal),
      label: '错题总量',
      sub: `已掌握 ${stats.value.mistakesMastered} 道`,
      cls: 'text-math',
      soft: 'bg-math/[0.06]',
    },
    {
      icon: PenLine,
      value: String(stats.value.essayTotal),
      label: '习作篇数',
      sub: `平均 ${stats.value.essayAvgScore} 分（满分 60）`,
      cls: 'text-chinese',
      soft: 'bg-chinese/[0.06]',
    },
    {
      icon: TrendingUp,
      value: `${stats.value.wordsMastered}`,
      label: '已掌握单词',
      sub: `目标 3500 · 完成 ${Math.round((stats.value.wordsMastered / stats.value.wordsTarget) * 100)}%`,
      cls: 'text-english',
      soft: 'bg-english/[0.06]',
    },
    {
      icon: Flame,
      value: String(stats.value.streak),
      label: '连续学习天数',
      sub: '近 30 天出勤 17 天',
      cls: 'text-warn',
      soft: 'bg-warn/[0.06]',
    },
  ]
})
</script>

<template>
  <div>
    <PageHeader
      eyebrow="我的 · 学习档案"
      title="学习档案"
      desc="配置、掌握度、统计与复习日历，都在这里。"
      accent="brand"
    />

    <RouterLink
      v-if="auth.isOwner"
      to="/admin"
      class="card mb-4 flex items-center gap-3 p-4 transition-colors hover:shadow-pop"
    >
      <span class="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-ink/[0.05]">
        <ShieldCheck class="h-4 w-4 text-ink-soft" aria-hidden="true" />
      </span>
      <span class="min-w-0 flex-1">
        <span class="block text-sm font-medium text-ink">运营管理</span>
        <span class="block text-2xs text-ink-faint">owner 运营台 · 用户 / 兑换码 / 用量 / 审核</span>
      </span>
      <ChevronRight class="h-4 w-4 shrink-0 text-ink-faint" aria-hidden="true" />
    </RouterLink>

    <div v-if="loading" class="card p-8 text-center text-sm text-ink-faint">正在加载档案…</div>

    <div v-else class="space-y-4">
      <p v-if="profileError" class="card border-l-2 border-danger p-3 text-[13px] text-danger" aria-live="polite">
        档案加载失败：{{ profileError }}
      </p>

      <div v-if="!useMock && !userStore.profileComplete" class="card border-l-2 border-warn p-4 text-[15px] text-ink-soft">
        先补全档案：年级、省份、教材版本尚未设置，补全后今日任务与复习计划会更精准。
      </div>

      <div class="card p-5 md:p-6">
        <div class="flex items-center gap-2">
          <Settings2 class="h-4 w-4 text-ink-faint" />
          <h2 class="font-display text-xl font-semibold text-ink">个人配置</h2>
        </div>
        <div class="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <label class="label">年级</label>
            <select v-model="profile.grade" class="input">
              <option v-if="!profile.grade" value="" disabled>请选择</option>
              <option v-for="g in gradeOptions" :key="g">{{ g }}</option>
            </select>
          </div>
          <div>
            <label class="label">省份</label>
            <select v-model="profile.province" class="input">
              <option v-if="!profile.province" value="" disabled>请选择</option>
              <option v-for="p in provinceOptions" :key="p">{{ p }}</option>
            </select>
          </div>
          <div>
            <label class="label">教材版本</label>
            <select v-model="profile.textbook" class="input">
              <option v-if="!profile.textbook" value="" disabled>请选择</option>
              <option v-for="t in textbookOptions" :key="t">{{ t }}</option>
            </select>
          </div>
          <div>
            <label class="label">每日学习时长</label>
            <select v-model.number="profile.dailyMinutes" class="input">
              <option v-for="m in [30, 45, 60, 90]" :key="m" :value="m">{{ m }} 分钟</option>
            </select>
          </div>
        </div>
        <div class="mt-4 flex items-center justify-between gap-3">
          <span class="min-w-0">
            <span v-if="savedTip" class="flex items-center gap-1 text-xs text-success">
              <Check class="h-3.5 w-3.5" />{{ useMock ? '已保存到本地' : '已保存' }}
            </span>
            <span v-else-if="saveError" class="block text-xs text-danger" aria-live="polite">保存失败：{{ saveError }}</span>
          </span>
          <button class="btn-brand" :disabled="saving" @click="save">保存配置</button>
        </div>
      </div>

      <div v-if="!useMock" class="card p-5 text-[15px] text-ink-faint">
        掌握度、学习统计与复习日历尚未接入真实后端，暂不展示演示数据。
      </div>

      <div v-else class="grid gap-4 lg:grid-cols-2">
        <div class="card p-5 md:p-6">
          <h2 class="font-display text-xl font-semibold text-ink">掌握度概览</h2>
          <p class="mt-1 text-xs text-ink-faint">按近 30 天练习正确率估算，越低越薄弱</p>
          <div class="mt-5 space-y-6">
            <div v-for="g in mastery" :key="g.key">
              <div class="flex items-center gap-2">
                <span class="h-2 w-2 rounded-full" :class="subjectBg[g.key]" />
                <p class="text-sm font-medium" :class="subjectText[g.key]">{{ g.name }}</p>
              </div>
              <div class="mt-3 space-y-3.5">
                <div v-for="item in g.items" :key="item.name">
                  <div class="flex items-baseline justify-between text-[15px]">
                    <span class="text-ink-soft">{{ item.name }}</span>
                    <span class="tabular-nums text-ink-faint">
                      <span class="font-semibold" :class="subjectText[g.key]">{{ item.mastery }}%</span>
                    </span>
                  </div>
                  <div class="mt-1.5 h-1.5 overflow-hidden rounded-full bg-ink/[0.06]">
                    <div class="h-full rounded-full" :class="subjectBg[g.key]" :style="{ width: `${item.mastery}%` }" />
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>

        <div class="space-y-4">
          <div class="grid grid-cols-2 gap-4">
            <div v-for="s in statCards" :key="s.label" class="card p-4">
              <span class="grid h-8 w-8 place-items-center rounded-lg" :class="s.soft">
                <component :is="s.icon" class="h-4 w-4" :class="s.cls" />
              </span>
              <p class="mt-2.5 font-display text-3xl font-semibold tabular-nums text-ink">{{ s.value }}</p>
              <p class="text-[15px] text-ink-soft">{{ s.label }}</p>
              <p class="mt-0.5 text-[13px] text-ink-faint">{{ s.sub }}</p>
            </div>
          </div>

          <div class="card p-5">
            <div class="flex items-center gap-2">
              <CalendarDays class="h-4 w-4 text-ink-faint" />
              <h2 class="font-display text-xl font-semibold text-ink">复习日历 · {{ calendarTitle }}</h2>
            </div>
            <div class="mt-4 grid grid-cols-7 gap-1.5 text-center text-[13px] text-ink-faint">
              <span v-for="w in ['一', '二', '三', '四', '五', '六', '日']" :key="w">{{ w }}</span>
            </div>
            <div class="mt-1.5 grid grid-cols-7 gap-1.5">
              <span v-for="i in leadingDays" :key="'lead-' + i" />
              <div
                v-for="d in days"
                :key="d.date"
                class="grid aspect-square place-items-center rounded-lg text-[14px] tabular-nums"
                :class="[cellStyle[d.state], d.date === todayDate ? 'ring-2 ring-brand/40' : '']"
              >
                <span v-if="d.state !== 'future'">{{ d.count > 0 ? d.count : '' }}</span>
                <span v-else class="text-[13px]">{{ d.date }}</span>
              </div>
            </div>
            <div class="mt-4 flex flex-wrap items-center gap-3 text-[13px] text-ink-faint">
              <span class="flex items-center gap-1"><span class="h-2 w-2 rounded-sm bg-success/60" />完成 3 项以上</span>
              <span class="flex items-center gap-1"><span class="h-2 w-2 rounded-sm bg-warn/60" />部分完成</span>
              <span class="flex items-center gap-1"><span class="h-2 w-2 rounded-sm bg-ink/15" />未学习</span>
            </div>
            <p class="mt-3 rounded-xl bg-ink/[0.03] p-3 text-[15px] leading-7 text-ink-soft">{{ summary }}</p>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>
