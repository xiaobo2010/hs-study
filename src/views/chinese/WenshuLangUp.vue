<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Sparkles, UserRound } from 'lucide-vue-next'
import { brief, count, splitSent, typeName } from './wenshuEngine'
import { useWenshuLibrary } from './wenshuApi'
import { buildLangUpReference, composeReviewPrompt, stableReviewKey } from './wenshuAi'
import { goMaterials, goW } from './wenshuNav'
import { copyText, fmtDay, showToast, useWenshuMe } from './wenshuStore'
import { usePracticeSaver } from './wenshuPracticeSave'
import { useAuthStore } from '@/stores/auth'
import { useCoachStore, type CoachContext } from '@/stores/coach'
import type { WenshuDrill, WenshuLexiconItem } from './wenshuTypes'
import WenshuAiReview from './WenshuAiReview.vue'
import WenshuState from './WenshuState.vue'

const route = useRoute()
const router = useRouter()
const { state: lib, ensure, reload } = useWenshuLibrary()
const { me, ensure: ensureMe, mutate } = useWenshuMe()
const practice = usePracticeSaver()
const coach = useCoachStore()
const auth = useAuthStore()

const lexCat = ref('')
const lexKw = ref('')
const showDemo = ref(false)
const sel = ref(-1)
const noteEdit = ref(false)
const noteText = ref('')
const savingDraft = ref(false)
const starBusy = ref('')
const reviewOpen = ref(false)
const reviewKey = ref('')
const reviewBody = ref('')
const adoptedPrev = ref('')
const isWide = ref(false)
let wideQuery: MediaQueryList | null = null

function syncWide(): void {
  isWide.value = wideQuery?.matches ?? false
}

onMounted(() => {
  void ensure()
  void ensureMe()
  if (typeof window.matchMedia === 'function') {
    wideQuery = window.matchMedia('(min-width: 1280px)')
    wideQuery.addEventListener('change', syncWide)
    syncWide()
  }
})

onBeforeUnmount(() => {
  wideQuery?.removeEventListener('change', syncWide)
})

const tab = computed({
  get: () => me.langup.tab,
  set: (v: 'drill' | 'lex') => { mutate((m) => { m.langup.tab = v }) },
})

const drills = computed<WenshuDrill[]>(() => (lib.data?.drills ?? []).filter((d) => d.genre === 'argumentative'))
const cards = computed(() => [...(lib.data?.cards ?? []), ...(me.myCards ?? [])])

const current = computed<WenshuDrill | null>(() => {
  const list = drills.value
  if (!list.length) return null
  const idx = me.langup.idx >= 0 && me.langup.idx < list.length ? me.langup.idx : 0
  return list[idx] ?? null
})

const drillCards = computed(() => {
  const d = current.value
  if (!d) return []
  return d.cardIds.map((id) => cards.value.find((c) => c.id === id)).filter((c): c is NonNullable<typeof c> => !!c)
})

const lexicon = computed<WenshuLexiconItem[]>(() => lib.data?.lexicon ?? [])

function lexWord(w: string): WenshuLexiconItem | null {
  return lexicon.value.find((x) => x.w === w) ?? null
}

const lexList = computed(() => {
  let out = lexicon.value.slice()
  if (lexCat.value) out = out.filter((w) => w.cat === lexCat.value)
  const k = lexKw.value.trim()
  if (k) {
    out = out.filter((w) => (w.w + w.gloss + w.bad + w.good + w.note).includes(k))
    out.sort((a, b) => {
      const rank = (x: WenshuLexiconItem) => (x.w === k ? 0 : x.w.includes(k) ? 1 : 2)
      return rank(a) - rank(b)
    })
  }
  return out
})

const lexGroups = computed(() => {
  const cats = lib.data?.lexcats ?? []
  return cats.map((c) => ({ c, n: lexicon.value.filter((w) => w.cat === c).length }))
})

const draft = computed({
  get: () => (current.value ? me.langup.draft[current.value.id] ?? '' : ''),
  set: (v: string) => {
    const d = current.value
    if (d) mutate((m) => { m.langup.draft[d.id] = v })
  },
})

