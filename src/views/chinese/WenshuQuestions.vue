<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Pencil, Plus, RotateCcw, Search, Trash2 } from 'lucide-vue-next'
import { autoKw, count, qGroup } from './wenshuEngine'
import { useWenshuLibrary } from './wenshuApi'
import { goW } from './wenshuNav'
import { copyText, setHandoff, showToast, useWenshuMe } from './wenshuStore'
import type { WenshuQuestion } from './wenshuTypes'
import WebSearchButton from '@/components/search/WebSearchButton.vue'
import WenshuState from './WenshuState.vue'

const route = useRoute()
const router = useRouter()
const { state: lib, ensure, reload } = useWenshuLibrary()
const { me, ensure: ensureMe, mutate } = useWenshuMe()

onMounted(() => {
  void ensure()
  void ensureMe()
})

const groupFilter = ref('')
const yearFilter = ref('')
const openIds = ref<Set<string>>(new Set())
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

const groups = computed(() => {
  const gs = ['真题', '模拟题', '学案练习']
  const counts: Record<string, number> = {}
  gs.forEach((g) => { counts[g] = 0 })
  questions.value.forEach((q) => {
    const g = qGroup(q.type)
    counts[g] = (counts[g] || 0) + 1
  })
  return gs.map((g) => ({ g, n: counts[g] || 0 }))
})

const list = computed(() => {
  let out = questions.value.slice()
  if (groupFilter.value) out = out.filter((q) => qGroup(q.type) === groupFilter.value)
  if (yearFilter.value) out = out.filter((q) => String(q.year) === yearFilter.value)
  return out
})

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

