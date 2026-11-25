<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { MessageCircle, PenLine, Search, Sparkles } from 'lucide-vue-next'
import { fetchFrameworkFeedback } from '@/api/chinese'
import type { FrameworkFeedback } from '@/mock/types'
import { composeFrame, count, matchMaterials, SLOTS, SLOT_HINT, typeName, brief } from './wenshuEngine'
import { fetchWenshuCards, useWenshuLibrary } from './wenshuApi'
import { askCoachCompose } from './wenshuCoach'
import { goW } from './wenshuNav'
import { copyText, setHandoff, showToast, useWenshuMe } from './wenshuStore'
import { usePracticeSaver } from './wenshuPracticeSave'
import type { WenshuMaterial, WenshuQuestion } from './wenshuTypes'
import WenshuMaterialDetail from './WenshuMaterialDetail.vue'
import WenshuState from './WenshuState.vue'

const route = useRoute()
const router = useRouter()
const { state: lib, ensure, reload } = useWenshuLibrary()
const { me, ensure: ensureMe, mutate } = useWenshuMe()
const practice = usePracticeSaver()

onMounted(() => {
  void ensure()
  void ensureMe()
})

const searchQ = ref('')
const searchOut = ref<WenshuMaterial[]>([])
const searching = ref(false)
const detail = ref<WenshuMaterial | null>(null)
const feedback = ref<FrameworkFeedback | null>(null)
const feedbackBusy = ref(false)
const feedbackError = ref('')
const savingBlocks = ref(false)

const questions = computed<WenshuQuestion[]>(() => {
  const libQs = lib.data?.questions ?? []
  const adds = Object.values(me.questionEdits).filter((q) => q.mine)
  const merged = libQs.map((q) => {
    const edit = me.questionEdits[q.id]
    return edit ? { ...q, ...edit, edited: true } : q
  })
  return [...adds, ...merged]
})

const motherFilter = computed(() => me.practice.mother)

const qlist = computed(() => {
  const out = questions.value.filter((q) => !motherFilter.value || q.mother === motherFilter.value)
  return out.length ? out : questions.value
})

const currentQ = computed(() => {
  const p = me.practice
  return questions.value.find((q) => q.id === p.questionId) ?? qlist.value[0] ?? null
})

const cards = computed<WenshuMaterial[]>(() => [...(me.myCards ?? []), ...(lib.data?.cards ?? [])])

const claim = computed({
  get: () => me.practice.claim,
  set: (v: string) => { mutate((m) => { m.practice.claim = v }) },
})

const matches = computed(() => (claim.value.trim() ? matchMaterials(claim.value, cards.value, 8) : []))

const currentCard = computed(() => cards.value.find((c) => c.id === me.practice.cardId) ?? null)

const composed = computed(() => {
  if (!currentCard.value || !claim.value.trim()) return null
  return composeFrame(claim.value, currentCard.value)
})

const relTopics = computed(() => {
  const c = currentCard.value
  if (!c) return []
  const t = claim.value
  const hit: string[] = []
  ;(c.themes || []).forEach((x) => {
    if (t.includes(x) || claim.value.includes(x)) {
      if (!hit.includes(x)) hit.push(x)
    }
  })
  return hit
})

function blocksOf(qid: string): Record<string, string> {
  return me.drafts.practiceBlocks[qid] ?? {}
}

function setBlock(qid: string, slot: string, value: string): void {
  mutate((m) => {
    if (!m.drafts.practiceBlocks[qid]) m.drafts.practiceBlocks[qid] = {}
    m.drafts.practiceBlocks[qid]![slot] = value
  })
}

function fullText(qid: string): string {
  const b = blocksOf(qid)
  return SLOTS.map((s) => b[s] || '').filter(Boolean).join('')
}

function doneMark(qid: string): boolean {
  const b = blocksOf(qid)
  return SLOTS.some((s) => (b[s] || '').length > 6)
}

function selectQuestion(q: WenshuQuestion): void {
  mutate((m) => {
    m.practice.questionId = q.id
    m.practice.mother = q.mother || ''
    m.practice.cardId = ''
  })
  feedback.value = null
}