const history = computed(() => {
  if (!current.value) return []
  return (me.langup.hist[current.value.id] ?? []).filter((entry) => entry.genre === 'argumentative')
})
const lastVersion = computed(() => (history.value.length ? history.value[history.value.length - 1]! : null))

const demoSents = computed(() => (current.value ? splitSent(current.value.demo) : []))

function markOf(i: number): { u?: number; h?: number; note?: string } {
  const d = current.value
  if (!d) return {}
  return me.langup.marks[d.id]?.[String(i)] ?? {}
}

const notesList = computed(() => {
  const d = current.value
  if (!d) return [] as { i: number; no: number; t: string; note: string }[]
  const all = me.langup.marks[d.id] ?? {}
  const keys = Object.keys(all).map(Number).filter((k) => all[String(k)]?.note).sort((a, b) => a - b)
  return keys.map((k, idx) => ({ i: k, no: idx + 1, t: demoSents.value[k] || '', note: all[String(k)]!.note! }))
})

function starIdx(i: number): number {
  const d = current.value
  if (!d) return -1
  return me.langup.star.findIndex((s) => s.id === d.id && s.i === i && s.genre === 'argumentative')
}

const starPending = computed(() => !!starBusy.value)

const usedWords = computed(() => {
  const d = current.value
  if (!d) return []
  return d.words.filter((w) => d.demo.includes(w))
})

function nextDrill(): void {
  const list = drills.value
  if (!list.length) return
  let idx = me.langup.idx
  if (list.length > 1) {
    let guard = 0
    do {
      idx = Math.floor(Math.random() * list.length)
      guard++
    } while (idx === me.langup.idx && guard < 40)
  }
  mutate((m) => { m.langup.idx = idx; m.langup.touched = 1 })
  showDemo.value = false
  sel.value = -1
  noteEdit.value = false
}

function openDrill(id: string): void {
  const idx = drills.value.findIndex((d) => d.id === id)
  if (idx < 0) {
    showToast('这组练习已不在书库里')
    return
  }
  mutate((m) => { m.langup.idx = idx; m.langup.tab = 'drill' })
  showDemo.value = true
  sel.value = -1
}

function showDemoPanel(): void {
  const d = current.value
  if (!d) return
  if (!me.langup.seen.includes(d.id)) {
    mutate((m) => { m.langup.seen.push(d.id) })
  }
  showDemo.value = true
}

function pickSent(i: number): void {
  sel.value = sel.value === i ? -1 : i
  noteEdit.value = false
}

function toggleMark(kind: 'u' | 'h'): void {
  const d = current.value
  if (!d || sel.value < 0) return
  mutate((m) => {
    if (!m.langup.marks[d.id]) m.langup.marks[d.id] = {}
    const key = String(sel.value)
    const cur = m.langup.marks[d.id]![key] ?? {}
    cur[kind] = cur[kind] ? 0 : 1
    m.langup.marks[d.id]![key] = cur
  })
}

function saveNote(): void {
  const d = current.value
  if (!d || sel.value < 0) return
  const txt = noteText.value.trim()
  mutate((m) => {
    if (!m.langup.marks[d.id]) m.langup.marks[d.id] = {}
    const key = String(sel.value)
    const cur = m.langup.marks[d.id]![key] ?? {}
    if (txt) cur.note = txt
    else delete cur.note
    m.langup.marks[d.id]![key] = cur
  })
  noteEdit.value = false
  showToast(txt ? '批注已存' : '批注已清空')
}

