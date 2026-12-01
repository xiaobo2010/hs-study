<script setup lang="ts">
import FilterResults from '@/components/FilterResults.vue'
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowLeft, Pencil, Plus, RotateCcw, Search, Trash2, X } from '@lucide/vue'
import { autoKw, count, qGroup } from './wenshuEngine'
import { useWenshuLibrary } from './wenshuApi'
import { goW } from './wenshuNav'
import { copyText, setHandoff, showToast, useWenshuMe } from './wenshuStore'
import type { WenshuQuestion } from './wenshuTypes'
import {
  filterQuestionBank,
  questionIdFromQuery,
  questionPreviewExcerpt,
  questionPromptExcerpt,
} from './wenshuQuestionBank'
import WebSearchButton from '@/components/search/WebSearchButton.vue'
import WenshuState from './WenshuState.vue'

const route = useRoute()
const router = useRouter()
const { state: lib, reload } = useWenshuLibrary()
const { me, ensure: ensureMe, mutate } = useWenshuMe()

onMounted(() => {
  void ensureMe()
})

const groupFilter = ref('')
const yearFilter = ref('')
const keyword = ref('')
const previewId = ref('')
const pinnedId = ref('')
const detailHeading = ref<HTMLElement | null>(null)
const quickOpen = ref(false)
const quick = ref({ material: '', year: String(new Date().getFullYear()), region: '', type: '模拟题', keywords: '' })
const form = ref<{ id: string; year: string; region: string; type: string; material: string; angles: string; tips: string; keywords: string; mother: string } | null>(null)

const questions = computed<WenshuQuestion[]>(() => {
  const libQs = lib.data?.questions ?? []
  const adds = Object.values(me.questionEdits).filter((q) => q.mine)
  const merged = libQs.map((q) => {
    const edit = me.questionEdits[q.id]
    return edit ? { ...q, ...edit, edited: true } : q
  })
  return [...adds, ...merged]
})

const years = computed(() => {
  const set = new Set<string>()
  questions.value.forEach((q) => set.add(String(q.year)))
  return Array.from(set).sort((a, b) => Number(b) - Number(a))
})

const groups = computed(() => ['真题', '模拟题', '学案练习'])

const detailId = computed(() => questionIdFromQuery(route.query.question))
const questionsById = computed(() => new Map(questions.value.map((q) => [q.id, q])))
const detailQuestion = computed(() => (detailId.value ? questionsById.value.get(detailId.value) ?? null : null))
const detailQuestions = computed(() => (detailQuestion.value ? [detailQuestion.value] : []))

const list = computed(() => filterQuestionBank(
  questions.value,
  { group: groupFilter.value, year: yearFilter.value, keyword: keyword.value },
  { groupOf: (q) => qGroup(q.type), pinnedId: detailId.value || pinnedId.value },
))

const essays = computed(() => [...(me.myEssays ?? []), ...(lib.data?.essays ?? [])])

function relEssays(q: WenshuQuestion) {
  const exact = essays.value.filter((e) => e.questionId === q.id)
  if (exact.length) return { mode: 'exact', items: exact.slice(0, 4) }
  const byTheme = essays.value.filter((e) => (e.themes || []).some((t) => q.keywords.includes(t))).slice(0, 3)
  return { mode: byTheme.length ? 'theme' : 'none', items: byTheme }
}

function draftOf(id: string): string {
  return me.drafts.questionDrafts[id] ?? ''
}

function setDraft(id: string, value: string): void {
  mutate((m) => { m.drafts.questionDrafts[id] = value })
}

function togglePreview(id: string): void {
  if (previewId.value === id) {
    openQuestion(id)
    return
  }
  previewId.value = id
}

function closePreview(id: string): void {
  if (previewId.value !== id) return
  previewId.value = ''
  void nextTick(() => {
    const head = document.getElementById(`question-head-${id}`)
    if (head instanceof HTMLElement) head.focus({ preventScroll: false })
  })
}

function openQuestion(id: string): void {
  previewId.value = id
  pinnedId.value = id
  if (detailId.value === id) return
  void router.push({ path: route.path, query: { ...route.query, question: id } })
}

function closeQuestion(): void {
  const query = { ...route.query }
  delete query.question
  const back = router.options.history.state?.back
  const previous = typeof back === 'string' ? router.resolve(back) : null
  if (previous?.path === route.path && previous.query.w === 'questions' && !previous.query.question) {
    router.back()
    return
  }
  void router.replace({ path: route.path, query })
}

