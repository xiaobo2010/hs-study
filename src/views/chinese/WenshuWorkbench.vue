<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowRight,
  BookMarked,
  Brain,
  Download,
  FileText,
  ListTree,
  MessagesSquare,
  PenLine,
  Quote,
  ScanLine,
  Search,
  Sparkles,
  Target,
  Upload,
  UserRound,
} from 'lucide-vue-next'
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'
import { useWenshuLibrary } from './wenshuApi'
import { goW } from './wenshuNav'
import { copyText, meState, mergeBackup, showToast, useWenshuMe } from './wenshuStore'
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
const dailyPassage = computed(() => {
  const list = lib.data?.passages ?? []
  return list.length ? list[daySeed.value % list.length]! : null
})
const dailyCard = computed(() => {
  const list = lib.data?.cards ?? []
  return list.length ? list[daySeed.value % list.length]! : null
})

const stats = computed(() => [
  { n: lib.data?.essays.length ?? 0, label: '范文' },
  { n: lib.data?.passages.length ?? 0, label: '语段' },
  { n: lib.data?.cards.length ?? 0, label: '素材卡' },
  { n: lib.data?.questions.length ?? 0, label: '真题' },
])

const mineCount = computed(() => {
  const me = meState.me
  let n = 0
  Object.values(me.langup.hist).forEach((list) => { n += list.length })
  Object.values(me.drafts.passNotes).forEach((t) => { if (t.trim().length > 10) n++ })
  Object.values(me.drafts.practiceBlocks).forEach((blocks) => {
    if (Object.values(blocks).some((t) => String(t || '').trim())) n++
  })
  return n
})

const entries = [
  { key: 'practice', title: '母题练习', description: '选一道题，写分论点，配素材，成一段。', icon: Target },
  { key: 'cards', title: '素材卡', description: '人物、理论、名言、诗歌、现象，全部可检索可配段。', icon: MessagesSquare },
  { key: 'essays', title: '范文库', description: '整篇精读，逐段标注功能与批注。', icon: BookMarked },
  { key: 'rewrite', title: '片段修改', description: '先做形式体检，再让 AI 改写。', icon: PenLine },
  { key: 'langup', title: '语言升格', description: '一句平淡话，几个精确词，重写成一段。', icon: Sparkles },
] as const

const toolEntries = [
  { to: '/chinese/composition/essay', title: '作文批改', description: '全文逐段批注、分项评价与真实评分。', icon: FileText },
  { to: '/chinese/composition/outline', title: '写作大纲', description: '中心论点与分论点，生成大纲或评判框架。', icon: ListTree },
  { to: '/chinese/composition/essay?tab=history', title: '习作库', description: '历次习作、版本对比、PDF 导出。', icon: BookMarked },
  { to: '/chinese/materials', title: '素材库 · AI', description: 'AI 生成素材、来源核实，进服务端素材库。', icon: MessagesSquare },
] as const

const query = ref('')
const searchOpen = ref(false)