async function toggleStar(): Promise<void> {
  const d = current.value
  const i = sel.value
  if (!d || i < 0) return
  const sentence = demoSents.value[i] || ''
  if (!sentence.trim()) return
  if (starBusy.value) return
  const k = starIdx(i)
  starBusy.value = `${d.id}:${i}`
  try {
    if (k >= 0) {
      const entry = me.langup.star[k]!
      const result = await practice.removeCollection(entry.practiceId!)
      if (result.status === 'stale') return
      if (result.status === 'failed') {
        showToast(`取消收藏失败：${result.error}`)
        return
      }
      mutate((m) => {
        const idx = m.langup.star.findIndex((s) => s.id === d.id && s.i === i && s.genre === 'argumentative')
        if (idx >= 0) m.langup.star.splice(idx, 1)
      })
      showToast('已取消收藏')
    } else {
      const result = await practice.save({
        title: `摘句 · ${(d.skill || '议论升格').slice(0, 18)}`,
        kind: 'collection',
        content: sentence,
        source: `langup:${d.id}#${i}`,
        metadata: {
          sourceType: 'langup-sentence',
          drillId: d.id,
          sentenceIndex: i,
          genre: 'argumentative',
        },
      })
      if (result.status === 'stale') return
      if (result.status === 'failed') {
        showToast(`收藏失败：${result.error}`)
        return
      }
      mutate((m) => {
        if (m.langup.star.some((s) => s.id === d.id && s.i === i && s.genre === 'argumentative')) return
        m.langup.star.unshift({
          id: d.id,
          i,
          t: sentence,
          at: Date.now(),
          genre: 'argumentative',
          practiceId: result.practice.id,
        })
      })
      showToast('已收藏到我的练习')
    }
  } finally {
    starBusy.value = ''
  }
}

async function pushVersion(final: boolean): Promise<void> {
  const d = current.value
  if (!d || savingDraft.value) return
  const snapshotDraft = me.langup.draft[d.id] ?? ''
  const txt = snapshotDraft.trim()
  if (txt.length < 8) {
    showToast('先写一点再存')
    return
  }
  savingDraft.value = true
  try {
    const result = await practice.save({
      title: `语言升格 · ${d.plain.slice(0, 18)}`,
      kind: 'language',
      content: txt,
      source: `langup:${d.id}`,
      metadata: {
        sourceType: 'langup',
        drillId: d.id,
        words: d.words,
        genre: 'argumentative',
      },
    })
    if (result.status === 'stale') return
    if (result.status === 'failed') {
      showToast(`保存失败：${result.error}`)
      return
    }
    mutate((m) => {
      m.langup.hist[d.id] = [{
        t: txt,
        at: Date.now(),
        genre: 'argumentative',
        practiceId: result.practice.id,
      }]
      if (final && (m.langup.draft[d.id] ?? '') === snapshotDraft) m.langup.draft[d.id] = ''
    })
    showToast(final ? '已保存，开始写下一版' : '已保存到我的练习')
  } finally {
    savingDraft.value = false
  }
}

function sendToDiagnose(): void {
  const d = current.value
  if (!d) return
  const txt = (me.langup.draft[d.id] || '').trim()
  if (count(txt) < 30) {
    showToast('先写几句再去诊断')
    return
  }
  mutate((m) => { m.drafts.rewrite = txt })
  goW(router, 'rewrite', { from: 'langup:' + d.id })
  showToast('已带入片段修改')
}

const reviewReference = computed(() => {
  const d = current.value
  if (!d) return ''
  const lexicon = d.words
    .map((w) => lexWord(w))
    .filter((item): item is WenshuLexiconItem => item !== null)
  return buildLangUpReference({
    plain: d.plain,
    words: d.words,
    draft: draft.value,
    lexicon,
  })
})

const reviewBodyText = computed(() => {
  const d = current.value
  if (!d) return ''
  return `原句：${d.plain}\n我的稿：\n${draft.value.trim() || '（还没写）'}`
})

const reviewContext = computed<CoachContext>(() => ({
  subject: 'chinese',
  title: '议论文语言升格评审',
  source: `wenshu:langup:${reviewKey.value || 'pending'}`,
}))

function openReview(): void {
  const d = current.value
  if (!d) return
  const key = stableReviewKey(`langup:${d.id}`, draft.value)
  reviewBody.value = draft.value
  reviewKey.value = key
  if (isWide.value) {
    reviewOpen.value = true
    const plan = composeReviewPrompt('langup', '请先评价，再给一版升格稿。', reviewBodyText.value, reviewReference.value)
    if (plan.needsConfirm) showToast('评审面板已打开；当前原句与我的稿超长，发送时会要求先精简')
    else if (plan.referenceTruncated) showToast('词库参考已按 2000 字预算截短，消息内会注明')
    return
  }
  const plan = composeReviewPrompt('langup', '请先评价，再给一版升格稿。', reviewBodyText.value, reviewReference.value)
  if (plan.needsConfirm) {
    showToast(`原句与我的稿共 ${plan.bodyTotal} 字，无法完整放进单条 2000 字消息；请先精简`)
    return
  }
  reviewOpen.value = true
  void coach.openDrawerConversation({
    subject: 'chinese',
    title: '议论文语言升格评审',
    source: `wenshu:langup:${key}`,
  }, plan.prompt)
  showToast(plan.referenceTruncated
    ? '已在右下角预填升格消息（词库参考已截短并注明），确认后才会发送'
    : '已在右下角预填升格消息，确认后才会发送')
}