watch(detailId, async (id) => {
  if (!id) return
  previewId.value = id
  pinnedId.value = id
  await nextTick()
  detailHeading.value?.focus({ preventScroll: false })
}, { immediate: true, flush: 'post' })

function openForm(q?: WenshuQuestion, attach?: string): void {
  form.value = q
    ? { id: q.id, year: q.year, region: q.region, type: q.type, material: q.material, angles: (q.angles || []).join('\n'), tips: q.tips || '', keywords: (q.keywords || []).join('，'), mother: q.mother || '' }
    : { id: attach || '', year: String(new Date().getFullYear()), region: '', type: '模拟题', material: '', angles: '', tips: '', keywords: '', mother: '' }
  if (!q && !attach) form.value.id = ''
}

function saveForm(): void {
  const f = form.value
  if (!f) return
  if (!f.material.trim()) {
    showToast('题面材料不能为空')
    return
  }
  const isNew = !f.id || !questions.value.some((q) => q.id === f.id)
  const id = f.id && !isNew ? f.id : 'my' + Date.now()
  const obj: WenshuQuestion = {
    id,
    year: f.year.trim() || String(new Date().getFullYear()),
    region: f.region.trim() || '未标地区',
    type: f.type,
    material: f.material.trim(),
    angles: f.angles.split('\n').map((s) => s.trim()).filter(Boolean),
    tips: f.tips.trim(),
    keywords: f.keywords.split(/[，,、\s]+/).filter(Boolean),
    mother: '',
    edited: !isNew,
    mine: isNew,
  }
  if (!obj.keywords.length) {
    obj.keywords = autoKw(obj.material, lib.data?.cards ?? [], questions.value, lib.data?.mothers ?? [])
  }
  mutate((m) => { m.questionEdits[id] = obj })
  form.value = null
  showToast(isNew ? '已存入真题库' : '已保存修改')
}

function quickSave(): void {
  const mat = quick.value.material.trim()
  if (!mat) {
    showToast('先把题目材料粘进来')
    return
  }
  const id = 'my' + Date.now()
  const obj: WenshuQuestion = {
    id,
    year: quick.value.year.trim() || String(new Date().getFullYear()),
    region: quick.value.region.trim() || '未标地区',
    type: quick.value.type,
    material: mat,
    angles: [],
    tips: '',
    keywords: quick.value.keywords.split(/[，,、\s]+/).filter(Boolean),
    mother: '',
    mine: true,
  }
  if (!obj.keywords.length) {
    obj.keywords = autoKw(mat, lib.data?.cards ?? [], questions.value, lib.data?.mothers ?? [])
  }
  mutate((m) => { m.questionEdits[id] = obj })
  quickOpen.value = false
  quick.value = { material: '', year: String(new Date().getFullYear()), region: '', type: '模拟题', keywords: '' }
  showToast('已存入真题库')
  openForm(obj)
}

function resetQuestion(q: WenshuQuestion): void {
  mutate((m) => { delete m.questionEdits[q.id] })
  showToast('已恢复书库原版')
}

function removeQuestion(q: WenshuQuestion): void {
  if (!window.confirm('删掉这道补录题？作答草稿也会清空。')) return
  mutate((m) => {
    delete m.questionEdits[q.id]
    delete m.drafts.questionDrafts[q.id]
    delete m.drafts.practiceBlocks[q.id]
  })
  showToast('已删除')
}

function sendToRecap(q: WenshuQuestion): void {
  const text = draftOf(q.id).trim()
  if (!text) {
    showToast('先写下或贴上一段作答')
    return
  }
  setHandoff({ target: 'recap', text, topicText: q.material })
  goW(router, 'recap', { from: 'question:' + q.id })
  showToast('已带入写作复盘')
}

function sendToPractice(q: WenshuQuestion): void {
  mutate((m) => {
    m.practice.questionId = q.id
    m.practice.mother = q.mother || ''
    m.practice.cardId = ''
    if (draftOf(q.id).trim()) m.practice.claim = ''
  })
  goW(router, 'practice', { question: q.id, step: 'write' })
}
</script>