const results = computed(() => {
  const q = query.value.trim()
  const data = lib.data
  if (!q || !data) return []
  const out: { kind: string; title: string; desc: string; go: () => void }[] = []
  data.essays.forEach((e) => {
    if (e.title.includes(q) || e.paras.join('').includes(q) || e.exam.includes(q)) {
      out.push({ kind: '范文', title: e.title, desc: e.exam, go: () => goW(router, 'essays', { essay: e.id }) })
    }
  })
  data.cards.concat(meState.me.myCards).forEach((m) => {
    if ((m.title + m.text + (m.quote || '')).includes(q)) {
      out.push({ kind: '素材', title: m.title, desc: m.text.slice(0, 42), go: () => goW(router, 'cards', { card: m.id }) })
    }
  })
  data.passages.concat(meState.me.myPassages).forEach((p) => {
    if (p.text.includes(q)) {
      out.push({ kind: '语段', title: p.text.slice(0, 24) + '……', desc: p.source, go: () => goW(router, 'passages', { pass: p.id }) })
    }
  })
  data.questions.concat(Object.values(meState.me.questionEdits)).forEach((s) => {
    if ((s.material + s.keywords.join('') + s.region).includes(q)) {
      out.push({ kind: '题目', title: `${s.year} ${s.region}`, desc: s.material.slice(0, 42), go: () => goW(router, 'questions', { question: s.id }) })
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
      showToast(ok ? '导入完成，已并入我的练习' : '导入失败：备份里没有可识别的数据')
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
      eyebrow="语文 · 作文辅导"
      title="作文辅导工作台"
      description="先理清想法，再落笔成文。范文、语段、素材、真题全部可检索，写的过程中随手取用。"
      subject="chinese"
    />

    <WenshuState
      :loading="lib.loading && !lib.loaded"
      :error="lib.error && !lib.loaded ? lib.error : ''"
      :empty="lib.loaded && !lib.data?.essays.length && !lib.data?.cards.length"
      empty-title="书库还没有内容"
      empty-text="书库内容导入完成后，这里会出现范文、语段、素材卡与真题。"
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
          class="min-w-0 flex-1 bg-transparent py-2.5 text-sm text-ink outline-none"
          placeholder="全库搜索：人物、金句、题目"
          autocomplete="off"
          @focus="searchOpen = true"
          @keydown.escape="searchOpen = false"
        />
      </div>
      <div v-if="searchOpen && query.trim()" class="card mt-2 overflow-hidden p-1.5">
        <p v-if="!results.length" class="p-3 text-sm text-ink-faint">没有结果。试试「偏爱」「苦难」「杭州一模」。</p>
        <button
          v-for="(r, i) in results"
          :key="i"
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
      </div>
    </section>

    <div class="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      <button
        v-for="entry in entries"
        :key="entry.key"
        type="button"
        class="card group flex min-h-36 min-w-0 flex-col items-start p-5 text-left transition-shadow hover:shadow-pop"
        @click="goW(router, entry.key)"
      >
        <component :is="entry.icon" class="mb-2 h-5 w-5 text-chinese" aria-hidden="true" />
        <h3 class="font-display text-xl font-medium text-ink">{{ entry.title }}</h3>
        <p class="mb-3 mt-1 break-words text-sm leading-6 text-ink-soft">{{ entry.description }}</p>
        <span class="mt-auto inline-flex items-center gap-1.5 text-sm font-medium text-chinese">
          进入 <ArrowRight class="h-4 w-4 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
        </span>
      </button>
    </div>

    <div class="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      <RouterLink
        v-for="entry in toolEntries"
        :key="entry.to"
        :to="entry.to"
        class="card flex min-w-0 flex-col p-4 transition-shadow hover:shadow-pop"
      >
        <component :is="entry.icon" class="mb-1.5 h-4 w-4 text-chinese" aria-hidden="true" />
        <h3 class="font-display text-lg font-medium text-ink">{{ entry.title }}</h3>
        <p class="mt-1 break-words text-xs leading-6 text-ink-soft">{{ entry.description }}</p>
      </RouterLink>
    </div>

    <template v-if="lib.data">
      <section class="card paper-workspace relative mt-5 overflow-hidden p-5 sm:p-6" aria-label="书库概览">
        <p class="text-xs font-medium tracking-[0.18em] text-ink-faint">高 分 作 文 · 书 库 概 览</p>
        <h2 class="mt-2 font-display text-2xl font-medium leading-snug text-ink">把「写得还行」<br class="hidden sm:block" />变成「每一步都有依据」</h2>
        <div class="mt-4 flex flex-wrap gap-x-8 gap-y-3">
          <div v-for="s in stats" :key="s.label">
            <b class="font-display text-2xl font-medium tabular-nums text-chinese">{{ s.n }}</b>
            <span class="ml-1.5 text-xs text-ink-faint">{{ s.label }}</span>
          </div>
          <div class="ml-auto flex flex-wrap items-center gap-2">
            <RouterLink to="/chinese/composition/essay" class="btn-ink min-h-11">开始写作文</RouterLink>
            <button type="button" class="btn-ghost min-h-11" @click="goW(router, 'mine')">
              <UserRound class="h-4 w-4" aria-hidden="true" />我的练习 · 已存 {{ mineCount }} 份
            </button>
          </div>
        </div>
      </section>

      <div class="mt-5 grid items-start gap-4 lg:grid-cols-3">
        <section v-if="quote" class="card min-w-0 border-l-2 border-chinese p-5" aria-label="每日一言">
          <div class="flex items-baseline gap-2">
            <p class="text-xs font-medium tracking-[0.18em] text-chinese">每 日 一 言</p>
            <span class="chip border border-line text-ink-soft">{{ quote.k }}</span>
          </div>
          <p class="mt-3 break-words font-display text-lg leading-8 text-ink">{{ quote.t }}</p>
          <p class="mt-1.5 text-xs text-ink-faint">{{ quote.a }}　{{ quote.s }}</p>
          <p class="mt-2.5 break-words text-sm leading-7 text-ink-soft">怎么用：{{ quote.n }}</p>
          <div class="mt-3 flex flex-wrap gap-2">
            <button type="button" class="btn-ghost h-8" @click="dailyOffset++">换一句</button>
            <button type="button" class="btn-ghost h-8" @click="copyText(`${quote.t}——${quote.a}，${quote.s}`)">复制</button>
          </div>
        </section>

        <section v-if="dailyPassage" class="card min-w-0 p-5" aria-label="今日语段">
          <p class="text-xs font-medium tracking-[0.18em] text-ink-faint">今 日 语 段</p>
          <p class="mt-3 break-words text-[15px] leading-7 text-ink-soft">{{ dailyPassage.text.slice(0, 150) }}{{ dailyPassage.text.length > 150 ? '……' : '' }}</p>
          <p class="mt-2 text-xs text-ink-faint">—— {{ dailyPassage.source }} · {{ (dailyPassage.skill || []).slice(0, 3).join('／') }}</p>
          <div class="mt-3 flex flex-wrap gap-2">
            <button type="button" class="btn-ghost h-8" @click="goW(router, 'passages', { pass: dailyPassage.id })">看骨架与仿写</button>
            <button type="button" class="btn-ghost h-8" @click="copyText(dailyPassage.text)">复制</button>
          </div>
        </section>

        <section v-if="dailyCard" class="card min-w-0 border-l-2 border-warn p-5" aria-label="今日素材">
          <p class="text-xs font-medium tracking-[0.18em] text-ink-faint">今 日 素 材</p>
          <p class="mt-3 break-words font-display text-lg font-medium text-ink">{{ dailyCard.title }}</p>
          <p class="mt-2 break-words text-sm leading-7 text-ink-soft">{{ dailyCard.text.slice(0, 110) }}{{ dailyCard.text.length > 110 ? '……' : '' }}</p>
          <p v-if="dailyCard.usage" class="mt-2 break-words text-xs leading-6 text-ink-faint">适用：{{ dailyCard.usage.split('；')[0] }}</p>
          <div class="mt-3 flex flex-wrap gap-2">
            <button type="button" class="btn-ghost h-8" @click="goW(router, 'cards', { card: dailyCard.id })">看这张卡</button>
            <button type="button" class="btn-ghost h-8" @click="goW(router, 'practice', { card: dailyCard.id })">试配一段</button>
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
      <button type="button" class="btn-ghost" @click="goW(router, 'cognition')"><Brain class="h-4 w-4" aria-hidden="true" />高分认知</button>
      <button type="button" class="btn-ghost" @click="goW(router, 'parse')"><ScanLine class="h-4 w-4" aria-hidden="true" />范式解析</button>
      <button type="button" class="btn-ghost" @click="goW(router, 'passages')"><Quote class="h-4 w-4" aria-hidden="true" />优秀语段</button>
    </div>
  </div>
</template>