function pickCard(c: WenshuMaterial): void {
  if (!claim.value.trim()) {
    showToast('先写一句分论点')
    return
  }
  mutate((m) => { m.practice.cardId = c.id })
  detail.value = null
}

function fillBlocks(): void {
  const b = composed.value
  const q = currentQ.value
  if (!b || !q) return
  mutate((m) => {
    if (!m.drafts.practiceBlocks[q.id]) m.drafts.practiceBlocks[q.id] = {}
    b.parts.filter((p) => p.filled).forEach((p) => { m.drafts.practiceBlocks[q.id]![p.role] = p.t })
  })
  showToast('已填入分段草稿，可以继续修改')
}

function fillSample(): void {
  const frames = lib.data?.frames ?? []
  const pool = frames.map((f) => f.example).filter(Boolean)
  if (!pool.length) {
    showToast('书库里还没有示例句式')
    return
  }
  const pick = pool[Math.floor(Math.random() * pool.length)]!
  claim.value = pick
  showToast('已填入示例句（示例内容，记得改成你自己的判断）')
}

async function doSearch(): Promise<void> {
  const q = searchQ.value.trim()
  if (!q) {
    searchOut.value = []
    return
  }
  searching.value = true
  try {
    searchOut.value = (await fetchWenshuCards({ q, limit: 8 })).items
  } catch {
    searchOut.value = []
    showToast('素材检索失败，稍后再试')
  } finally {
    searching.value = false
  }
}

watch(searchQ, () => {
  const t = setTimeout(() => { void doSearch() }, 350)
  return () => clearTimeout(t)
})

async function judgeFramework(): Promise<void> {
  const q = currentQ.value
  if (!q || feedbackBusy.value) return
  const b = blocksOf(q.id)
  const thesis = claim.value.trim() || SLOTS.map((s) => b[s] || '').filter(Boolean)[0] || ''
  const points = SLOTS.map((s) => b[s] || '').filter((x) => x.trim())
  if (!thesis) {
    showToast('先写一句分论点或填一两格')
    return
  }
  feedbackBusy.value = true
  feedbackError.value = ''
  feedback.value = null
  try {
    feedback.value = await fetchFrameworkFeedback({
      topicText: q.material,
      thesis,
      points: points.slice(1),
      evidences: [],
    })
  } catch (err) {
    feedbackError.value = err instanceof Error ? err.message : String(err)
  } finally {
    feedbackBusy.value = false
  }
}

function sendToRewrite(): void {
  const q = currentQ.value
  if (!q) return
  const t = fullText(q.id)
  if (count(t) < 20) {
    showToast('先写满两三格再诊断')
    return
  }
  setHandoff({ target: 'rewrite', text: t, topicText: q.material })
  goW(router, 'rewrite', { from: 'practice:' + q.id })
}

function sendToReview(): void {
  const q = currentQ.value
  if (!q) return
  const t = fullText(q.id)
  if (count(t) < 20) {
    showToast('先写满两三格再送批改')
    return
  }
  setHandoff({ target: 'essay', text: t, topicText: q.material })
  void router.push('/chinese/composition/essay')
  showToast('已带入作文批改')
}

async function saveParagraph(): Promise<void> {
  const q = currentQ.value
  if (!q || savingBlocks.value) return
  const text = fullText(q.id)
  if (count(text) < 20) {
    showToast('先写满两三格再保存')
    return
  }
  savingBlocks.value = true
  try {
    const result = await practice.save({
      title: `主体段 · ${q.year} ${q.region}`,
      kind: 'paragraph',
      content: text,
      source: `practice:${q.id}`,
      metadata: {
        sourceType: 'question',
        sourceId: q.id,
        mother: q.mother,
        slots: { ...blocksOf(q.id) },
        genre: 'argumentative',
      },
    })
    if (result.status === 'stale') return
    if (result.status === 'failed') {
      showToast(`保存失败：${result.error}`)
      return
    }
    showToast('已保存到我的练习')
  } finally {
    savingBlocks.value = false
  }
}

function clearCurrent(): void {
  const q = currentQ.value
  if (!q) return
  mutate((m) => {
    m.drafts.practiceBlocks[q.id] = {}
    m.practice.cardId = ''
  })
  feedback.value = null
  showToast('本题已清空')
}