<template>
  <div class="wenshu-bank min-w-0">
    <WenshuState
      :loading="lib.loading && !lib.loaded"
      :error="lib.error && !lib.loaded ? lib.error : ''"
      :empty="lib.loaded && !list.length && !detailQuestion"
      empty-title="这一类还是空的"
      empty-text="换个类型或关键词，或用「补录原题」新建。"
      @retry="reload"
    >
      <template #actions>
        <button type="button" class="btn-ink" @click="quickOpen = true">补录原题</button>
      </template>
    </WenshuState>

    <template v-if="lib.loaded">
      <section v-if="detailQuestion" class="wq-detail" aria-label="题目完整详情">
        <article v-for="q in detailQuestions" :key="q.id" class="wq-detail-card">
          <button type="button" class="wq-back" @click="closeQuestion">
            <ArrowLeft class="h-4 w-4" aria-hidden="true" />返回题目列表
          </button>

          <header class="wq-detail-head">
            <div class="wq-detail-meta">
              <span class="wq-detail-year">{{ q.year || '—' }}</span>
              <span class="chip border" :class="qGroup(q.type) === '真题' ? 'border-danger/30 bg-danger/[0.05] text-danger' : 'border-line text-ink-soft'">{{ q.region || '未标地区' }}</span>
              <span class="chip border border-line text-ink-soft">{{ qGroup(q.type) }}</span>
              <span v-if="q.edited" class="chip border border-warn/30 bg-warn/[0.06] text-warn">已改</span>
              <span v-if="q.mine" class="chip border border-warn/30 bg-warn/[0.06] text-warn">我补的</span>
            </div>
            <h2 ref="detailHeading" tabindex="-1" class="wq-detail-title">{{ questionPromptExcerpt(q, 72) }}</h2>
            <p class="wq-detail-sub">完整题目、可写角度与我的作答。返回后筛选和搜索会保留。</p>
          </header>

          <div class="wq-detail-body">
            <p class="wq-material">{{ q.material || '（还没有材料）' }}</p>

            <div class="grid gap-4 lg:grid-cols-2">
              <div>
                <p class="wq-label">可写角度</p>
                <ol v-if="(q.angles || []).length" class="mt-2 list-decimal space-y-1.5 pl-5">
                  <li v-for="a in q.angles" :key="a" class="break-words text-sm leading-7 text-ink-soft">{{ a }}</li>
                </ol>
                <p v-else class="mt-2 break-words text-xs leading-6 text-ink-faint">还没写角度，可在「修改本题」补两三条。</p>
                <p v-if="q.tips" class="mt-2.5 break-words rounded-xl bg-warn/[0.05] px-3.5 py-2.5 text-sm leading-6 text-warn">审题要点：{{ q.tips }}</p>
                <p class="wq-label mt-3">关键词</p>
                <div class="mt-1.5 flex flex-wrap gap-1.5">
                  <span v-for="k in q.keywords || []" :key="k" class="wq-keyword">{{ k }}</span>
                  <span v-if="!(q.keywords || []).length" class="text-xs text-ink-faint">未标</span>
                </div>
              </div>

              <div>
                <p class="wq-label">{{ relEssays(q).mode === 'theme' ? '同主题参考' : '对应范文' }}</p>
                <div v-if="relEssays(q).items.length" class="mt-2 space-y-1.5">
                  <button
                    v-for="e in relEssays(q).items"
                    :key="e.id"
                    type="button"
                    class="wq-related"
                    @click="goW(router, 'essays', { essay: e.id })"
                  >
                    <b class="block break-words text-sm font-medium text-ink">{{ e.title }}</b>
                    <span class="mt-0.5 block text-xs text-ink-faint">{{ e.score ? e.score + ' 分 · ' : '' }}{{ e.exam }}</span>
                  </button>
                </div>
                <p v-else class="mt-2 break-words text-xs leading-6 text-ink-faint">没有范文，可直接动笔</p>
              </div>
            </div>

            <div class="wq-draft">
              <div class="flex items-baseline justify-between">
                <p class="wq-label">我的作答</p>
                <span class="text-xs tabular-nums text-ink-faint">{{ count(draftOf(q.id)) }} 字</span>
              </div>
              <label :for="`qtext-${q.id}`" class="sr-only">我的作答</label>
              <textarea
                :id="`qtext-${q.id}`"
                :value="draftOf(q.id)"
                rows="5"
                class="input mt-2 block resize-y !text-base"
                placeholder="贴整篇或片段，写完可送去写作复盘。"
                @input="setDraft(q.id, ($event.target as HTMLTextAreaElement).value)"
              />
              <div class="mt-2.5 flex flex-wrap gap-2">
                <button type="button" class="btn-ink h-9" :disabled="!draftOf(q.id).trim()" @click="sendToRecap(q)">送去写作复盘</button>
                <button type="button" class="btn-ghost h-9" :disabled="!draftOf(q.id).trim()" @click="setDraft(q.id, '')">清空</button>
                <span class="self-center text-xs text-ink-faint">草稿会存进「我的练习」</span>
              </div>
            </div>

            <div class="flex flex-wrap gap-2">
              <button type="button" class="btn-ghost h-9" @click="openForm(q)"><Pencil class="h-3.5 w-3.5" aria-hidden="true" />修改本题</button>
              <button type="button" class="btn-ghost h-9" @click="sendToPractice(q)">去写全文 →</button>
              <button type="button" class="btn-ghost h-9" @click="copyText(q.material, '题面已复制')">复制题面</button>
              <button v-if="q.edited && !q.mine" type="button" class="btn-ghost h-9" @click="resetQuestion(q)"><RotateCcw class="h-3.5 w-3.5" aria-hidden="true" />恢复原样</button>
              <button v-if="q.mine" type="button" class="btn-ghost h-9 text-danger" @click="removeQuestion(q)"><Trash2 class="h-3.5 w-3.5" aria-hidden="true" />删除</button>
            </div>
          </div>
        </article>
      </section>

      <template v-else>
        <div class="mb-3 flex justify-end">
          <WebSearchButton default-target="library" />
        </div>

        <section class="card wq-intake mb-4 min-w-0 p-4" aria-label="原题补录">
          <div class="flex flex-wrap items-center gap-2">
            <b class="font-display text-lg font-medium text-ink">原题补录</b>
            <p class="min-w-0 break-words text-xs leading-5 text-ink-faint">题目入库后，范文和练习可挂到题下。</p>
            <div class="ml-auto flex flex-wrap gap-2">
              <button type="button" class="btn-ghost h-9" @click="quickOpen = !quickOpen">{{ quickOpen ? '收起' : '粘贴补录' }}</button>
              <button type="button" class="btn-ink h-9" @click="openForm()"><Plus class="h-4 w-4" aria-hidden="true" />新建原题</button>
            </div>
          </div>
          <div v-if="quickOpen" class="wq-form mt-3 rounded-xl bg-ink/[0.03] p-3.5">
            <label for="qi-mat" class="sr-only">题目材料原文</label>
            <textarea id="qi-mat" v-model="quick.material" rows="3" class="input block resize-y !text-base" placeholder="粘贴题目材料：引语 + 写作要求，其余可后补。" />
            <div class="mt-2 flex flex-wrap gap-2">
              <label for="qi-year" class="sr-only">年份</label>
              <input id="qi-year" v-model="quick.year" class="input h-10 w-20" placeholder="年份" />
              <label for="qi-region" class="sr-only">地区／卷别</label>
              <input id="qi-region" v-model="quick.region" class="input h-10 min-w-36 flex-1" placeholder="地区／卷别，如 浙江卷、杭州一模" />
              <label for="qi-type" class="sr-only">来源类型</label>
              <select id="qi-type" v-model="quick.type" class="input h-10 w-32">
                <option>模拟题</option>
                <option>真题</option>
                <option>学案练习</option>
              </select>
              <label for="qi-kw" class="sr-only">关键词</label>
              <input id="qi-kw" v-model="quick.keywords" class="input h-10 min-w-36 flex-1" placeholder="关键词，逗号分隔（可空）" />
              <button type="button" class="btn-ink h-10" @click="quickSave">存入真题库</button>
            </div>
            <p class="mt-2 text-xs leading-6 text-ink-faint">关键词留空按材料取词</p>
          </div>
        </section>

        <div class="wq-search mb-3">
          <Search class="h-4 w-4 shrink-0 text-ink-faint" aria-hidden="true" />
          <input
            v-model="keyword"
            type="search"
            class="wq-search-input"
            placeholder="在本库搜索年份、地区、材料、关键词"
            aria-label="在本库关键词搜索"
            @keydown.esc="keyword = ''"
          />
          <button v-if="keyword" type="button" class="wq-search-clear" aria-label="清空搜索" @click="keyword = ''">
            <X class="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>

        <div class="mb-3 flex flex-wrap items-center gap-1.5" aria-label="按来源筛选">
          <button
            type="button"
            class="chip border"
            :class="!groupFilter ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
            :aria-pressed="!groupFilter"
            @click="groupFilter = ''"
          >全部</button>
          <button
            v-for="g in groups"
            :key="g"
            type="button"
            class="chip border"
            :class="groupFilter === g ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
            :aria-pressed="groupFilter === g"
            @click="groupFilter = g"
          >{{ g }}</button>
        </div>
        <div class="mb-4 flex flex-wrap items-center gap-1.5" aria-label="按年份筛选">
          <button
            type="button"
            class="chip border"
            :class="!yearFilter ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
            :aria-pressed="!yearFilter"
            @click="yearFilter = ''"
          >全年份</button>
          <button
            v-for="y in years"
            :key="y"
            type="button"
            class="chip border"
            :class="yearFilter === y ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
            :aria-pressed="yearFilter === y"
            @click="yearFilter = y"
          >{{ y }}</button>
        </div>

        <FilterResults class="wq-list">
          <article
            v-for="q in list"
            :id="`question-${q.id}`"
            :key="q.id"
            class="wq-card"
            :class="{ 'is-preview': previewId === q.id }"
          >
            <button
              :id="`question-head-${q.id}`"
              type="button"
              class="wq-card-head"
              :aria-expanded="previewId === q.id"
              :aria-controls="`question-preview-${q.id}`"
              @click="togglePreview(q.id)"
              @keydown.escape="closePreview(q.id)"
            >
              <span class="wq-year">{{ q.year || '—' }}</span>
              <span class="wq-prompt">{{ questionPromptExcerpt(q) }}</span>
              <span class="wq-toggle-icon" :class="{ 'is-open': previewId === q.id }" aria-hidden="true">
                <svg width="14" height="14" viewBox="0 0 14 14" fill="none"><path d="M3 5l4 4 4-4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>
              </span>
            </button>

            <Transition name="wq-expand">
              <div
                v-if="previewId === q.id"
                :id="`question-preview-${q.id}`"
                class="wq-preview"
                role="region"
                :aria-label="`${q.year || '题目'} 预览`"
              >
                <p class="wq-preview-text">{{ questionPreviewExcerpt(q) }}</p>
                <div class="wq-preview-meta">
                  <span class="chip border" :class="qGroup(q.type) === '真题' ? 'border-danger/30 bg-danger/[0.05] text-danger' : 'border-line text-ink-soft'">{{ q.region || '未标地区' }}</span>
                  <span class="chip border border-line text-ink-soft">{{ qGroup(q.type) }}</span>
                  <span v-if="q.edited" class="chip border border-warn/30 bg-warn/[0.06] text-warn">已改</span>
                  <span v-if="q.mine" class="chip border border-warn/30 bg-warn/[0.06] text-warn">我补的</span>
                  <span v-for="k in (q.keywords || []).slice(0, 3)" :key="k" class="chip border border-chinese/25 text-chinese">{{ k }}</span>
                  <span class="ml-auto shrink-0 text-xs text-ink-faint">{{ relEssays(q).items.length ? relEssays(q).items.length + ' 篇范文' : '待写' }}</span>
                </div>
                <div class="mt-3 flex flex-wrap items-center gap-2">
                  <button type="button" class="btn-ink h-9" @click="openQuestion(q.id)">打开完整题目</button>
                  <button
                    type="button"
                    class="wq-collapse-btn"
                    :aria-controls="`question-preview-${q.id}`"
                    @click="closePreview(q.id)"
                    @keydown.escape="closePreview(q.id)"
                  >
                    <svg width="12" height="12" viewBox="0 0 14 14" fill="none" aria-hidden="true"><path d="M11 9l-4-4-4 4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>
                    收起
                  </button>
                </div>
              </div>
            </Transition>
          </article>
        </FilterResults>
      </template>
    </template>

    <div v-if="form" class="fixed inset-0 z-40 flex items-end justify-center bg-ink/40 p-3 sm:items-center" @click.self="form = null">
      <div class="card wq-form wq-form-card max-h-[88vh] w-full max-w-2xl overflow-y-auto p-5" role="dialog" aria-modal="true">
        <h2 class="font-display text-xl font-medium text-ink">{{ questions.some((q) => q.id === form!.id) ? '修改原题' : '补录原题' }}</h2>
        <p class="mt-1 text-xs leading-6 text-ink-faint">只改你的「我的练习」，书库原版不变。</p>
        <div class="mt-4 space-y-3">
          <div class="grid gap-3 sm:grid-cols-3">
            <div>
              <label for="fq-year" class="label">年份</label>
              <input id="fq-year" v-model="form.year" class="input" />
            </div>
            <div>
              <label for="fq-region" class="label">地区／卷别</label>
              <input id="fq-region" v-model="form.region" class="input" placeholder="浙江卷 / 杭州一模" />
            </div>
            <div>
              <label for="fq-type" class="label">来源类型</label>
              <select id="fq-type" v-model="form.type" class="input h-10">
                <option>真题</option>
                <option>模拟题</option>
                <option>学案练习</option>
              </select>
            </div>
          </div>
          <div>
            <label for="fq-material" class="label">题目材料原文（引语 + 写作要求）</label>
            <textarea id="fq-material" v-model="form.material" rows="5" class="input block resize-y !text-base" />
          </div>
          <div>
            <label for="fq-angles" class="label">可写角度（一行一条）</label>
            <textarea id="fq-angles" v-model="form.angles" rows="3" class="input block resize-y !text-base" placeholder="从「哪一个词语」入手，写语义位移" />
          </div>
          <div>
            <label for="fq-tips" class="label">审题要点（可空）</label>
            <input id="fq-tips" v-model="form.tips" class="input" placeholder="这题最容易写错的地方" />
          </div>
          <div>
            <label for="fq-kw" class="label">关键词（逗号分隔）</label>
            <input id="fq-kw" v-model="form.keywords" class="input" />
          </div>
        </div>
        <div class="mt-4 flex flex-wrap justify-end gap-2">
          <button type="button" class="btn-ghost" @click="form = null">取消</button>
          <button type="button" class="btn-ink" @click="saveForm">{{ questions.some((q) => q.id === form!.id) ? '保存修改' : '存入真题库' }}</button>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.wenshu-bank {
  --wq-accent: rgb(var(--c-chinese));
  --wq-accent-soft: rgb(var(--c-chinese) / 0.08);
  --wq-paper: var(--c-paper);
  --wq-surface: var(--c-surface);
  --wq-line: var(--c-line);
}

