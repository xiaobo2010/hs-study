<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft, BookMarked, Copy, MessageCircle, PenLine, Quote as QuoteIcon } from '@lucide/vue'
import { findMaterials, parseEssay, typeName } from './wenshuEngine'
import { motherIdsOfThemes, wenshuMothers } from './wenshuMothers'
import { useWenshuLibrary } from './wenshuApi'
import { goW } from './wenshuNav'
import { askCoachStructure } from './wenshuCoach'
import { copyText, mutateMe, showToast, useWenshuMe } from './wenshuStore'
import type { WenshuEssay, WenshuQuestion } from './wenshuTypes'
import MaterialMatches from './MaterialMatches.vue'
import WenshuState from './WenshuState.vue'
import FilterResults from '@/components/FilterResults.vue'

const route = useRoute()
const router = useRouter()
const { state: lib, reload } = useWenshuLibrary()
const { me, ensure: ensureMe, mutate } = useWenshuMe()

onMounted(() => {
  void ensureMe()
})

const srcFilter = ref<'all' | 'scored' | 'mine'>('all')
const motherFilter = ref('')
const kw = ref('')

const all = computed<WenshuEssay[]>(() => [...(me.myEssays ?? []), ...(lib.data?.essays ?? [])])

function essayMothers(e: WenshuEssay): string[] {
  return motherIdsOfThemes([...(e.themes ?? []), ...(e.theme ? [e.theme] : [])])
}

const motherCounts = computed(() => {
  const out: Record<string, number> = {}
  for (const mo of wenshuMothers) out[mo.id] = 0
  all.value.forEach((e) => essayMothers(e).forEach((id) => { out[id] = (out[id] ?? 0) + 1 }))
  return out
})

const list = computed(() => {
  let out = all.value.slice()
  if (srcFilter.value === 'scored') out = out.filter((e) => e.score)
  if (srcFilter.value === 'mine') out = out.filter((e) => e.mine)
  if (motherFilter.value) out = out.filter((e) => essayMothers(e).includes(motherFilter.value))
  const k = kw.value.trim()
  if (k) out = out.filter((e) => e.title.includes(k) || e.paras.join('').includes(k) || e.exam.includes(k))
  return out
})

const openId = computed(() => (typeof route.query.essay === 'string' ? route.query.essay : ''))

const essay = computed(() => (openId.value ? all.value.find((e) => e.id === openId.value) ?? null : null))

const activePara = ref(-1)

watch(essay, (e) => {
  activePara.value = -1
  if (!e) return
  if (!me.read.includes(e.id)) {
    mutate((m) => {
      if (!m.read.includes(e.id)) m.read.push(e.id)
    })
  }
}, { immediate: true })

const cards = computed(() => [...(lib.data?.cards ?? []), ...(me.myCards ?? [])])

const auto = computed(() => (essay.value ? parseEssay(essay.value.paras.join('\n'), cards.value) : null))

const materialHits = computed(() => (essay.value ? findMaterials(essay.value.paras.join('\n'), cards.value) : []))

const matchText = computed(() => (essay.value?.paras ?? []).join('\n'))

const matchSegments = computed(() => (essay.value?.paras ?? []).map((p, i) => ({ label: `第 ${i + 1} 段`, text: p })))

function cardOf(id: string) {
  return cards.value.find((c) => c.id === id) ?? null
}

const frameNames = computed(() => {
  const frames = lib.data?.frames ?? []
  return (auto.value?.patterns ?? []).map((id) => frames.find((f) => f.id === id)?.name ?? id)
})

const linkedQuestion = computed<WenshuQuestion | null>(() => {
  const e = essay.value
  if (!e || !e.questionId) return null
  const questions: WenshuQuestion[] = [...(lib.data?.questions ?? []), ...Object.values(me.questionEdits)]
  return questions.find((q) => q.id === e.questionId) ?? null
})

function blockRows(essay: WenshuEssay) {
  if (essay.blocks && essay.blocks.length) {
    return essay.blocks.map((b) => ({ role: b.role, note: b.note }))
  }
  return essay.paras.map((p, i) => ({ role: auto.value?.marks[i] ?? '', note: p.replace(/\s+/g, '').slice(0, 34) + '……' }))
}

