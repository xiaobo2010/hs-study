<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { storeToRefs } from 'pinia'
import { Camera, Check, ChevronRight, Flame, NotebookPen, PenLine, Settings2, ShieldCheck, TrendingUp } from '@lucide/vue'
import type { MasteryGroup, StudyStats } from '@/mock/types'
import { fetchMastery, fetchStats } from '@/api/profile'
import { uploadMathImage } from '@/api/math'
import StudyCalendar from '@/components/StudyCalendar.vue'
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'
import SpeakButton from '@/components/audio/SpeakButton.vue'
import { useAuthStore } from '@/stores/auth'
import { useUserStore } from '@/stores/user'
import { useVoicePreferenceStore, voiceOptions, type VoiceLanguage } from '@/stores/voicePreference'
import { useMock } from '@/lib/mode'
import { subjectBg, subjectText } from 'xiaobo-ui'

const userStore = useUserStore()
const { profile } = storeToRefs(userStore)
const auth = useAuthStore()
const voicePreference = useVoicePreferenceStore()
const voicePreviewErrors = ref<Record<VoiceLanguage, string>>({ zh: '', en: '' })
const voiceLanguages = [
  { value: 'zh', label: '中文', sample: '今天的练习从一道题开始，先把已知条件写清楚。' },
  { value: 'en', label: '英文', sample: 'Step by step, a little practice every day makes a difference.' },
] as const
const route = useRoute()
const preferencesHeading = ref<HTMLHeadingElement | null>(null)
const statsHeading = ref<HTMLHeadingElement | null>(null)

watch([() => route.hash, preferencesHeading, statsHeading], ([hash, preferences, stats], _, onCleanup) => {
  const heading = hash === '#preferences' ? preferences : hash === '#stats' ? stats : null
  if (!heading) return
  const frame = requestAnimationFrame(() => {
    heading.scrollIntoView({ block: 'start' })
    heading.focus({ preventScroll: true })
  })
  onCleanup(() => cancelAnimationFrame(frame))
}, { flush: 'post' })

onMounted(() => {
  void auth.loadSession().catch(() => {})
})

const mastery = ref<MasteryGroup[]>([])
const stats = ref<StudyStats | null>(null)
const masteryError = ref('')
const statsError = ref('')
const avatarBusy = ref(false)
const avatarError = ref('')
const avatarFile = ref<HTMLInputElement | null>(null)
const builtinAvatars = ['拾', '学', '思', '恒', '进', '星']
const avatarImage = computed(() => profile.value.avatarUrl && !profile.value.avatarUrl.startsWith('builtin:') ? profile.value.avatarUrl : '')
const avatarLetter = computed(() => {
  const index = /^builtin:avatar-([1-6])$/.exec(profile.value.avatarUrl)?.[1]
  return index ? builtinAvatars[Number(index) - 1] : profile.value.nickname.charAt(0) || '学'
})
const loading = ref(true)
const savedTip = ref(false)
const saving = ref(false)
const saveError = ref('')
const profileError = ref('')

function selectVoice(lang: VoiceLanguage, event: Event) {
  const value = (event.target as HTMLSelectElement).value
  const option = voiceOptions[lang].find((item) => item.value === value)
  if (option) voicePreference.setVoice(lang, option.value)
}

function errMsg(err: unknown): string {
  return err instanceof Error ? err.message : String(err)
}

async function loadProfile() {
  const generation = accountGeneration
  profileError.value = ''
  try { await userStore.loadProfile() } catch (err) { if (generation === accountGeneration) profileError.value = errMsg(err) }
}

async function loadMastery() {
  const generation = accountGeneration
  masteryError.value = ''
  try {
    const data = await fetchMastery()
    if (generation !== accountGeneration) return
    mastery.value = data
  } catch (err) {
    if (generation === accountGeneration) masteryError.value = errMsg(err)
  }
}

async function loadStats() {
  const generation = accountGeneration
  statsError.value = ''
  try {
    const data = await fetchStats()
    if (generation !== accountGeneration) return
    stats.value = data
  } catch (err) {
    if (generation === accountGeneration) statsError.value = errMsg(err)
  }
}

function openAvatarPicker() {
  if (!avatarBusy.value && !saving.value) avatarFile.value?.click()
}

function chooseBuiltinAvatar(index: number) {
  profile.value.avatarUrl = `builtin:avatar-${index + 1}`
  avatarError.value = ''
  savedTip.value = false
}