.wq-search {
  display: flex;
  min-height: 2.75rem;
  align-items: center;
  gap: 0.55rem;
  border: 1px solid var(--wq-line);
  border-radius: 0.8rem;
  background:
    linear-gradient(180deg, rgb(255 255 255 / 0.34), transparent 70%),
    var(--wq-paper);
  padding: 0 0.85rem;
  box-shadow: inset 0 1px 0 rgb(255 255 255 / 0.4);
}

.wq-search:focus-within {
  border-color: rgb(var(--c-chinese) / 0.38);
  box-shadow: 0 0 0 3px rgb(var(--c-chinese) / 0.08);
}

.wq-search-input {
  min-width: 0;
  flex: 1;
  border: 0;
  background: transparent;
  padding: 0.65rem 0;
  color: rgb(var(--c-ink));
  font-size: 0.875rem;
  outline: none;
}

.wq-search-input::placeholder {
  color: rgb(var(--c-ink-faint));
}

.wq-search-clear {
  display: grid;
  width: 1.65rem;
  height: 1.65rem;
  flex: none;
  place-items: center;
  border-radius: 999px;
  color: rgb(var(--c-ink-faint));
  transition: background var(--dur-base) var(--ease-soft), color var(--dur-base) var(--ease-soft);
}

.wq-search-clear:hover {
  background: rgb(var(--c-ink) / 0.06);
  color: rgb(var(--c-ink));
}

