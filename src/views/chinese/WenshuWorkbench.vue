<script setup lang="ts">
import FilterResults from '@/components/FilterResults.vue'
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  BookMarked,
  BookOpenText,
  Download,
  FileText,
  Quote,
  ScanLine,
  Search,
  Sparkles,
  Upload,
  UserRound,
} from '@lucide/vue'
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'
import { useWenshuLibrary } from './wenshuApi'
import { goMaterials, goW } from './wenshuNav'
import { copyText, meState, mergeBackup, showToast, useWenshuMe } from './wenshuStore'
import { dailyText, dailyTextClipped, DAILY_NOTE_MAX, DAILY_TEXT_MAX } from './workbenchDaily'
import WenshuState from './WenshuState.vue'

const router = useRouter()
const { state: lib, ensure, reload } = useWenshuLibrary()
const { ensure: ensureMe } = useWenshuMe()

onMounted(() => {
  void ensure()
  void ensureMe()
})

const daySeed = computed(() => {
  const d = new Date()
  return d.getFullYear() * 372 + d.getMonth() * 31 + d.getDate()
})
const dailyOffset = ref(0)

const quote = computed(() => {
  const list = lib.data?.quotes ?? []
  if (!list.length) return null
  const i = ((daySeed.value + dailyOffset.value) % list.length + list.length) % list.length
  return list[i] ?? null
})
const dailyCard = computed(() => {
  const list = lib.data?.cards ?? []
  return list.length ? list[daySeed.value % list.length]! : null
})

const quoteExpanded = ref(false)
const cardExpanded = ref(false)

const query = ref('')
const searchOpen = ref(false)

const quickLinks = [
  { key: 'essays', title: '范文库', desc: '整篇精读，逐段看功能', icon: BookOpenText, go: () => goW(router, 'essays') },
  { key: 'passages', title: '语段赏析', desc: '精彩语段的骨架与仿写', icon: Quote, go: () => goW(router, 'passages') },
  { key: 'questions', title: '真题题库', desc: '真题、母题分类与可写角度', icon: FileText, go: () => goW(router, 'questions') },
  { key: 'langup', title: '语言升格', desc: '观点句与论证表达训练', icon: Sparkles, go: () => goW(router, 'langup') },
  { key: 'recap', title: '写作复盘', desc: '结构与语言的 AI 体检和改写', icon: ScanLine, go: () => goW(router, 'recap') },
  { key: 'history', title: '习作库', desc: '历次习作、批注与导出', icon: BookMarked, go: () => void router.push('/chinese/composition/essay?tab=history') },
]

const results = computed(() => {
  const q = query.value.trim()
  const data = lib.data
  if (!q || !data) return []
  const out: { key: string; kind: string; title: string; desc: string; go: () => void }[] = []
  data.essays.forEach((e) => {
    if (e.title.includes(q) || e.paras.join('').includes(q) || e.exam.includes(q)) {
      out.push({ key: `essay:${e.id}`, kind: '范文', title: e.title, desc: e.exam, go: () => goW(router, 'essays', { essay: e.id }) })
    }
  })
  data.cards.concat(meState.me.myCards).forEach((m) => {
    if ((m.title + m.text + (m.quote || '')).includes(q)) {
      out.push({ key: `material:${m.id}`, kind: '素材', title: m.title, desc: m.text.slice(0, 42), go: () => goMaterials(router, m.id) })
    }
  })
  data.passages.concat(meState.me.myPassages).forEach((p) => {
    if (p.text.includes(q)) {
      out.push({ key: `passage:${p.id}`, kind: '语段', title: p.text.slice(0, 24) + '……', desc: p.source, go: () => goW(router, 'passages', { pass: p.id }) })
    }
  })
  const questions = new Map(data.questions.map((question) => [question.id, question]))
  for (const edit of Object.values(meState.me.questionEdits)) questions.set(edit.id, edit)
  questions.forEach((s) => {
    if ((s.material + s.keywords.join('') + s.region).includes(q)) {
      out.push({ key: `question:${s.id}`, kind: '题目', title: `${s.year} ${s.region}`, desc: s.material.slice(0, 42), go: () => goW(router, 'questions', { question: s.id }) })
    }
  })
  return out.slice(0, 12)
})

function pick(result: { go: () => void }): void {
  searchOpen.value = false
  query.value = ''
  result.go()
}