async function uploadAvatar(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || avatarBusy.value || saving.value) return
  avatarError.value = ''
  if (!['image/png', 'image/jpeg', 'image/webp'].includes(file.type)) {
    avatarError.value = '请选择 PNG、JPEG 或 WebP 图片'
    return
  }
  if (file.size > 2 * 1024 * 1024) {
    avatarError.value = '头像图片不能超过 2 MB'
    return
  }
  avatarBusy.value = true
  const generation = accountGeneration
  try {
    if (useMock) {
      const dataUrl = await new Promise<string>((resolve, reject) => {
        const reader = new FileReader()
        reader.onload = () => resolve(String(reader.result))
        reader.onerror = () => reject(new Error('图片读取失败，请重试'))
        reader.readAsDataURL(file)
      })
      if (generation !== accountGeneration) return
      profile.value.avatarUrl = dataUrl
    } else {
      const id = await uploadMathImage(file)
      if (generation !== accountGeneration) return
      profile.value.avatarUrl = `/api/v1/assets/${id}`
    }
    savedTip.value = false
  } catch (err) {
    if (generation === accountGeneration) avatarError.value = errMsg(err)
  } finally {
    if (generation === accountGeneration) avatarBusy.value = false
  }
}

onMounted(async () => {
  await Promise.all([loadProfile(), loadMastery(), loadStats()])
  loading.value = false
})

async function save() {
  if (saving.value || avatarBusy.value || profileError.value || !userStore.profileLoaded || userStore.loadingProfile) return
  const generation = accountGeneration
  saving.value = true
  saveError.value = ''
  try {
    await userStore.saveProfile()
    if (generation !== accountGeneration) return
    savedTip.value = true
    setTimeout(() => {
      if (generation === accountGeneration) savedTip.value = false
    }, 1800)
  } catch (err) {
    if (generation === accountGeneration) saveError.value = errMsg(err)
  } finally {
    if (generation === accountGeneration) saving.value = false
  }
}

let accountGeneration = 0
const accountReloading = ref(false)

watch(() => auth.user?.id ?? null, () => {
  accountGeneration += 1
  const generation = accountGeneration
  avatarBusy.value = false
  avatarError.value = ''
  saving.value = false
  saveError.value = ''
  savedTip.value = false
  profileError.value = ''
  masteryError.value = ''
  statsError.value = ''
  mastery.value = []
  stats.value = null
  if (!auth.user) {
    accountReloading.value = false
    return
  }
  accountReloading.value = true
  const tasks: Promise<void>[] = [loadMastery(), loadStats(), loadProfile()]
  void Promise.allSettled(tasks).then(() => {
    if (generation === accountGeneration) accountReloading.value = false
  })
}, { flush: 'post' })

const gradeOptions = computed(() => {
  const options = ['高一', '高二', '高三']
  const { grade } = profile.value
  return grade && !options.includes(grade) ? [...options, grade] : options
})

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
      sub: stats.value.wordsTarget > 0
        ? `当前词书 ${stats.value.wordsTarget} 词 · 完成 ${Math.round((stats.value.wordsMastered / stats.value.wordsTarget) * 100)}%`
        : '当前词书暂无单词',
      cls: 'text-english',
      soft: 'bg-english/[0.06]',
    },
    {
      icon: Flame,
      value: String(stats.value.streak),
      label: '连续学习天数',
      sub: '按实际学习记录统计',
      cls: 'text-warn',
      soft: 'bg-warn/[0.06]',
    },
  ]
})
</script>