.wq-search-clear:focus-visible {
  outline: 2px solid var(--wq-accent);
  outline-offset: 1px;
}

.wq-list {
  display: grid;
  gap: 0.65rem;
}

.wq-card {
  overflow: hidden;
  border: 1px solid var(--wq-line);
  border-radius: 0.9rem;
  background:
    linear-gradient(90deg, var(--wq-accent-soft), transparent 22%),
    var(--wq-surface);
  box-shadow: 0 1px 0 rgb(255 255 255 / 0.36);
  transition: border-color var(--dur-base) var(--ease-soft), box-shadow var(--dur-base) var(--ease-soft);
}

.wq-card:hover,
.wq-card.is-preview {
  border-color: rgb(var(--c-chinese) / 0.24);
  box-shadow: 0 3px 12px rgb(var(--c-ink) / 0.04);
}

.wq-card-head {
  display: grid;
  width: 100%;
  grid-template-columns: 3.9rem minmax(0, 1fr);
  align-items: baseline;
  gap: 0.9rem;
  padding: 0.9rem 1rem;
  text-align: left;
}

.wq-card-head:focus-visible {
  outline: 2px solid var(--wq-accent);
  outline-offset: -2px;
}

.wq-year {
  color: var(--wq-accent);
  font-family: var(--font-display);
  font-size: 1.05rem;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.02em;
}