function closeOwnDrawer(): void {
  if (coach.drawerOpen && (coach.activeConversation?.context?.source ?? '').startsWith('wenshu:langup:')) coach.closeDrawer()
}

function adoptAi(text: string): void {
  const next = text.trim()
  if (!next) return
  adoptedPrev.value = draft.value
  draft.value = next
  reviewOpen.value = false
  closeOwnDrawer()
  showToast('已采纳到我的稿；可点「恢复采纳前」撤回')
}

function undoAdopt(): void {
  if (!adoptedPrev.value) return
  draft.value = adoptedPrev.value
  adoptedPrev.value = ''
  closeOwnDrawer()
  showToast('已恢复到采纳前的我的稿')
}

const seenCount = computed(() => me.langup.seen.length)

watch(() => route.query.drill, (id) => {
  if (typeof id === 'string' && id) openDrill(id)
}, { immediate: true })

watch(current, () => {
  showDemo.value = false
  sel.value = -1
  noteEdit.value = false
  reviewOpen.value = false
  reviewKey.value = ''
  reviewBody.value = ''
  adoptedPrev.value = ''
  if (coach.drawerOpen && (coach.activeConversation?.context?.source ?? '').startsWith('wenshu:langup:')) coach.closeDrawer()
})

watch(draft, (next) => {
  if (reviewOpen.value && next !== reviewBody.value) {
    const conv = coach.activeConversation
    const ours = (conv?.context?.source ?? '').startsWith('wenshu:langup:')
    if (!ours || (conv?.messages.length ?? 0) === 0) {
      reviewBody.value = next
      return
    }
    reviewOpen.value = false
    closeOwnDrawer()
    showToast('我的稿在评审开始后改过，AI 评审已关闭；重新打开会开新会话，避免旧片段混入')
  }
})

watch(isWide, (wide) => {
  if (!reviewOpen.value) return
  reviewOpen.value = false
  closeOwnDrawer()
  showToast(wide
    ? '已切到宽屏；请重新打开评审面板'
    : '已切到窄屏；请用右下角助手继续')
})

watch(() => auth.user?.id, () => {
  reviewOpen.value = false
  reviewKey.value = ''
  reviewBody.value = ''
  adoptedPrev.value = ''
})
</script>