const verdictStyle: Record<string, string> = {
  贴合: 'bg-success/10 text-success',
  亮点: 'bg-success/10 text-success',
  合格: 'bg-ink/[0.06] text-ink-soft',
  可行: 'bg-success/10 text-success',
  待调整: 'bg-warn/10 text-warn',
  需调整: 'bg-warn/10 text-warn',
  需重写: 'bg-danger/10 text-danger',
  不成立: 'bg-danger/10 text-danger',
}

watch(() => route.query.card, (id) => {
  if (typeof id === 'string' && id) {
    const c = cards.value.find((x) => x.id === id)
    if (c) mutate((m) => { m.practice.cardId = c.id })
  }
}, { immediate: true })
</script>

<template>
  <div class="min-w-0">
    <WenshuState
      :loading="lib.loading && !lib.loaded"
      :error="lib.error && !lib.loaded ? lib.error : ''"
      :empty="lib.loaded && !questions.length"
      empty-title="题库还没有题目"
      empty-text="书库导入完成后可选题练习，也可以先去真题题库补录一道。"
      @retry="reload"
    >
      <template #actions>
        <button type="button" class="btn-ink" @click="goW(router, 'questions')">去真题题库</button>
      </template>
    </WenshuState>

    <template v-if="lib.loaded && currentQ">
      <div class="mb-4 flex flex-wrap items-center gap-1.5">
        <span class="text-xs text-ink-faint">练习主题</span>
        <button
          type="button"
          class="chip border"
          :class="!motherFilter ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
          @click="mutate((m) => { m.practice.mother = ''; m.practice.questionId = ''; m.practice.cardId = '' })"
        >全部 {{ questions.length }}</button>
        <button
          v-for="mo in lib.data?.mothers ?? []"
          :key="mo.id"
          type="button"
          class="chip border"
          :class="motherFilter === mo.id ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
          :title="mo.desc"
          @click="mutate((m) => { m.practice.mother = mo.id; m.practice.questionId = ''; m.practice.cardId = '' })"
        >{{ mo.name }} <span class="opacity-60">{{ questions.filter((q) => q.mother === mo.id).length }}</span></button>
      </div>

      <div class="grid items-start gap-4 xl:grid-cols-[15rem_minmax(0,1fr)]">
        <aside class="card min-w-0 p-3 xl:sticky xl:top-4" aria-label="题目列表">
          <p class="px-1 pb-2 text-xs font-medium tracking-[0.12em] text-ink-faint">{{ motherFilter || '全部题目' }} · {{ qlist.length }} 道</p>
          <div class="max-h-[28rem] space-y-1 overflow-y-auto">
            <button
              v-for="q in qlist"
              :key="q.id"
              type="button"
              class="flex w-full flex-col rounded-lg px-3 py-2.5 text-left"
              :class="currentQ.id === q.id ? 'bg-chinese/[0.06]' : 'hover:bg-ink/[0.04]'"
              @click="selectQuestion(q)"
            >
              <span class="text-xs tabular-nums text-ink-faint">{{ q.year }}</span>
              <b class="break-words text-sm font-medium text-ink">{{ q.region }}</b>
              <span class="mt-0.5 break-words text-xs leading-5 text-ink-faint">{{ (q.keywords || []).slice(0, 3).join(' · ') }}</span>
              <span v-if="doneMark(q.id)" class="mt-1 self-start rounded bg-success/10 px-1.5 py-0.5 text-xs text-success">已写</span>
            </button>
          </div>
        </aside>

        <div class="min-w-0 space-y-4">
          <section class="card paper-workspace min-w-0 p-4 sm:p-5" aria-label="题目">
            <div class="flex flex-wrap items-center gap-1.5">
              <span v-if="currentQ.mother" class="chip border border-chinese/25 text-chinese">{{ currentQ.mother }}</span>
              <span class="chip border border-line text-ink-soft">{{ currentQ.type }}</span>
              <b class="font-display text-lg font-medium text-ink">{{ currentQ.year }} · {{ currentQ.region }}</b>
              <span class="ml-auto text-xs text-ink-faint">{{ (currentQ.keywords || []).join(' / ') }}</span>
            </div>
            <p class="mt-3 break-words whitespace-pre-wrap text-[15px] leading-8 text-ink-soft">{{ currentQ.material }}</p>
            <div v-if="(currentQ.angles || []).length" class="mt-3">
              <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">可写角度</p>
              <ol class="mt-1.5 list-decimal space-y-1 pl-5">
                <li v-for="a in currentQ.angles" :key="a" class="break-words text-sm leading-7 text-ink-soft">{{ a }}</li>
              </ol>
            </div>
            <p v-if="currentQ.tips" class="mt-2.5 break-words rounded-xl bg-warn/[0.05] px-3.5 py-2.5 text-sm leading-6 text-warn">{{ currentQ.tips }}</p>
          </section>

          <section class="card min-w-0 p-4 sm:p-5" aria-label="我的分论点">
            <div class="flex items-baseline justify-between">
              <b class="font-display text-lg font-medium text-ink">我的分论点</b>
              <span class="text-xs tabular-nums text-ink-faint">{{ count(claim) }} 字</span>
            </div>
            <label for="pc-claim" class="sr-only">我的分论点</label>
            <textarea id="pc-claim" v-model="claim" rows="2" class="input mt-2 block resize-y !text-base" placeholder="例：科技先兜住生存的底线，才托得起精神的诗意。" />
            <div class="mt-2.5 flex flex-wrap items-center gap-2">
              <button type="button" class="btn-ghost h-9" @click="fillSample">填一句示例（示例内容）</button>
              <button type="button" class="btn-ghost h-9" :disabled="feedbackBusy" @click="judgeFramework">
                <Sparkles class="h-4 w-4" aria-hidden="true" />{{ feedbackBusy ? '评判中…' : 'AI 评判框架' }}
              </button>
              <span class="text-xs text-ink-faint">先写分论点再匹配素材，按话题词挑人，不是随机给卡。</span>
            </div>
            <p v-if="feedbackBusy" class="mt-2 text-sm text-ink-faint" role="status">正在评判，约十几秒。</p>
            <p v-if="feedbackError" class="mt-2 rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger" role="alert">框架评判失败：{{ feedbackError }}</p>
            <div v-if="feedback" class="mt-4 space-y-3">
              <div class="rounded-xl border-l-2 border-chinese bg-chinese/[0.03] p-4">
                <div class="flex flex-wrap items-center gap-2">
                  <span class="chip" :class="verdictStyle[feedback.thesis.verdict]">{{ feedback.thesis.verdict }}</span>
                  <p class="text-sm font-medium text-ink">中心论点</p>
                </div>
                <p class="mt-2 break-words text-sm leading-7 text-ink-soft">{{ feedback.thesis.comment }}</p>
              </div>
              <div v-for="(pt, i) in feedback.points" :key="i" class="rounded-xl border border-line p-4">
                <div class="flex flex-wrap items-center gap-2">
                  <span class="chip" :class="verdictStyle[pt.verdict]">{{ pt.verdict }}</span>
                  <p class="text-sm font-medium text-ink">分论点 {{ i + 1 }}</p>
                </div>
                <p class="mt-2 break-words text-sm leading-7 text-ink-soft">{{ pt.comment }}</p>
              </div>
              <div class="rounded-xl bg-ink/[0.03] p-4">
                <p class="text-xs font-medium text-ink-soft">整体建议</p>
                <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">{{ feedback.overall }}</p>
              </div>
            </div>
          </section>

          <section v-if="matches.length || claim.trim()" class="card min-w-0 p-4 sm:p-5" aria-label="匹配素材">
            <div class="flex flex-wrap items-baseline gap-2">
              <b class="font-display text-lg font-medium text-ink">匹配到的素材</b>
              <span class="text-xs text-ink-faint">按话题贴合度排序 · 点一张装配成段</span>
            </div>
            <p v-if="!matches.length" class="mt-2 break-words text-sm leading-6 text-ink-faint">
              没有直接匹配的素材。换一个说法（用素材里的话题词），或者在下面搜索书库、新建一张卡。
            </p>
            <div v-else class="mt-3 space-y-2">
              <button
                v-for="r in matches"
                :key="r.m.id"
                type="button"
                class="flex w-full items-baseline gap-2 rounded-xl border px-3.5 py-2.5 text-left"
                :class="me.practice.cardId === r.m.id ? 'border-chinese/40 bg-chinese/[0.05]' : 'border-line hover:bg-ink/[0.03]'"
                @click="pickCard(r.m)"
              >
                <span class="chip shrink-0 border border-chinese/25 text-chinese">{{ typeName(r.m.type) }}</span>
                <span class="min-w-0 flex-1">
                  <b class="block break-words text-sm font-medium text-ink">{{ r.m.title }}</b>
                  <span class="mt-0.5 block break-words text-xs leading-5 text-ink-faint">{{ brief(r.m.text, 60) }}</span>
                </span>
                <span class="shrink-0 text-xs tabular-nums text-ink-faint">{{ r.s.toFixed(1) }}</span>
              </button>
            </div>

            <div class="mt-4 rounded-xl border border-line p-3.5">
              <div class="flex items-center gap-2">
                <Search class="h-4 w-4 shrink-0 text-ink-faint" aria-hidden="true" />
                <label for="pm-search" class="sr-only">搜索书库全部素材</label>
                <input id="pm-search" v-model="searchQ" class="input h-10 min-w-0 flex-1" placeholder="搜索书库全部素材：人物、金句、话题" />
              </div>
              <p v-if="searching" class="mt-2 text-xs text-ink-faint" role="status">检索中…</p>
              <div v-else-if="searchOut.length" class="mt-2 space-y-1.5">
                <div v-for="c in searchOut" :key="c.id" class="flex items-baseline gap-2">
                  <button type="button" class="min-w-0 flex-1 text-left" @click="detail = c">
                    <b class="block break-words text-sm font-medium text-ink">{{ c.title }}</b>
                    <span class="mt-0.5 block break-words text-xs leading-5 text-ink-faint">{{ brief(c.text, 54) }}</span>
                  </button>
                  <button type="button" class="btn-ghost h-8 shrink-0" @click="pickCard(c)">选它配段</button>
                </div>
              </div>
              <p v-else-if="searchQ.trim()" class="mt-2 text-xs text-ink-faint">没有命中。换个关键词试试。</p>
            </div>
          </section>

          <section v-if="currentCard && composed" class="card min-w-0 p-4 sm:p-5" aria-label="装配成段">
            <div class="flex flex-wrap items-baseline gap-2">
              <b class="font-display text-lg font-medium text-ink">用「{{ currentCard.title }}」装配的一段</b>
              <span class="text-xs text-ink-faint">{{ composed.words }} 字 · 六句一转</span>
              <button type="button" class="btn-ghost ml-auto h-8" @click="detail = currentCard">看卡全文</button>
            </div>
            <p v-if="relTopics.length" class="mt-2 break-words text-sm leading-6 text-success">共用话题：{{ relTopics.map((x) => '「' + x + '」').join('') }}——接得上。</p>
            <p v-else class="mt-2 break-words text-sm leading-6 text-warn">这张卡和分论点话题不搭，换一张更贴的，或改分论点关键词。</p>
            <div class="mt-3 space-y-2">
              <div v-for="part in composed.parts" :key="part.role" class="flex items-baseline gap-2">
                <span class="chip shrink-0 border border-line text-ink-soft">{{ part.role }}</span>
                <p v-if="part.filled" class="min-w-0 break-words text-sm leading-7 text-ink-soft">
                  {{ part.t }}
                  <span v-if="part.source === 'claim'" class="ml-1 text-xs text-ink-faint">（你的分论点）</span>
                  <span v-else class="ml-1 text-xs text-ink-faint">（素材卡原文）</span>
                </p>
                <p v-else class="min-w-0 break-words text-sm leading-6 text-ink-faint">空缺：{{ SLOT_HINT[part.role] }} · 待你或 AI 补写</p>
              </div>
            </div>
            <div class="mt-3 flex flex-wrap gap-2">
              <button type="button" class="btn-ink h-9" @click="fillBlocks">填入分段草稿</button>
              <button
                type="button"
                class="btn-ghost h-9"
                @click="askCoachCompose(claim, `${currentCard.title}：${currentCard.text}`, composed.text, composed.gaps, route.fullPath)"
              ><MessageCircle class="h-4 w-4" aria-hidden="true" />请教练补写缺环</button>
              <button type="button" class="btn-ghost h-9" :disabled="!composed.text" @click="copyText(composed.text, '整段已复制')">复制已装配部分</button>
            </div>
            <p class="mt-2 text-xs leading-6 text-ink-faint">观点句来自你的分论点，其余取自素材卡原文，空缺不补写。</p>
          </section>

          <section class="card min-w-0 p-4 sm:p-5" aria-label="我的主体段">
            <div class="flex items-baseline justify-between">
              <b class="font-display text-lg font-medium text-ink">我的主体段</b>
              <span class="text-xs tabular-nums text-ink-faint">
                {{ SLOTS.reduce((n, s) => n + count(blocksOf(currentQ.id)[s] || ''), 0) }} 字 · {{ SLOTS.filter((s) => count(blocksOf(currentQ.id)[s] || '') > 4).length }}/6 格
              </span>
            </div>
            <p class="mt-1 text-xs leading-6 text-ink-faint">按需要组织观点、阐释、事例和分析。不必填满，结构齐全也不等于论证充分。</p>
            <div class="mt-3 space-y-3">
              <div v-for="slot in SLOTS" :key="slot" class="grid items-start gap-1.5 sm:grid-cols-[8rem_minmax(0,1fr)]">
                <div>
                  <b class="block text-sm font-medium text-ink">{{ slot }}</b>
                  <span class="mt-0.5 block text-xs leading-5 text-ink-faint">{{ SLOT_HINT[slot] }}</span>
                </div>
                <label :for="`slot-${slot}`" class="sr-only">{{ slot }}</label>
                <textarea
                  :id="`slot-${slot}`"
                  :value="blocksOf(currentQ.id)[slot] || ''"
                  :rows="slot === '事例句' ? 3 : 2"
                  class="input block resize-y !text-base"
                  :placeholder="SLOT_HINT[slot]"
                  @input="setBlock(currentQ.id, slot, ($event.target as HTMLTextAreaElement).value)"
                />
              </div>
            </div>
            <div class="mt-4 flex flex-wrap gap-2 border-t border-line pt-4">
              <button type="button" class="btn-ink h-10 disabled:opacity-40" :disabled="count(fullText(currentQ.id)) < 20 || savingBlocks" @click="saveParagraph">{{ savingBlocks ? '保存中…' : '保存到我的练习' }}</button>
              <button type="button" class="btn-ghost h-10" :disabled="!fullText(currentQ.id)" @click="copyText(fullText(currentQ.id), '整段已复制')">复制整段</button>
              <button type="button" class="btn-ghost h-10" :disabled="count(fullText(currentQ.id)) < 20" @click="sendToRewrite"><PenLine class="h-4 w-4" aria-hidden="true" />送去诊断</button>
              <button type="button" class="btn-ghost h-10" :disabled="count(fullText(currentQ.id)) < 20" @click="sendToReview">送去作文批改</button>
              <button type="button" class="btn-ghost h-10" @click="clearCurrent">清空本题</button>
            </div>
          </section>
        </div>
      </div>
    </template>

    <div v-if="detail" class="fixed inset-0 z-40 flex items-end justify-center bg-ink/40 p-3 sm:items-center" @click.self="detail = null">
      <div class="card max-h-[88vh] w-full max-w-xl overflow-y-auto p-5" role="dialog" aria-modal="true">
        <WenshuMaterialDetail :card="detail">
          <template #actions>
            <button type="button" class="btn-ink h-9" @click="pickCard(detail)">选它配段</button>
            <button type="button" class="btn-ghost h-9" @click="copyText(detail.text, '表述已复制')">复制表述</button>
            <button type="button" class="btn-ghost h-9" @click="detail = null">关闭</button>
          </template>
        </WenshuMaterialDetail>
      </div>
    </div>
  </div>
</template>