.wq-prompt {
  display: -webkit-box;
  overflow: hidden;
  color: rgb(var(--c-ink));
  font-size: 0.95rem;
  line-height: 1.65;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.wq-preview {
  border-top: 1px dashed rgb(var(--c-chinese) / 0.2);
  margin: 0 1rem;
  padding: 0.8rem 0 1rem 4.8rem;
}

.wq-preview-text {
  color: rgb(var(--c-ink-soft));
  font-size: 0.84rem;
  line-height: 1.7;
}

.wq-preview-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.35rem;
  margin-top: 0.65rem;
}

.wq-detail {
  max-width: 64rem;
}

.wq-detail-card {
  border: 1px solid var(--wq-line);
  border-radius: 1rem;
  background: var(--wq-surface);
  padding: 1rem;
}

.wq-back {
  display: inline-flex;
  min-height: 2.5rem;
  align-items: center;
  gap: 0.35rem;
  border-radius: 0.55rem;
  padding: 0 0.65rem;
  color: rgb(var(--c-ink-soft));
  font-size: 0.82rem;
  transition: background var(--dur-base) var(--ease-soft), color var(--dur-base) var(--ease-soft);
}

.wq-back:hover {
  background: rgb(var(--c-ink) / 0.05);
  color: rgb(var(--c-ink));
}