<template>
  <div class="min-w-0">
    <WenshuState
      :loading="lib.loading && !lib.loaded"
      :error="lib.error && !lib.loaded ? lib.error : ''"
      :empty="lib.loaded && !drills.length && !lexicon.length"
      empty-title="练习还没装进来"
      empty-text="书库导入完成后，这里会出现议论升格练习与词库。"
      @retry="reload"
    />

    <template v-if="lib.loaded">
      <div class="mb-4 flex flex-wrap items-center gap-1.5">
        <button type="button" class="chip border" :class="tab === 'drill' ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'" @click="tab = 'drill'">论证表达 <span class="opacity-60">{{ drills.length }}</span></button>
        <button type="button" class="chip border" :class="tab === 'lex' ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'" @click="tab = 'lex'">词库 <span class="opacity-60">{{ lexicon.length }}</span></button>
        <RouterLink to="/library?tab=practice" class="chip border border-line text-ink-soft"><UserRound class="h-3.5 w-3.5" aria-hidden="true" />我的练习</RouterLink>
        <span class="ml-auto self-center text-xs text-ink-faint">议论文 · 论证表达：把观点、概念、因果与边界说清楚，稿子存进「我的练习」</span>
      </div>

      <template v-if="tab === 'drill'">
        <div v-if="!current" class="card p-8 text-center text-[15px] text-ink-faint">练习还没装进来。</div>
        <div v-else class="grid gap-4 xl:grid-cols-2">
          <section class="card paper-workspace min-w-0 p-4 sm:p-5" aria-label="本轮任务">
            <p class="text-xs font-medium tracking-[0.18em] text-ink-faint">本 轮 议 题 句</p>
            <p class="mt-2.5 break-words font-display text-lg leading-8 text-ink">{{ current.plain }}</p>
            <p class="mt-3 break-words text-sm leading-7 text-ink-soft">写一段 120—240 字，至少用一个下面的词：先界定概念或条件，再分析因果，必要时补出适用边界，别只把原句拉长。</p>

            <p class="mt-5 text-xs font-medium tracking-[0.18em] text-ink-faint">本 轮 可 用 的 词</p>
            <div class="mt-2 space-y-1.5">
              <div v-for="w in current.words" :key="w" class="flex flex-wrap items-baseline gap-2">
                <button v-if="lexWord(w)" type="button" class="font-display text-base font-medium text-chinese underline-offset-4 hover:underline" @click="lexKw = w; tab = 'lex'">{{ w }}</button>
                <span v-else class="font-display text-base font-medium text-ink">{{ w }}</span>
                <span v-if="lexWord(w)" class="min-w-0 break-words text-xs leading-5 text-ink-faint">{{ lexWord(w)!.gloss }}</span>
              </div>
            </div>

            <div v-if="drillCards.length" class="mt-5">
              <p class="text-xs font-medium tracking-[0.18em] text-ink-faint">本 轮 素 材 · {{ drillCards.length }} 张</p>
              <div class="mt-2 space-y-2">
                <div v-for="c in drillCards" :key="c.id" class="rounded-xl bg-ink/[0.03] p-3">
                  <button type="button" class="break-words text-sm font-medium text-ink underline-offset-4 hover:underline" @click="goMaterials(router, c.id)">{{ c.title }} <span class="text-xs text-ink-faint">（{{ typeName(c.type) }}）</span></button>
                  <p class="mt-1 break-words text-xs leading-6 text-ink-faint">{{ brief(c.text, 62) }}</p>
                </div>
              </div>
            </div>

            <div class="mt-5 flex flex-wrap items-center gap-2">
              <button type="button" class="btn-ghost h-9" @click="nextDrill">换一组</button>
              <button type="button" class="btn-ghost h-9" @click="showDemoPanel">{{ me.langup.seen.includes(current.id) ? '再看示例' : '看示例' }}</button>
              <span class="ml-auto text-xs text-ink-faint">已看 {{ seenCount }} / {{ drills.length }} 组</span>
            </div>
          </section>

          <div class="min-w-0 space-y-4">
          <section class="card flex min-w-0 flex-col overflow-hidden p-4 pb-0 sm:p-5 sm:pb-0" aria-label="我的议论升格">
            <div class="flex items-baseline justify-between">
              <b class="font-display text-lg font-medium text-ink">我的议论升格</b>
              <span class="text-xs tabular-nums text-ink-faint">{{ count(draft) }} 字 · 建议 120—240 字</span>
            </div>
            <div v-if="lastVersion" class="mt-2 rounded-xl bg-ink/[0.03] p-3">
              <details>
                <summary class="cursor-pointer text-xs text-ink-soft">上一稿 · {{ count(lastVersion.t) }} 字 · {{ fmtDay(lastVersion.at) }}（对照）</summary>
                <p class="mt-2 break-words whitespace-pre-wrap text-sm leading-7 text-ink-soft">{{ lastVersion.t }}</p>
              </details>
            </div>
            <label for="cw-input" class="sr-only">我的议论升格</label>
            <textarea
              id="cw-input"
              v-model="draft"
              rows="9"
              class="input mt-2 mb-4 block resize-y !text-base sm:min-h-[15rem]"
              :placeholder="`用上「${current.words[0] || ''}」${current.words[1] ? '或「' + current.words[1] + '」' : ''}，把这句话展开成一段议论：界定核心概念，说明因果或条件，指出适用边界，把判断推到可检验处。`"
            />
            <div class="mt-auto -mx-4 border-t border-line bg-ink/[0.03] sm:-mx-5" role="group" aria-label="这一稿可以做什么">
              <div class="grid grid-cols-2 gap-px bg-line sm:grid-cols-3">
                <button type="button" class="h-11 whitespace-nowrap px-2 text-sm text-ink-soft transition-colors hover:bg-ink/[0.05]" @click="showDemoPanel">写完看示例</button>
                <button type="button" class="h-11 whitespace-nowrap px-2 text-sm text-ink-soft transition-colors hover:bg-ink/[0.05] disabled:opacity-40" :disabled="savingDraft" @click="pushVersion(false)">{{ savingDraft ? '保存中…' : '保存到我的练习' }}</button>
                <button type="button" class="h-11 whitespace-nowrap px-2 text-sm text-ink-soft transition-colors hover:bg-ink/[0.05] disabled:opacity-40" :disabled="savingDraft" @click="pushVersion(true)">{{ savingDraft ? '保存中…' : '保存并再写一版' }}</button>
                <button type="button" class="h-11 whitespace-nowrap px-2 text-sm text-ink-soft transition-colors hover:bg-ink/[0.05]" @click="sendToDiagnose">送去修改</button>
                <button type="button" class="h-11 whitespace-nowrap px-2 text-sm text-ink-soft transition-colors hover:bg-ink/[0.05] disabled:opacity-40" :disabled="!draft.trim()" @click="copyText(draft, '仿写已复制')">复制</button>
                <button type="button" class="h-11 whitespace-nowrap px-2 text-sm font-medium text-chinese transition-colors hover:bg-chinese/[0.06]" @click="openReview">AI 评审升格</button>
              </div>
              <p class="border-t border-line px-4 py-2 text-xs leading-5 text-ink-faint">
                点「AI 评审升格」不会自动发送：桌面端在右栏打开评审，窄屏会在右下角预填消息，确认后才会发出。
                发送后原句、我的稿和词库参考会传到服务端并进入会话历史；模型与思考强度用现有设置栏，记忆检索沿用「资料与记忆」的现有开关。词库释义只作参考，可能不适用于本句。
              </p>
            </div>
          </section>

          <WenshuAiReview
            v-if="reviewOpen"
            :context="reviewContext"
            :body="reviewBodyText"
            :reference="reviewReference"
            mode="langup"
            :context-key="reviewKey"
            :drawer="!isWide"
            adopt-label="采纳到我的稿"
            :can-undo="!!adoptedPrev"
            @adopt="adoptAi"
            @undo="undoAdopt"
            @reset="adoptedPrev = ''"
          />

          <section v-if="adoptedPrev" class="card min-w-0 p-4 sm:p-5" aria-label="已采纳 AI 升格稿">
            <div class="flex flex-wrap items-baseline gap-2">
              <b class="font-display text-lg font-medium text-ink">已采纳 AI 升格稿</b>
              <span class="chip border border-chinese/30 bg-chinese/[0.06] text-chinese">人工确认</span>
            </div>
            <p class="mt-2 break-words text-sm leading-7 text-ink-soft">「我的议论升格」现在显示 AI 升格稿；上一稿还保留着，可随时撤销。保存到「我的练习」仍由你点按钮完成。</p>
            <div class="mt-2.5 flex flex-wrap gap-2">
              <button type="button" class="btn-ghost h-9" @click="undoAdopt">恢复采纳前</button>
              <button type="button" class="btn-ghost h-9" @click="openReview">用当前稿再评审</button>
            </div>
          </section>
          </div>
        </div>

        <section v-if="showDemo && current" class="card mt-4 min-w-0 p-4 sm:p-5" aria-label="原句与议论升格">
          <div class="flex flex-wrap items-baseline gap-2">
            <b class="font-display text-lg font-medium text-ink">原句与议论升格</b>
            <span class="text-xs text-ink-faint">点任意一句 → 划线 / 标重点 / 批注 / 收藏</span>
            <button type="button" class="btn-ghost ml-auto h-8" @click="showDemo = false; sel = -1">收起</button>
          </div>

          <div class="mt-3 grid gap-3" :class="draft.trim() ? 'lg:grid-cols-3' : 'lg:grid-cols-2'">
            <div class="rounded-xl bg-ink/[0.03] p-3.5">
              <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">原 句</p>
              <p class="mt-2 break-words text-sm leading-7 text-ink-soft">{{ current.plain }}</p>
            </div>
            <div class="rounded-xl border border-chinese/20 bg-chinese/[0.03] p-3.5">
              <p class="text-xs font-medium tracking-[0.12em] text-chinese">升 格 后</p>
              <p class="mt-2 break-words text-[15px] leading-8 text-ink">
                <span
                  v-for="(s, i) in demoSents"
                  :key="i"
                  class="cursor-pointer rounded px-0.5"
                  :class="[markOf(i).u ? 'underline decoration-chinese decoration-2 underline-offset-4' : '', markOf(i).h ? 'bg-warn/15' : '', sel === i ? 'bg-chinese/15' : '']"
                  @click="pickSent(i)"
                >{{ s }}<sup v-if="notesList.find((n) => n.i === i)" class="ml-0.5 text-xs text-chinese">{{ notesList.find((n) => n.i === i)!.no }}</sup></span>
              </p>
            </div>
            <div v-if="draft.trim()" class="rounded-xl bg-ink/[0.03] p-3.5">
              <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">我 的 稿 · {{ count(draft) }} 字</p>
              <p class="mt-2 break-words whitespace-pre-wrap text-sm leading-7 text-ink-soft">{{ draft }}</p>
            </div>
          </div>

          <div v-if="sel >= 0" class="mt-3 rounded-xl border border-line p-3.5">
            <p class="break-words text-sm leading-7 text-ink">{{ demoSents[sel] }}</p>
            <div class="mt-2 flex flex-wrap gap-2">
              <button type="button" class="btn-ghost h-8" :class="markOf(sel).u ? 'border border-chinese/40 text-chinese' : ''" @click="toggleMark('u')">{{ markOf(sel).u ? '已划线' : '划线' }}</button>
              <button type="button" class="btn-ghost h-8" :class="markOf(sel).h ? 'border border-chinese/40 text-chinese' : ''" @click="toggleMark('h')">{{ markOf(sel).h ? '已标重点' : '标重点' }}</button>
              <button type="button" class="btn-ghost h-8" @click="noteEdit = true; noteText = markOf(sel).note || ''">{{ markOf(sel).note ? '改批注' : '写批注' }}</button>
              <button type="button" class="btn-ghost h-8 disabled:opacity-40" :disabled="starPending" @click="toggleStar()">{{ starPending ? '处理中…' : starIdx(sel) >= 0 ? '★ 已收藏' : '☆ 收藏' }}</button>
              <button type="button" class="btn-ghost h-8" @click="copyText(demoSents[sel] || '', '这句已复制')">复制这句</button>
              <button type="button" class="btn-ghost h-8" @click="sel = -1; noteEdit = false">完成</button>
            </div>
            <div v-if="noteEdit" class="mt-2.5">
              <label for="lu-note" class="sr-only">批注</label>
              <textarea id="lu-note" v-model="noteText" rows="2" class="input block resize-y !text-base" placeholder="这句好在哪？换成我的话会怎么写？" />
              <div class="mt-2 flex gap-2">
                <button type="button" class="btn-ink h-8" @click="saveNote">存批注</button>
                <button type="button" class="btn-ghost h-8" @click="noteEdit = false">取消</button>
              </div>
            </div>
          </div>
          <p v-else class="mt-3 text-xs leading-6 text-ink-faint">点句子就能标注。划线、标重点只给自己看；<b>收藏</b>进「我的练习」，以后能找回。</p>

          <div v-if="notesList.length" class="mt-3 rounded-xl bg-ink/[0.03] p-3.5">
            <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">我 的 批 注</p>
            <div v-for="n in notesList" :key="n.i" class="mt-2">
              <p class="text-xs text-ink-faint">{{ n.no }} · {{ n.t.slice(0, 16) }}…</p>
              <p class="mt-0.5 break-words text-sm leading-7 text-ink-soft">{{ n.note }}</p>
            </div>
          </div>

          <div v-if="usedWords.length" class="mt-3 flex flex-wrap items-center gap-1.5">
            <span class="text-xs font-medium tracking-[0.12em] text-ink-faint">这段用上了</span>
            <template v-for="w in usedWords" :key="w">
              <button v-if="lexWord(w)" type="button" class="chip border border-chinese/25 text-chinese" @click="lexKw = w; tab = 'lex'">{{ w }} →</button>
              <span v-else class="chip border border-line text-ink-soft">{{ w }}</span>
            </template>
          </div>

          <div class="mt-4 rounded-xl bg-ink/[0.03] p-3.5">
            <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">为什么这样改更有说服力</p>
            <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">{{ current.why }}</p>
          </div>

          <div class="mt-3 rounded-xl border-l-2 border-warn bg-warn/[0.04] p-3.5">
            <p class="text-xs font-medium tracking-[0.12em] text-warn">如果只把原句拉长</p>
            <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">{{ current.miss }}</p>
            <p class="mt-1.5 text-xs leading-6 text-ink-faint">字数多了，论证没多，这是最容易被看穿的「努力」。</p>
          </div>

          <p v-if="current.skill" class="mt-3 flex flex-wrap items-baseline gap-2 text-sm leading-7 text-ink-soft">
            <span class="chip border border-danger/25 bg-danger/[0.05] text-danger">技法</span>{{ current.skill }}
          </p>

          <div class="mt-4 flex flex-wrap gap-2 border-t border-line pt-4">
            <button type="button" class="btn-ghost h-9 disabled:opacity-40" :disabled="savingDraft" @click="pushVersion(true)">{{ savingDraft ? '保存中…' : '保存并再写一版' }}</button>
            <button type="button" class="btn-ghost h-9" @click="nextDrill">下一组 →</button>
            <RouterLink to="/library?tab=practice" class="btn-ghost h-9">去我的练习看存稿</RouterLink>
            <button type="button" class="btn-ghost h-9" @click="sendToDiagnose">把我的升格稿送去修改</button>
            <button type="button" class="btn-ghost h-9" @click="copyText(current.demo, '示例已复制')">复制示例</button>
            <button type="button" class="btn-ghost h-9" @click="tab = 'lex'">去词库</button>
            <span class="self-center inline-flex items-center gap-1 text-xs text-ink-faint"><Sparkles class="h-3.5 w-3.5" aria-hidden="true" />示例来自书库；按你的话重写，用「AI 评审升格」。</span>
          </div>
        </section>
      </template>

      <template v-else>
        <div class="mb-4 flex flex-wrap items-center gap-1.5">
          <button type="button" class="chip border" :class="!lexCat ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'" @click="lexCat = ''">全部 {{ lexicon.length }}</button>
          <button
            v-for="g in lexGroups"
            :key="g.c"
            type="button"
            class="chip border"
            :class="lexCat === g.c ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
            @click="lexCat = g.c"
          >{{ g.c }} {{ g.n }}</button>
          <label for="lu-q" class="sr-only">搜词、释义、例句</label>
          <input id="lu-q" v-model="lexKw" class="input ml-auto h-9 min-w-40 flex-1 sm:max-w-56" placeholder="搜词、释义、例句" />
        </div>

        <p v-if="!lexList.length" class="card p-8 text-center text-[15px] text-ink-faint">没有匹配的词。换个说法，或者回到练习里看示例。</p>
        <div v-else class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          <article v-for="w in lexList" :key="w.w" class="card min-w-0 p-4">
            <div class="flex flex-wrap items-center gap-1.5">
              <b class="font-display text-xl font-medium text-ink">{{ w.w }}</b>
              <span class="chip border border-line text-ink-soft">{{ w.cat }}</span>
              <button type="button" class="btn-ghost ml-auto h-8" @click="copyText(w.good, '例句已复制')">复制例句</button>
            </div>
            <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">{{ w.gloss }}</p>
            <p class="mt-2 break-words text-sm leading-7 text-ink-faint"><span class="chip mr-1 border border-danger/25 text-danger">别写</span>{{ w.bad }}</p>
            <p class="mt-1 break-words text-sm leading-7 text-ink"><span class="chip mr-1 border border-success/25 text-success">写成</span>{{ w.good }}</p>
            <p class="mt-1.5 break-words text-xs leading-6 text-ink-faint">{{ w.note }}</p>
          </article>
        </div>
      </template>
    </template>
  </div>
</template>