function toggle(id: string): void {
  const next = new Set(openIds.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  openIds.value = next
}

watch(() => route.query.question, (id) => {
  if (typeof id === 'string' && id) openIds.value = new Set([id])
}, { immediate: true })

function briefOf(q: WenshuQuestion): string {
  const s = String(q.material || '').replace(/\s*\n\s*/g, ' ')
  return s.slice(0, 100) + (s.length > 100 ? '……' : '')
}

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

function sendToRewrite(q: WenshuQuestion): void {
  const text = draftOf(q.id).trim()
  if (!text) {
    showToast('先写下或贴上一段作答')
    return
  }
  setHandoff({ target: 'rewrite', text, topicText: q.material })
  goW(router, 'rewrite', { from: 'question:' + q.id })
  showToast('已带入片段修改')
}

function sendToParse(q: WenshuQuestion): void {
  const text = draftOf(q.id).trim()
  if (!text) {
    showToast('先写下或贴上一段作答')
    return
  }
  setHandoff({ target: 'parse', text, topicText: q.material })
  goW(router, 'parse', { from: 'question:' + q.id })
  showToast('已带入结构分析')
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
  <div class="min-w-0">
    <div class="mb-3 flex justify-end">
      <WebSearchButton default-target="library" />
    </div>

    <WenshuState
      :loading="lib.loading && !lib.loaded"
      :error="lib.error && !lib.loaded ? lib.error : ''"
      :empty="lib.loaded && !list.length"
      empty-title="这一类还是空的"
      empty-text="换个类型，或用「补录原题」新建。"
      @retry="reload"
    >
      <template #actions>
        <button type="button" class="btn-ink" @click="quickOpen = true">补录原题</button>
      </template>
    </WenshuState>

    <template v-if="lib.loaded">
      <section class="card mb-4 min-w-0 p-4" aria-label="原题补录">
        <div class="flex flex-wrap items-center gap-2">
          <b class="font-display text-lg font-medium text-ink">原题补录</b>
          <p class="min-w-0 break-words text-xs leading-5 text-ink-faint">题目入库后，范文和练习可挂到题下。</p>
          <div class="ml-auto flex flex-wrap gap-2">
            <button type="button" class="btn-ghost h-9" @click="quickOpen = !quickOpen">{{ quickOpen ? '收起' : '粘贴补录' }}</button>
            <button type="button" class="btn-ink h-9" @click="openForm()"><Plus class="h-4 w-4" aria-hidden="true" />新建原题</button>
          </div>
        </div>
        <div v-if="quickOpen" class="mt-3 rounded-xl bg-ink/[0.03] p-3.5">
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

      <div class="mb-3 flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          class="chip border"
          :class="!groupFilter ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
          @click="groupFilter = ''"
        >全部 {{ questions.length }}</button>
        <button
          v-for="g in groups"
          :key="g.g"
          type="button"
          class="chip border"
          :class="groupFilter === g.g ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
          @click="groupFilter = g.g"
        >{{ g.g }} <span class="opacity-60">{{ g.n }}</span></button>
      </div>
      <div class="mb-4 flex flex-wrap items-center gap-1.5">
        <button
          type="button"
          class="chip border"
          :class="!yearFilter ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
          @click="yearFilter = ''"
        >全年份</button>
        <button
          v-for="y in years"
          :key="y"
          type="button"
          class="chip border"
          :class="yearFilter === y ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
          @click="yearFilter = y"
        >{{ y }}</button>
        <span class="ml-auto text-xs text-ink-faint">当前显示 {{ list.length }} 道</span>
      </div>

      <div class="space-y-3">
        <article v-for="q in list" :key="q.id" class="card min-w-0 p-4 sm:p-5">
          <button type="button" class="flex w-full flex-wrap items-baseline gap-2 text-left" :aria-expanded="openIds.has(q.id)" @click="toggle(q.id)">
            <span class="font-display text-lg font-medium tabular-nums text-ink">{{ q.year || '—' }}</span>
            <span class="chip border" :class="qGroup(q.type) === '真题' ? 'border-danger/30 bg-danger/[0.05] text-danger' : 'border-line text-ink-soft'">{{ q.region || '未标地区' }}</span>
            <span class="chip border border-line text-ink-soft">{{ qGroup(q.type) }}</span>
            <span v-if="q.edited" class="chip border border-warn/30 bg-warn/[0.06] text-warn">已改</span>
            <span v-if="q.mine" class="chip border border-warn/30 bg-warn/[0.06] text-warn">我补的</span>
            <span v-for="k in (q.keywords || []).slice(0, 3)" :key="k" class="chip border border-chinese/25 text-chinese">{{ k }}</span>
            <span class="min-w-0 flex-1 basis-full break-words text-xs leading-5 text-ink-faint sm:basis-auto">{{ briefOf(q) }}</span>
            <span class="shrink-0 text-xs text-ink-faint">{{ relEssays(q).items.length ? relEssays(q).items.length + ' 篇范文' : '待写' }}</span>
          </button>

          <div v-if="openIds.has(q.id)" class="mt-4 space-y-4">
            <p class="break-words whitespace-pre-wrap text-[15px] leading-8 text-ink-soft">{{ q.material || '（还没有材料）' }}</p>

            <div class="grid gap-4 lg:grid-cols-2">
              <div>
                <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">可写角度</p>
                <ol v-if="(q.angles || []).length" class="mt-2 list-decimal space-y-1.5 pl-5">
                  <li v-for="a in q.angles" :key="a" class="break-words text-sm leading-7 text-ink-soft">{{ a }}</li>
                </ol>
                <p v-else class="mt-2 break-words text-xs leading-6 text-ink-faint">还没写角度，可在「修改本题」补两三条。</p>
                <p v-if="q.tips" class="mt-2.5 break-words rounded-xl bg-warn/[0.05] px-3.5 py-2.5 text-sm leading-6 text-warn">审题要点：{{ q.tips }}</p>
                <p class="mt-3 text-xs font-medium tracking-[0.12em] text-ink-faint">关键词</p>
                <div class="mt-1.5 flex flex-wrap gap-1.5">
                  <span v-for="k in q.keywords || []" :key="k" class="rounded-full border border-chinese/25 px-2.5 py-0.5 text-xs leading-5 text-chinese">{{ k }}</span>
                  <span v-if="!(q.keywords || []).length" class="text-xs text-ink-faint">未标</span>
                </div>
              </div>

              <div>
                <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">{{ relEssays(q).mode === 'theme' ? '同主题参考' : '对应范文' }}</p>
                <div v-if="relEssays(q).items.length" class="mt-2 space-y-1.5">
                  <button
                    v-for="e in relEssays(q).items"
                    :key="e.id"
                    type="button"
                    class="block w-full rounded-lg bg-ink/[0.03] px-3 py-2 text-left"
                    @click="goW(router, 'essays', { essay: e.id })"
                  >
                    <b class="block break-words text-sm font-medium text-ink">{{ e.title }}</b>
                    <span class="mt-0.5 block text-xs text-ink-faint">{{ e.score ? e.score + ' 分 · ' : '' }}{{ e.exam }}</span>
                  </button>
                </div>
                <p v-else class="mt-2 break-words text-xs leading-6 text-ink-faint">没有范文，可直接动笔</p>
              </div>
            </div>

            <div class="rounded-xl border border-line p-3.5">
              <div class="flex items-baseline justify-between">
                <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">我的作答</p>
                <span class="text-xs tabular-nums text-ink-faint">{{ count(draftOf(q.id)) }} 字</span>
              </div>
              <label :for="`qtext-${q.id}`" class="sr-only">我的作答</label>
              <textarea
                :id="`qtext-${q.id}`"
                :value="draftOf(q.id)"
                rows="5"
                class="input mt-2 block resize-y !text-base"
                placeholder="贴整篇或片段，写完可送去诊断或结构分析。"
                @input="setDraft(q.id, ($event.target as HTMLTextAreaElement).value)"
              />
              <div class="mt-2.5 flex flex-wrap gap-2">
                <button type="button" class="btn-ink h-9" :disabled="!draftOf(q.id).trim()" @click="sendToRewrite(q)">诊断这段</button>
                <button type="button" class="btn-ghost h-9" :disabled="!draftOf(q.id).trim()" @click="sendToParse(q)">解析归档</button>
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
      </div>
    </template>

    <div v-if="form" class="fixed inset-0 z-40 flex items-end justify-center bg-ink/40 p-3 sm:items-center" @click.self="form = null">
      <div class="card max-h-[88vh] w-full max-w-2xl overflow-y-auto p-5" role="dialog" aria-modal="true">
        <h2 class="font-display text-xl font-medium text-ink">{{ questions.some((q) => q.id === form!.id) ? '修改原题' : '补录原题' }}</h2>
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
          <p class="text-xs text-ink-faint">只改你的「我的练习」，书库原版不变。</p>
        </div>
        <div class="mt-4 flex flex-wrap justify-end gap-2">
          <button type="button" class="btn-ghost" @click="form = null">取消</button>
          <button type="button" class="btn-ink" @click="saveForm">{{ questions.some((q) => q.id === form!.id) ? '保存修改' : '存入真题库' }}</button>
        </div>
      </div>
    </div>
  </div>
</template>