.wq-back:focus-visible {
  outline: 2px solid var(--wq-accent);
  outline-offset: 1px;
}

.wq-detail-head {
  border-bottom: 1px solid var(--wq-line);
  padding: 0.4rem 0 0.9rem;
}

.wq-detail-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.35rem;
}

.wq-detail-year {
  color: var(--wq-accent);
  font-family: var(--font-display);
  font-size: 1.35rem;
  font-weight: 500;
  font-variant-numeric: tabular-nums;
}

.wq-detail-title {
  margin-top: 0.55rem;
  color: rgb(var(--c-ink));
  font-family: var(--font-display);
  font-size: clamp(1.25rem, 3vw, 1.75rem);
  font-weight: 500;
  line-height: 1.35;
}

.wq-detail-title:focus-visible {
  outline: 2px solid var(--wq-accent);
  outline-offset: 3px;
}

.wq-detail-sub {
  margin-top: 0.35rem;
  color: rgb(var(--c-ink-faint));
  font-size: 0.78rem;
  line-height: 1.6;
}

.wq-detail-body {
  display: grid;
  gap: 1rem;
  padding-top: 0.9rem;
}

.wq-material {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  border-left: 2px solid rgb(var(--c-chinese) / 0.28);
  padding-left: 0.85rem;
  color: rgb(var(--c-ink-soft));
  font-size: 0.95rem;
  line-height: 1.9;
}

.wq-label {
  color: rgb(var(--c-ink-faint));
  font-size: 0.72rem;
  font-weight: 500;
  letter-spacing: 0.12em;
}

.wq-keyword {
  border: 1px solid rgb(var(--c-chinese) / 0.25);
  border-radius: 999px;
  padding: 0.1rem 0.6rem;
  color: var(--wq-accent);
  font-size: 0.75rem;
  line-height: 1.5;
}

.wq-related {
  display: block;
  width: 100%;
  border-radius: 0.65rem;
  background: rgb(var(--c-ink) / 0.03);
  padding: 0.55rem 0.75rem;
  text-align: left;
  transition: background var(--dur-base) var(--ease-soft);
}

.wq-related:hover {
  background: rgb(var(--c-chinese) / 0.07);
}