<template>
  <div>
    <StudyWorkspaceHeader
      class="mb-5"
      eyebrow="我的 · 学习档案"
      title="学习档案"
      description="查看练习情况和复习日历，管理个人配置。"
    >
      <nav class="mt-2 flex flex-wrap gap-x-4" aria-label="学习档案页面导航">
        <RouterLink to="/profile#preferences" :aria-current-value="route.hash === '#preferences' ? 'location' : 'false'" class="inline-flex min-h-10 items-center rounded-lg text-sm font-medium text-brand underline underline-offset-4">个人配置</RouterLink>
        <RouterLink to="/profile#stats" :aria-current-value="route.hash === '#stats' ? 'location' : 'false'" class="inline-flex min-h-10 items-center rounded-lg text-sm font-medium text-brand underline underline-offset-4">学习统计</RouterLink>
      </nav>
    </StudyWorkspaceHeader>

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

    <Transition name="study-load" mode="out-in">
    <div v-if="loading" class="card p-8 text-center text-sm text-ink-faint">正在加载档案…</div>

    <div v-else class="space-y-4">
      <p v-if="profileError" class="card border-l-2 border-danger p-3 text-[13px] text-danger" aria-live="polite">
        档案加载失败：{{ profileError }}
        <button class="btn-soft ml-2 h-8 px-3" @click="loadProfile">重试</button>
      </p>

      <div v-if="!useMock && !profileError && !userStore.profileComplete" class="card border-l-2 border-warn p-4 text-[15px] text-ink-soft">
        请在个人配置中设置年级。
      </div>

      <section class="card p-5 md:p-6" aria-labelledby="preferences">
        <div class="flex items-center gap-2">
          <Settings2 class="h-4 w-4 text-ink-faint" aria-hidden="true" />
          <h2 id="preferences" ref="preferencesHeading" tabindex="-1" class="scroll-mt-[calc(var(--shell-header-height)+1.25rem)] font-display text-xl font-medium text-ink">个人配置</h2>
        </div>
        <div class="mt-4 flex items-center gap-4">
          <button
            type="button"
            class="group relative grid h-16 w-16 shrink-0 place-items-center rounded-full bg-brand/10 text-xl font-medium text-brand focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus aria-disabled:cursor-not-allowed"
            aria-label="上传头像"
            aria-describedby="profile-avatar-help"
            :aria-disabled="avatarBusy || saving"
            @click="openAvatarPicker"
          >
            <img v-if="avatarImage" :src="avatarImage" alt="" class="h-full w-full rounded-full object-cover" />
            <span v-else aria-hidden="true">{{ avatarLetter }}</span>
            <span
              aria-hidden="true"
              class="absolute inset-0 grid place-items-center rounded-full bg-black/[0.65] text-xs font-semibold text-white transition-opacity motion-reduce:transition-none"
              :class="avatarBusy ? 'opacity-100' : 'opacity-0 group-hover:opacity-100 group-focus:opacity-100'"
            >{{ avatarBusy ? '上传中…' : '点击上传' }}</span>
            <span v-if="!avatarBusy" class="absolute bottom-0 right-0 grid h-6 w-6 place-items-center rounded-full border-2 border-paper bg-ink text-paper" aria-hidden="true">
              <Camera class="h-3 w-3" />
            </span>
          </button>
          <div class="min-w-0 flex-1">
            <label class="label" for="profile-nickname">昵称</label>
            <input id="profile-nickname" v-model="profile.nickname" class="input" maxlength="40" placeholder="填写你的昵称" />
          </div>
          <input ref="avatarFile" type="file" accept="image/png,image/jpeg,image/webp" class="hidden" @change="uploadAvatar" />
        </div>
        <p id="profile-avatar-help" class="mt-2 text-[13px] text-ink-faint">PNG/JPEG/WebP，≤2 MB</p>
        <span role="status" class="sr-only">{{ avatarBusy ? '头像上传中…' : '' }}</span>
        <div class="mt-3 flex flex-wrap items-center gap-2">
          <span class="text-[13px] text-ink-faint">内置头像</span>
          <button v-for="(letter, index) in builtinAvatars" :key="letter" type="button" class="grid h-8 w-8 place-items-center rounded-full border text-sm" :class="profile.avatarUrl === `builtin:avatar-${index + 1}` ? 'border-brand bg-brand/10 text-brand' : 'border-line text-ink-soft'" :aria-label="`选择头像${letter}`" :aria-pressed="profile.avatarUrl === `builtin:avatar-${index + 1}`" :disabled="avatarBusy || saving" @click="chooseBuiltinAvatar(index)">{{ letter }}</button>
        </div>
        <p class="text-[13px] text-danger" :class="{ 'mt-2': avatarError }" aria-live="polite">
          <template v-if="avatarError">头像上传失败：{{ avatarError }}</template>
        </p>
        <div class="mt-4 grid gap-4 sm:grid-cols-2">
          <div>
            <label class="label" for="profile-grade">年级</label>
            <select id="profile-grade" v-model="profile.grade" class="input">
              <option v-if="!profile.grade" value="" disabled>请选择</option>
              <option v-for="g in gradeOptions" :key="g">{{ g }}</option>
            </select>
          </div>
          <div>
            <label class="label" for="profile-daily-minutes">每日学习时长</label>
            <select id="profile-daily-minutes" v-model.number="profile.dailyMinutes" class="input">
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
          <button class="btn-brand" :disabled="saving || avatarBusy || !!profileError || !userStore.profileLoaded || userStore.loadingProfile" @click="save">{{ saving ? '保存中…' : userStore.loadingProfile ? '档案加载中…' : '保存配置' }}</button>
        </div>
        <div class="mt-5 border-t border-line pt-4" aria-labelledby="voice-preferences-heading">
          <h3 id="voice-preferences-heading" class="font-body text-sm font-medium text-ink">朗读音色</h3>
          <p id="voice-preferences-help" class="mt-1 text-[13px] leading-6 text-ink-faint">仅本机朗读，不同步</p>
          <div class="mt-4 grid gap-4 sm:grid-cols-2">
            <div v-for="language in voiceLanguages" :key="language.value" class="min-w-0">
              <label class="label" :for="`profile-voice-${language.value}`">{{ language.label }}音色</label>
              <div class="flex min-w-0 items-center gap-2">
                <select
                  :id="`profile-voice-${language.value}`"
                  class="input min-w-0 flex-1 pl-3 pr-1"
                  :value="voicePreference.preferences[language.value]"
                  :aria-describedby="`voice-preferences-help${useMock ? ' voice-preview-demo-help' : ''}`"
                  @change="selectVoice(language.value, $event)"
                >
                  <option v-for="option in voiceOptions[language.value]" :key="option.value" :value="option.value">{{ option.label }}</option>
                </select>
                <SpeakButton
                  class="shrink-0"
                  :text="language.sample"
                  :lang="language.value"
                  :voice="voicePreference.preferences[language.value]"
                  :label="`试听${language.label}音色`"
                  accent="brand"
                  @error="voicePreviewErrors[language.value] = $event"
                />
              </div>
              <p v-if="voicePreviewErrors[language.value]" class="mt-2 text-[13px] text-danger" role="alert">{{ voicePreviewErrors[language.value] }}</p>
            </div>
          </div>
          <p v-if="useMock" id="voice-preview-demo-help" class="mt-3 text-[13px] leading-6 text-ink-faint">试听用浏览器语音</p>
          <p class="mt-2 text-[13px]" :class="voicePreference.storageError ? 'text-danger' : 'text-success'" role="status">{{ voicePreference.storageError || (voicePreference.saved ? '音色已保存到此设备' : '') }}</p>
        </div>
      </section>

      <div class="grid gap-4 lg:grid-cols-2">
        <h2 id="stats" ref="statsHeading" tabindex="-1" class="scroll-mt-[calc(var(--shell-header-height)+1.25rem)] font-display text-xl font-medium text-ink lg:col-span-2">学习统计</h2>
        <div class="card p-5 md:p-6">
          <h3 class="font-display text-xl font-medium text-ink">掌握度概览</h3>
          <p class="mt-1 text-xs text-ink-faint">按近 30 天练习正确率估算，越低越薄弱</p>
          <p v-if="accountReloading" class="mt-5 text-sm leading-6 text-ink-faint" role="status">正在加载…</p>
          <p v-else-if="masteryError" class="mt-4 text-[13px] text-danger" aria-live="polite">掌握度加载失败：{{ masteryError }} <button class="btn-soft h-8 px-3" @click="loadMastery">重试</button></p>
          <p v-else-if="!mastery.some(group => group.items.length)" class="mt-5 text-sm leading-6 text-ink-faint">近 30 天暂无练习数据，完成练习后可见。</p>
          <div v-else class="mt-5 space-y-6">
            <div v-for="g in mastery" :key="g.key">
              <div class="flex items-center gap-2">
                <span class="h-2 w-2 rounded-full" :class="subjectBg[g.key]" />
                <p class="text-sm font-medium" :class="subjectText[g.key]">{{ g.name }}</p>
              </div>
              <p v-if="!g.items.length" class="mt-3 text-sm text-ink-faint">暂无练习数据</p>
              <div v-else class="mt-3 space-y-3.5">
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
          <p v-if="accountReloading" class="card p-4 text-[13px] text-ink-faint" role="status">正在加载…</p>
          <p v-else-if="statsError" class="card p-4 text-[13px] text-danger" aria-live="polite">统计加载失败：{{ statsError }} <button class="btn-soft h-8 px-3" @click="loadStats">重试</button></p>
          <div v-else-if="stats" class="grid grid-cols-2 gap-4">
            <div v-for="s in statCards" :key="s.label" class="card p-4">
              <span class="grid h-8 w-8 place-items-center rounded-lg" :class="s.soft">
                <component :is="s.icon" class="h-4 w-4" :class="s.cls" />
              </span>
              <p class="mt-2.5 font-display text-3xl font-medium tabular-nums text-ink">{{ s.value }}</p>
              <p class="text-[15px] text-ink-soft">{{ s.label }}</p>
              <p class="mt-0.5 text-[13px] text-ink-faint">{{ s.sub }}</p>
            </div>
          </div>

          <StudyCalendar />
        </div>
      </div>
    </div>
    </Transition>
  </div>
</template>