function saveQuoteAsPassage(text: string): void {
  mutate((m) => {
    m.myPassages.unshift({
      id: 'mp' + Date.now(),
      text,
      themes: ['我的摘录'],
      skill: ['摘录'],
      frame: '（待整理）',
      hint: '从范文里摘下来的句子，可补上骨架。',
      source: '我摘录的',
      at: Date.now(),
      rev: null,
    })
  })
  showToast('已存入我的语段')
}

function sendToReview(e: WenshuEssay): void {
  void import('./wenshuStore').then(({ setHandoff }) => {
    setHandoff({
      target: 'essay',
      title: e.title,
      text: e.paras.join('\n'),
      topicText: linkedQuestion.value?.material || '',
    })
    void router.push('/chinese/composition/essay')
    showToast('已带入作文批改')
  })
}
</script>

<template>
  <div class="min-w-0">
    <template v-if="!essay">
      <WenshuState
        :loading="lib.loading && !lib.loaded"
        :error="lib.error && !lib.loaded ? lib.error : ''"
        :empty="lib.loaded && !list.length"
        empty-title="没有匹配的范文"
        empty-text="换个主题或清掉搜索词试试。"
        @retry="reload"
      >
        <template #actions>
          <button type="button" class="btn-ghost" @click="srcFilter = 'all'; motherFilter = ''; kw = ''">清掉筛选</button>
        </template>
      </WenshuState>

      <template v-if="lib.loaded">
        <div class="card mb-4 flex flex-wrap items-center gap-2 p-4">
          <div class="flex flex-wrap gap-1.5">
            <button
              v-for="x in ([['all', '全部'], ['scored', '带考场分'], ['mine', '我入库的']] as const)"
              :key="x[0]"
              type="button"
              class="chip border"
              :class="srcFilter === x[0] ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
              @click="srcFilter = x[0]"
            >{{ x[1] }}</button>
          </div>
          <label for="essay-kw" class="sr-only">搜标题、题源或正文</label>
          <input id="essay-kw" v-model="kw" class="input ml-auto h-10 min-w-40 flex-1 sm:max-w-56" placeholder="搜标题、题源或正文" />
        </div>

        <div class="mb-4 flex flex-wrap gap-1.5">
          <button
            type="button"
            class="chip border"
            :class="!motherFilter ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
            @click="motherFilter = ''"
          >全部</button>
          <button
            v-for="mo in wenshuMothers"
            :key="mo.id"
            type="button"
            class="chip border"
            :class="motherFilter === mo.id ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
            :title="mo.desc"
            @click="motherFilter = mo.id"
          >{{ mo.name }} {{ motherCounts[mo.id] ?? 0 }}</button>
        </div>

        <FilterResults class="grid gap-3 lg:grid-cols-2">
          <button
            v-for="e in list"
            :key="e.id"
            type="button"
            class="card flex min-w-0 items-start gap-3.5 p-4 text-left transition-shadow hover:shadow-pop"
            @click="goW(router, 'essays', { essay: e.id })"
          >
            <span
              class="grid h-12 w-12 shrink-0 place-items-center rounded-xl font-display text-lg font-medium"
              :class="e.score ? 'bg-danger/[0.08] text-danger' : 'bg-ink/[0.05] text-ink-faint'"
            >{{ e.score || '整篇' }}</span>
            <span class="min-w-0 flex-1">
              <b class="block break-words font-display text-[17px] font-medium text-ink">
                {{ e.title }}
                <span v-if="e.mine" class="chip ml-1 border border-warn/30 bg-warn/[0.06] align-middle text-warn">我的</span>
              </b>
              <span class="mt-0.5 block break-words text-xs text-ink-faint">
                {{ e.exam }} · {{ e.words }} 字 · {{ e.paras.length }} 段
                <template v-if="e.level"> · <span class="text-danger">{{ e.level }}</span></template>
                <template v-if="e.score"> · 考场实际 {{ e.score }} 分</template>
              </span>
              <span class="mt-1 block break-words text-[15px] leading-6 text-ink-soft">{{ e.intro || e.paras[0]?.slice(0, 90) }}</span>
              <span class="mt-2 flex flex-wrap gap-1.5">
                <span v-for="t in (e.themes || []).slice(0, 4)" :key="t" class="rounded-full border border-line px-2.5 py-0.5 text-xs leading-5 text-ink-soft">{{ t }}</span>
              </span>
            </span>
          </button>
        </FilterResults>
      </template>
    </template>

    <template v-else-if="essay">
      <div class="mb-4 flex flex-wrap items-center gap-2">
        <button type="button" class="btn-ghost" @click="goW(router, 'essays')"><ArrowLeft class="h-4 w-4" aria-hidden="true" />返回范文库</button>
        <span class="text-xs text-ink-faint">{{ essay.exam }}</span>
        <span v-if="essay.score" class="chip border border-danger/30 bg-danger/[0.06] text-danger">考场 {{ essay.score }} 分</span>
        <span class="ml-auto flex flex-wrap gap-2">
          <button type="button" class="btn-ghost" @click="copyText(essay.paras.join('\n'), '全文已复制')"><Copy class="h-4 w-4" aria-hidden="true" />复制全文</button>
          <button type="button" class="btn-ghost" @click="askCoachStructure(essay.paras.join('\n'), route.fullPath)"><MessageCircle class="h-4 w-4" aria-hidden="true" />问教练这篇的结构</button>
          <button type="button" class="btn-ink" @click="sendToReview(essay)"><PenLine class="h-4 w-4" aria-hidden="true" />送去作文批改</button>
        </span>
      </div>

      <div class="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(16rem,0.52fr)]">
        <article class="card paper-workspace min-w-0 p-5 sm:p-7">
          <h1 class="break-words font-display text-2xl font-medium leading-snug text-ink">{{ essay.title }}</h1>
          <p class="mt-1.5 text-xs text-ink-faint">{{ essay.exam }}{{ essay.score ? ` · 考场得分 ${essay.score}（${essay.level || ''}）` : '' }} · {{ essay.words }} 字</p>
          <div class="my-5 h-px bg-line" />
          <div class="space-y-4">
            <p
              v-for="(p, i) in essay.paras"
              :key="i"
              class="relative break-words rounded-lg px-2 py-1 text-[17px] leading-8 text-ink-soft transition-colors"
              :class="activePara === i ? 'bg-chinese/[0.06]' : ''"
              @click="activePara = i"
            >
              <span class="mr-2 select-none text-xs text-ink-faint">{{ i + 1 }}</span>{{ p }}
            </p>
          </div>
        </article>

        <div class="flex min-w-0 flex-col gap-4">
          <section class="card min-w-0 p-4" aria-label="本题原题">
            <h2 class="text-sm font-medium text-ink">本题原题</h2>
            <template v-if="linkedQuestion">
              <p class="mt-1.5 text-xs text-ink-faint">{{ linkedQuestion.year }} · {{ linkedQuestion.region }}</p>
              <p class="mt-1.5 max-h-32 overflow-y-auto break-words text-xs leading-6 text-ink-soft">{{ linkedQuestion.material }}</p>
              <button type="button" class="btn-ghost mt-2 h-8" @click="goW(router, 'questions', { question: linkedQuestion.id })">去题库看这题</button>
            </template>
            <p v-else class="mt-1.5 break-words text-xs leading-6 text-ink-faint">未挂原题，可补录关联</p>
          </section>

          <section v-if="auto" class="card min-w-0 p-4" aria-label="形式体检">
            <h2 class="text-sm font-medium text-ink">形式体检</h2>
            <p class="mt-1 text-xs leading-5 text-ink-faint">形式指标，非 AI 评分</p>
            <div class="mt-3 space-y-2">
              <div v-for="x in auto.parts" :key="x.k">
                <div class="flex items-baseline justify-between text-xs">
                  <span class="text-ink-soft">{{ x.k }}</span>
                  <span class="tabular-nums text-ink-faint">{{ Math.round(x.v) }}</span>
                </div>
                <div class="mt-1 h-1.5 overflow-hidden rounded-full bg-ink/[0.06]">
                  <div class="h-full rounded-full bg-chinese" :style="{ width: `${x.v}%` }" />
                </div>
              </div>
            </div>
            <button type="button" class="btn-ink mt-3 h-9 w-full" @click="sendToReview(essay)">送去 AI 批改</button>
          </section>

          <section class="card min-w-0 p-4" aria-label="段落功能">
            <h2 class="text-sm font-medium text-ink">段落功能</h2>
            <div class="mt-2 space-y-2">
              <button
                v-for="(b, i) in blockRows(essay)"
                :key="i"
                type="button"
                class="block w-full rounded-lg border-l-2 py-2 pl-3 pr-2 text-left"
                :class="activePara === i ? 'border-chinese bg-chinese/[0.04]' : 'border-line'"
                @click="activePara = i"
              >
                <span class="block text-xs font-medium text-ink">第 {{ i + 1 }} 段 · {{ b.role }}</span>
                <span class="mt-1 block break-words text-xs leading-6 text-ink-faint">{{ b.note }}</span>
              </button>
            </div>
          </section>

          <section class="card min-w-0 p-4" aria-label="字面匹配的素材">
            <h2 class="text-sm font-medium text-ink">字面匹配的素材</h2>
            <p v-if="!materialHits.length" class="mt-1.5 text-xs leading-6 text-ink-faint">未匹配素材，请核对选材</p>
            <div v-else class="mt-2 space-y-1.5">
              <div v-for="hit in materialHits.slice(0, 8)" :key="hit.id + hit.word" class="flex items-baseline gap-2">
                <b class="min-w-0 break-words text-sm font-medium text-ink">{{ hit.name }}</b>
                <span class="text-xs text-ink-faint">{{ cardOf(hit.id) ? typeName(cardOf(hit.id)!.type) : '素材' }}</span>
                <button v-if="cardOf(hit.id)" type="button" class="btn-ghost ml-auto h-7 shrink-0" @click="goW(router, 'cards', { card: hit.id })">看卡</button>
              </div>
            </div>
          </section>

          <MaterialMatches :text="matchText" :segments="matchSegments" />

          <section v-if="auto?.quotes.length" class="card min-w-0 p-4" aria-label="可摘金句">
            <h2 class="text-sm font-medium text-ink">可摘金句</h2>
            <div v-for="(q, i) in auto.quotes.slice(0, 4)" :key="i" class="mt-2 border-b border-dashed border-line pb-2">
              <p class="break-words text-sm leading-7 text-ink">{{ q }}</p>
              <span class="mt-1 flex flex-wrap gap-1.5">
                <button type="button" class="btn-ghost h-7" @click="copyText(q)"><Copy class="h-3.5 w-3.5" aria-hidden="true" />复制</button>
                <button type="button" class="btn-ghost h-7" @click="saveQuoteAsPassage(q)"><QuoteIcon class="h-3.5 w-3.5" aria-hidden="true" />存为语段</button>
              </span>
            </div>
          </section>

          <section class="card min-w-0 p-4" aria-label="命中的句式">
            <h2 class="text-sm font-medium text-ink">命中的句式</h2>
            <div class="mt-2 flex flex-wrap gap-1.5">
              <span v-for="n in frameNames" :key="n" class="rounded-full border border-line px-2.5 py-0.5 text-xs leading-5 text-ink-soft">{{ n }}</span>
              <span v-if="!frameNames.length" class="text-xs text-ink-faint">未匹配到模板句式</span>
            </div>
            <button type="button" class="btn-ghost mt-2 h-8" @click="goW(router, 'passages')">去语段库找骨架 →</button>
          </section>

          <section v-if="essay.comment" class="card min-w-0 p-4" aria-label="总评">
            <h2 class="text-sm font-medium text-ink">总评</h2>
            <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">{{ essay.comment }}</p>
          </section>

          <p class="text-xs leading-6 text-ink-faint"><BookMarked class="mr-1 inline h-3.5 w-3.5" aria-hidden="true" />阅读进度自动保存。</p>
        </div>
      </div>
    </template>
  </div>
</template>