.wq-related:focus-visible {
  outline: 2px solid var(--wq-accent);
  outline-offset: 1px;
}

.wq-draft {
  border: 1px solid var(--wq-line);
  border-radius: 0.8rem;
  padding: 0.8rem;
}

.wq-form-card {
  border-top: 3px solid rgb(var(--c-chinese) / 0.45);
}

@media (max-width: 639px) {
  .wq-card-head {
    grid-template-columns: 3.2rem minmax(0, 1fr);
    gap: 0.65rem;
    padding: 0.8rem;
  }

  .wq-preview {
    margin: 0 0.8rem;
    padding-left: 0;
  }

  .wq-detail-card {
    padding: 0.8rem;
  }
}

/* Toggle chevron */
.wq-toggle-icon {
  flex-shrink: 0;
  margin-left: auto;
  color: rgb(var(--c-ink-faint));
  transition: transform var(--dur-base) var(--ease-soft), color var(--dur-base) var(--ease-soft);
}

.wq-card-head:hover .wq-toggle-icon {
  color: rgb(var(--c-ink-soft));
}

.wq-toggle-icon.is-open {
  transform: rotate(180deg);
  color: rgb(var(--c-chinese));
}

/* Collapse button inside preview */
.wq-collapse-btn {
  display: inline-flex;
  align-items: center;
  gap: 0.3rem;
  min-height: 2rem;
  padding: 0 0.65rem;
  border: 1px solid var(--wq-line);
  border-radius: 999px;
  background: transparent;
  color: rgb(var(--c-ink-soft));
  font-size: 0.78rem;
  letter-spacing: 0.02em;
  cursor: pointer;
  transition: background var(--dur-base) var(--ease-soft), border-color var(--dur-base) var(--ease-soft), color var(--dur-base) var(--ease-soft), transform var(--dur-base) var(--ease-soft);
}

.wq-collapse-btn:hover {
  background: rgb(var(--c-ink) / 0.05);
  border-color: rgb(var(--c-ink) / 0.18);
  color: rgb(var(--c-ink));
}

.wq-collapse-btn:active:not(:disabled) {
  transform: translateY(1px) scale(0.985);
  transition-duration: 80ms;
}

.wq-collapse-btn:focus-visible {
  outline: 2px solid var(--wq-accent);
  outline-offset: 2px;
}

/* Card-head column layout: year | prompt | chevron */
.wq-card-head {
  grid-template-columns: 3.9rem minmax(0, 1fr) 1.4rem;
}

/* Expand/collapse transition */
.wq-expand-enter-active {
  transition: opacity var(--dur-enter) var(--ease-soft), transform var(--dur-enter) var(--ease-soft), max-height 260ms var(--ease-soft);
  overflow: hidden;
}

.wq-expand-leave-active {
  transition: opacity var(--dur-leave) var(--ease-soft), transform var(--dur-leave) var(--ease-soft), max-height 160ms var(--ease-soft);
  overflow: hidden;
  pointer-events: none;
}

.wq-expand-enter-from {
  opacity: 0;
  transform: translateY(-6px);
  max-height: 0;
}

.wq-expand-enter-to {
  max-height: 480px;
}

.wq-expand-leave-from {
  max-height: 480px;
}

.wq-expand-leave-to {
  opacity: 0;
  transform: translateY(-4px);
  max-height: 0;
}

@media (max-width: 639px) {
  .wq-card-head {
    grid-template-columns: 3.2rem minmax(0, 1fr) 1.4rem;
    gap: 0.65rem;
    padding: 0.8rem;
  }

  .wq-preview {
    margin: 0 0.8rem;
    padding-left: 0;
  }

  .wq-detail-card {
    padding: 0.8rem;
  }
}

@media (prefers-reduced-motion: reduce) {
  .wq-search-clear,
  .wq-card,
  .wq-back,
  .wq-related,
  .wq-toggle-icon,
  .wq-collapse-btn {
    transition: none !important;
  }

  .wq-expand-enter-active,
  .wq-expand-leave-active {
    transition: opacity var(--dur-fast) !important;
  }

  .wq-expand-enter-from,
  .wq-expand-leave-to {
    transform: none !important;
    max-height: none !important;
  }

  .wq-expand-enter-to,
  .wq-expand-leave-from {
    max-height: none !important;
  }
}
</style>