function exportBackup(): void {
  const blob = new Blob([JSON.stringify(meState.me, null, 1)], { type: 'application/json' })
  const a = document.createElement('a')
  const d = new Date()
  const z = (n: number) => (n < 10 ? '0' + n : String(n))
  a.href = URL.createObjectURL(blob)
  a.download = `作文工作台备份-${d.getFullYear()}${z(d.getMonth() + 1)}${z(d.getDate())}.json`
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(a.href)
  showToast('已导出我的练习备份')
}

function importBackup(event: Event): void {
  const input = event.target as HTMLInputElement
  const file = input.files && input.files[0]
  if (!file) return
  const reader = new FileReader()
  reader.onload = () => {
    try {
      const ok = mergeBackup(JSON.parse(String(reader.result)))
      showToast(ok ? '导入完成，已并入当前练习数据' : '导入失败：备份内容为空或格式不符')
    } catch {
      showToast('导入失败：不是有效的备份文件')
    }
    input.value = ''
  }
  reader.readAsText(file)
}
</script>

<template>
  <div class="min-w-0">
    <StudyWorkspaceHeader
      class="mb-5"
      eyebrow="语文 · 作文工作台"
      title="作文工作台"
      description="范文、语段、素材、真题，随手取用"
      subject="chinese"
    />

    <WenshuState
      :loading="lib.loading && !lib.loaded"
      :error="lib.error && !lib.loaded ? lib.error : ''"
      :empty="lib.loaded && !lib.data?.essays.length && !lib.data?.cards.length"
      empty-title="书库还没有内容"
      empty-text="导入后显示范文与素材"
      @retry="reload"
    >
      <template #actions>
        <button type="button" class="btn-ghost" @click="reload">重新加载</button>
      </template>
    </WenshuState>

    <section class="relative mt-4" aria-label="全库搜索">
      <label for="wenshu-search" class="sr-only">全库搜索：人物、金句、题目</label>
      <div class="flex min-h-11 items-center gap-2 rounded-xl border border-line bg-surface px-3.5">
        <Search class="h-4 w-4 shrink-0 text-ink-faint" aria-hidden="true" />
        <input
          id="wenshu-search"
          v-model="query"
          class="min-w-0 flex-1 bg-transparent py-2.5 text-sm text-ink outline-hidden"
          placeholder="全库搜索：人物、金句、题目"
          autocomplete="off"
          @focus="searchOpen = true"
          @keydown.escape="searchOpen = false"
        />
      </div>
      <div v-if="searchOpen && query.trim()" class="card mt-2 overflow-hidden p-1.5">
        <p v-if="!results.length" class="p-3 text-sm text-ink-faint">没有结果。试试「偏爱」「苦难」「杭州一模」。</p>
        <FilterResults>
        <button
          v-for="r in results"
          :key="r.key"
          type="button"
          class="flex w-full items-baseline gap-2 rounded-lg px-3 py-2.5 text-left hover:bg-ink/[0.04]"
          @click="pick(r)"
        >
          <span class="chip shrink-0 border border-line text-ink-soft">{{ r.kind }}</span>
          <span class="min-w-0 flex-1">
            <b class="block break-words text-sm font-medium text-ink">{{ r.title }}</b>
            <span class="mt-0.5 block break-words text-xs text-ink-faint">{{ r.desc }}</span>
          </span>
        </button>
        </FilterResults>
      </div>
    </section>

    <template v-if="lib.data">
      <section class="card paper-workspace relative mt-5 overflow-hidden p-5 sm:p-6" aria-label="快捷入口">
        <p class="text-xs font-medium tracking-[0.18em] text-ink-faint">快 捷 入 口</p>
        <h2 class="mt-2 font-display text-2xl font-medium leading-snug text-ink">把「写得还行」<br class="hidden sm:block" />变成「每一步都有依据」</h2>
        <div class="mt-4 flex flex-wrap items-center gap-2">
          <RouterLink to="/chinese/composition/essay" class="btn-ink min-h-11">开始写作文</RouterLink>
          <RouterLink to="/chinese/practices" class="btn-ghost min-h-11">
            <UserRound class="h-4 w-4" aria-hidden="true" />我的练习
          </RouterLink>
        </div>
        <div class="mt-5 grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
          <button
            v-for="item in quickLinks"
            :key="item.key"
            type="button"
            class="group flex min-w-0 items-start gap-2.5 rounded-xl border border-line bg-surface px-3.5 py-3 text-left transition-colors hover:border-chinese/30 hover:bg-chinese/[0.04]"
            @click="item.go()"
          >
            <component :is="item.icon" class="mt-0.5 h-4 w-4 shrink-0 text-chinese" aria-hidden="true" />
            <span class="min-w-0">
              <b class="block break-words text-sm font-medium text-ink">{{ item.title }}</b>
              <span class="mt-0.5 block break-words text-xs leading-5 text-ink-faint">{{ item.desc }}</span>
            </span>
          </button>
        </div>
      </section>

      <div class="mt-5 grid items-stretch gap-4 lg:grid-cols-2">
        <section v-if="quote" class="card flex min-w-0 flex-col border-l-2 border-chinese p-5" aria-label="每日一言">
          <div class="flex items-baseline gap-2">
            <p class="text-xs font-medium tracking-[0.18em] text-chinese">每 日 一 言</p>
            <span class="chip border border-line text-ink-soft">{{ quote.k }}</span>
          </div>
          <div class="flex flex-1 flex-col">
            <p class="mt-3 min-h-[10rem] break-words font-display text-lg leading-8 text-ink">{{ dailyText(quote.t, quoteExpanded, DAILY_TEXT_MAX) }}</p>
            <p class="mt-1.5 text-xs text-ink-faint">{{ quote.a }}　{{ quote.s }}</p>
            <p class="mt-1.5 break-words text-xs leading-6 text-ink-faint">怎么用：{{ dailyText(quote.n, quoteExpanded, DAILY_NOTE_MAX) }}</p>
          </div>
          <div class="mt-3 flex flex-wrap gap-2">
            <button type="button" class="btn-ghost h-8" @click="dailyOffset++">换一句</button>
            <button type="button" class="btn-ghost h-8" @click="copyText(`${quote.t}——${quote.a}，${quote.s}`)">复制</button>
            <button
              v-if="dailyTextClipped(quote.t, DAILY_TEXT_MAX) || dailyTextClipped(quote.n, DAILY_NOTE_MAX)"
              type="button"
              class="btn-ghost h-8"
              :aria-expanded="quoteExpanded"
              @click="quoteExpanded = !quoteExpanded"
            >{{ quoteExpanded ? '收起' : '展开' }}</button>
          </div>
        </section>

        <section v-if="dailyCard" class="card flex min-w-0 flex-col border-l-2 border-warn p-5" aria-label="今日素材">
          <p class="text-xs font-medium tracking-[0.18em] text-ink-faint">今 日 素 材</p>
          <div class="flex flex-1 flex-col">
            <p class="mt-3 break-words font-display text-lg font-medium leading-8 text-ink">{{ dailyCard.title }}</p>
            <p class="mt-2 min-h-[10rem] break-words font-display text-lg leading-8 text-ink">{{ dailyText(dailyCard.text, cardExpanded, DAILY_TEXT_MAX) }}</p>
            <p v-if="dailyCard.usage" class="mt-1.5 break-words text-xs leading-6 text-ink-faint">适用：{{ dailyText(dailyCard.usage, cardExpanded, DAILY_NOTE_MAX) }}</p>
          </div>
          <div class="mt-3 flex flex-wrap gap-2">
            <button type="button" class="btn-ghost h-8" @click="goMaterials(router, dailyCard.id)">看这张卡</button>
            <button type="button" class="btn-ghost h-8" @click="goW(router, 'practice', { card: dailyCard.id })">试配一段</button>
            <button
              v-if="dailyTextClipped(dailyCard.text, DAILY_TEXT_MAX) || (dailyCard.usage && dailyTextClipped(dailyCard.usage, DAILY_NOTE_MAX))"
              type="button"
              class="btn-ghost h-8"
              :aria-expanded="cardExpanded"
              @click="cardExpanded = !cardExpanded"
            >{{ cardExpanded ? '收起' : '展开' }}</button>
          </div>
        </section>
      </div>
    </template>

    <div class="mt-5 flex flex-wrap items-center gap-2">
      <button type="button" class="btn-ghost" @click="exportBackup"><Download class="h-4 w-4" aria-hidden="true" />导出我的练习备份</button>
      <label class="btn-ghost cursor-pointer">
        <Upload class="h-4 w-4" aria-hidden="true" />导入备份
        <input type="file" accept=".json,application/json" class="hidden" @change="importBackup" />
      </label>
      <RouterLink to="/chinese/composition/essay?tab=history" class="btn-ghost"><BookMarked class="h-4 w-4" aria-hidden="true" />查看习作库</RouterLink>
      <button type="button" class="btn-ghost" @click="goW(router, 'recap')"><ScanLine class="h-4 w-4" aria-hidden="true" />写作复盘</button>
      <button type="button" class="btn-ghost" @click="goW(router, 'passages')"><Quote class="h-4 w-4" aria-hidden="true" />语段赏析</button>
    </div>
  </div>
</template>
