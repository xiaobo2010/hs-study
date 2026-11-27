<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { PenLine, Sparkles } from 'lucide-vue-next'
import {
  buildSkeleton,
  classifyTheme,
  count,
  diagnose,
  highlight,
  rewriteLite,
  SLOT_HINT,
} from './wenshuEngine'
import { useWenshuLibrary } from './wenshuApi'
import { buildRewriteReference, composeReviewPrompt, stableReviewKey } from './wenshuAi'
import { copyText, showToast, takeHandoff, useWenshuMe } from './wenshuStore'
import { useCoachStore, type CoachContext } from '@/stores/coach'
import { useAuthStore } from '@/stores/auth'
import type { WenshuDiagnoseResult, WenshuFrame } from './wenshuTypes'
import WenshuAiReview from './WenshuAiReview.vue'
import WenshuState from './WenshuState.vue'

const route = useRoute()
const { state: lib, ensure, reload } = useWenshuLibrary()
const { me, ensure: ensureMe, mutate } = useWenshuMe()
const coach = useCoachStore()
const auth = useAuthStore()

const SAMPLE_TEXT = '随着社会的发展，人们越来越重视传统文化。我觉得传统文化非常的重要，它是我们民族的根。然后我们可以看到，现在很多年轻人开始穿汉服，这说明传统文化正在复兴。就拿故宫来说，它有很多文物，这些文物很多都很有价值，特别值得我们去了解和学习。我认为，我们应该多去博物馆，这样才能更好地传承文化。综上所述，传统文化的传承需要我们每个人的努力。'

const rulesOn = ref(false)
const tab = ref<'lite' | 'skel'>('lite')
const from = ref('')
const reviewOpen = ref(false)
const reviewKey = ref('')
const reviewBody = ref('')
const adoptedPrev = ref('')

onMounted(() => {
  void ensure()
  void ensureMe()
  const handoff = takeHandoff('rewrite')
  if (handoff) mutate((m) => { m.drafts.rewrite = handoff.text })
  const f = route.query.from
  if (typeof f === 'string') from.value = f
})

const text = computed({
  get: () => me.drafts.rewrite,
  set: (v: string) => { mutate((m) => { m.drafts.rewrite = v }) },
})

const report = computed(() => (rulesOn.value ? diagnose(text.value) : null))
const lite = computed(() => (rulesOn.value ? rewriteLite(text.value) : null))
const skel = computed(() => (rulesOn.value ? buildSkeleton(text.value) : null))

const marked = computed(() => (report.value ? highlight(text.value, report.value.hits) : ''))

const themes = computed(() => (report.value ? classifyTheme(text.value) : []))

function framesFor(r: WenshuDiagnoseResult | null): WenshuFrame[] {
  if (!r) return []
  const frames = lib.data?.frames ?? []
  if (!frames.length) return []
  const matched = new Set(r.patterns ?? [])
  const matchedCats = new Set(frames.filter((f) => matched.has(f.id)).map((f) => f.cat))
  const preferred = ['对举', '定性', '升维', '设问']
  const missing = preferred.filter((c) => !matchedCats.has(c))
  const out = frames.filter((f) => missing.includes(f.cat)).slice(0, 3)
  return out.length ? out : frames.slice(0, 3)
}

const suggestionFrames = computed(() => framesFor(report.value))

const lvName: Record<string, string> = { h: '重', m: '中', l: '轻' }

function referenceFor(content: string): string {
  const r = diagnose(content)
  return buildRewriteReference({
    report: r,
    lite: rewriteLite(content),
    skel: buildSkeleton(content),
    frames: framesFor(r),
  })
}

function run(): void {
  if (count(text.value) < 4) {
    showToast('先写几句再生成参考')
    return
  }
  rulesOn.value = true
}

const reviewReference = computed(() => referenceFor(text.value))
const reviewContext = computed<CoachContext>(() => ({
  subject: 'chinese',
  title: '片段评审与修改',
  source: `wenshu:rewrite:${reviewKey.value || 'pending'}`,
}))

function openReview(): void {
  if (count(text.value) < 4) {
    showToast('先写几句再请 AI 评审')
    return
  }
  const plan = composeReviewPrompt('rewrite', '请先评价，再给一版完整修改稿。', text.value, referenceFor(text.value))
  if (plan.needsConfirm) {
    showToast('原文超长，请先精简')
    return
  }
  if (plan.referenceTruncated) showToast('机器参考已截短')
  reviewBody.value = text.value
  reviewKey.value = stableReviewKey(`rewrite:${from.value}`, text.value)
  reviewOpen.value = true
}

function clearAll(): void {
  text.value = ''
  rulesOn.value = false
  reviewOpen.value = false
  reviewKey.value = ''
  reviewBody.value = ''
  adoptedPrev.value = ''
  showToast('已清空')
}

function useLite(): void {
  if (!lite.value) return
  text.value = lite.value.text
  showToast('已用机器整理稿替换')
}

function adoptAi(draft: string): void {
  const next = draft.trim()
  if (!next) return
  adoptedPrev.value = text.value
  text.value = next
  reviewOpen.value = false
  showToast('已采纳，可「恢复采纳前」')
}

function undoAdopt(): void {
  if (!adoptedPrev.value) return
  text.value = adoptedPrev.value
  adoptedPrev.value = ''
  showToast('已恢复采纳前内容')
}

function savePassageRevision(content: string, kind: string, notes: string[]): void {
  if (!from.value.startsWith('pass:')) return
  const txt = content.trim()
  if (!txt) {
    showToast('这一稿是空的')
    return
  }
  const id = from.value.slice(5)
  let missing = false
  mutate((m) => {
    const p = m.myPassages.find((x) => x.id === id)
    if (!p) {
      missing = true
      return
    }
    p.rev = { t: txt, at: Date.now(), kind, notes: notes.slice(0, 6) }
  })
  showToast(missing ? '这段已经不在了' : '改后稿已存回我的语段')
}

function saveBack(): void {
  const lv = lite.value
  const sk = skel.value
  if (!lv || !sk) return
  const content = tab.value === 'skel' ? sk.rows.filter((r) => r.filled).map((r) => r.t).join('') : lv.text
  savePassageRevision(content, tab.value === 'skel' ? 'plus' : 'lite', lv.notes)
}

function saveAiBack(draft: string): void {
  savePassageRevision(draft, 'ai', ['AI 评审稿；人工确认后保存'])
}

watch(text, (next) => {
  if (rulesOn.value) rulesOn.value = rulesOn.value && count(next) >= 4
  if (reviewOpen.value && next !== reviewBody.value) {
    const conv = coach.activeConversation
    const ours = (conv?.context?.source ?? '').startsWith('wenshu:rewrite:')
    if (!ours || (conv?.messages.length ?? 0) === 0) {
      reviewBody.value = next
      return
    }
    reviewOpen.value = false
    showToast('原文已改动，评审已关闭')
  }
})

watch(from, () => {
  reviewOpen.value = false
  reviewKey.value = ''
  reviewBody.value = ''
  adoptedPrev.value = ''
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
      @retry="reload"
    />

    <p v-if="from" class="mb-4 flex flex-wrap items-center gap-2 rounded-xl bg-chinese/[0.04] px-3.5 py-2.5 text-sm text-ink-soft">
      <span class="chip border border-danger/25 bg-danger/[0.05] text-danger">正在改</span>
      <span class="break-words">来源：{{ from.startsWith('pass:') ? '我的语段' : from.startsWith('question:') ? '真题作答' : from.startsWith('practice:') ? '主题练习' : '语段仿写' }}</span>
      <button type="button" class="btn-ghost ml-auto h-8" @click="from = ''">取消关联</button>
    </p>

    <div class="grid items-start gap-4 xl:grid-cols-2">
      <div class="min-w-0 space-y-4">
        <section class="card paper-workspace min-w-0 p-4 sm:p-5" aria-label="我的片段">
          <div class="flex items-baseline justify-between">
            <b class="font-display text-lg font-medium text-ink">我的片段</b>
            <span class="text-xs tabular-nums text-ink-faint">{{ count(text) }} 字</span>
          </div>
          <label for="rw-input" class="sr-only">我的片段</label>
          <textarea
            id="rw-input"
            v-model="text"
            rows="9"
            class="input mt-2 block resize-y !text-base sm:min-h-[16rem]"
            placeholder="贴一段你写的文字（200—800 字最好用）。"
            @keydown.ctrl.enter.prevent="openReview"
            @keydown.meta.enter.prevent="openReview"
          />
          <div class="mt-2.5 flex flex-wrap gap-2">
            <button type="button" class="btn-ink h-10" @click="openReview"><Sparkles class="h-4 w-4" aria-hidden="true" />请 AI 评审并修改</button>
            <button type="button" class="btn-ghost h-10" @click="run"><PenLine class="h-4 w-4" aria-hidden="true" />生成机器参考</button>
            <button type="button" class="btn-ghost h-10" @click="text = SAMPLE_TEXT; run()">填一段示例（示例内容）</button>
            <button type="button" class="btn-ghost h-10" @click="clearAll">清空</button>
            <button type="button" class="btn-ghost h-10" :disabled="!text.trim()" @click="copyText(text, '已复制')">复制</button>
            <span class="self-center text-xs text-ink-faint">Ctrl / ⌘ + Enter 也可请 AI 评审</span>
          </div>
        </section>

        <section v-if="report" class="card min-w-0 p-4 sm:p-5" aria-label="标注视图">
          <div class="flex flex-wrap items-baseline gap-2">
            <b class="font-display text-lg font-medium text-ink">标注视图 · 规则参考</b>
            <span class="ml-auto text-xs text-ink-faint">
              <span class="bg-danger/10 px-1">长句</span>
              <span class="ml-1 bg-warn/10 px-1">口语</span>
              <span class="ml-1 bg-chinese/10 px-1">套话</span>
            </span>
          </div>
          <p class="mt-2.5 break-words whitespace-pre-wrap text-[15px] leading-8 text-ink-soft" v-html="marked" />
          <p class="mt-2 text-xs leading-6 text-ink-faint">规则命中，可能误报</p>
        </section>
      </div>

      <div class="min-w-0 space-y-4">
        <WenshuAiReview
          v-if="reviewKey"
          :open="reviewOpen"
          :context="reviewContext"
          :body="text"
          :reference="reviewReference"
          mode="rewrite"
          :context-key="reviewKey"
          adopt-label="采纳到编辑框"
          :can-save="from.startsWith('pass:')"
          :can-undo="!!adoptedPrev"
          @adopt="adoptAi"
          @undo="undoAdopt"
          @save="saveAiBack"
          @reset="adoptedPrev = ''"
          @close="reviewOpen = false"
        />

        <section v-if="!report && !reviewOpen" class="card min-w-0 p-5" aria-label="等待评审">
          <h2 class="font-display text-lg font-medium text-ink">先让 AI 读，再决定怎么改</h2>
          <p class="mt-2 break-words text-sm leading-7 text-ink-faint">点「请 AI 评审并修改」开始</p>
        </section>

        <template v-if="report">
          <section class="card min-w-0 border border-warn/25 bg-warn/[0.04] p-4 sm:p-5" aria-label="机器参考说明">
            <div class="flex flex-wrap items-baseline gap-2">
              <b class="font-display text-lg font-medium text-ink">机器参考</b>
              <span class="chip border border-warn/30 bg-warn/[0.06] text-warn">规则引擎 · 可能误报</span>
            </div>
            <p class="mt-2 text-sm leading-7 text-ink-soft">不是评分，不会自动改原文</p>
          </section>

          <section class="card min-w-0 p-4 sm:p-5" aria-label="句长分布参考">
            <b class="font-display text-lg font-medium text-ink">参考 · 句长分布</b>
            <div class="mt-3 flex h-16 items-end gap-1">
              <i
                v-for="(n, i) in report.lenDist.slice(0, 46)"
                :key="i"
                class="min-w-1 flex-1 rounded-t"
                :class="n > 55 ? 'bg-danger/70' : n > 38 ? 'bg-warn/70' : 'bg-chinese/60'"
                :style="{ height: `${Math.max(6, Math.round(n / Math.max(...report.lenDist, 1) * 100))}%` }"
                :title="`${n} 字`"
              />
            </div>
            <div class="mt-3 grid grid-cols-2 gap-2 text-sm text-ink-soft">
              <span>字数 <b class="tabular-nums text-ink">{{ report.words }}</b></span>
              <span>句数 <b class="tabular-nums text-ink">{{ report.sents }}</b></span>
              <span>平均句长 <b class="tabular-nums text-ink">{{ report.avgLen }} 字</b></span>
              <span>起伏 <b class="tabular-nums text-ink">{{ report.sd }}</b></span>
            </div>
            <p class="mt-2 text-xs leading-6 text-ink-faint">{{ report.rhythm }}。规则区间（均长 24—34 字、起伏 12—24）只作参考。</p>
          </section>

          <section class="card min-w-0 p-4 sm:p-5" aria-label="形式问题参考">
            <b class="font-display text-lg font-medium text-ink">参考 · 形式命中 · {{ report.issues.length }} 项</b>
            <p v-if="!report.issues.length" class="mt-2 text-sm leading-6 text-ink-soft">形式没命中，不等于论证合格</p>
            <div v-else class="mt-3 space-y-3">
              <div v-for="issue in report.issues" :key="issue.title" class="rounded-xl border-l-2 py-1 pl-3.5 pr-2" :class="issue.lv === 'h' ? 'border-danger' : issue.lv === 'm' ? 'border-warn' : 'border-line'">
                <div class="flex flex-wrap items-baseline gap-2">
                  <span class="chip border border-line text-ink-soft">规则 · {{ lvName[issue.lv] }}</span>
                  <b class="break-words text-sm font-medium text-ink">{{ issue.title }}</b>
                </div>
                <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">{{ issue.detail }}</p>
                <p class="mt-1 break-words text-sm leading-7 text-ink-faint">规则推测：{{ issue.advice }}（可能误报）</p>
              </div>
            </div>
          </section>

          <section v-if="themes.length" class="card min-w-0 p-4 sm:p-5" aria-label="话题词参考">
            <b class="font-display text-lg font-medium text-ink">参考 · 规则粗判的话题词</b>
            <div class="mt-2 flex flex-wrap gap-1.5">
              <span v-for="t in themes" :key="t.key" class="rounded-full border border-chinese/25 px-2.5 py-0.5 text-xs leading-5 text-chinese">{{ t.key }}</span>
            </div>
            <p class="mt-2 text-xs leading-6 text-ink-faint">按关键词粗判，可能误判；判得不准，可能说明你的表达够独特。</p>
          </section>

          <section class="card min-w-0 p-4 sm:p-5" aria-label="句式参考">
            <b class="font-display text-lg font-medium text-ink">参考 · 素材库句式 · {{ suggestionFrames.length }} 条</b>
            <p class="mt-1 text-xs leading-6 text-ink-faint">表达素材，可选用</p>
            <div class="mt-3 space-y-3">
              <div v-for="f in suggestionFrames" :key="f.id" class="rounded-xl bg-ink/[0.03] p-3.5">
                <div class="flex flex-wrap items-center gap-2">
                  <span class="chip border border-danger/25 bg-danger/[0.05] text-danger">{{ f.cat }}</span>
                  <b class="break-words text-sm font-medium text-ink">{{ f.name }}</b>
                  <button type="button" class="btn-ghost ml-auto h-8" @click="copyText(f.template, '句式模板已复制')">复制</button>
                </div>
                <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">{{ f.template }}</p>
                <p class="mt-1 break-words text-xs leading-6 text-ink-faint">例：{{ f.example }}{{ f.use ? ' · ' + f.use : '' }}</p>
              </div>
            </div>
          </section>
        </template>
      </div>
    </div>

    <section v-if="lite && skel" class="card mt-4 min-w-0 p-4 sm:p-5" aria-label="机器整理参考">
      <div class="flex flex-wrap items-center gap-2">
        <b class="font-display text-lg font-medium text-ink">机器整理参考</b>
        <span class="chip border border-warn/30 bg-warn/[0.06] text-warn">规则生成 · 可能改坏句子</span>
        <div class="flex gap-1.5">
          <button type="button" class="chip border" :class="tab === 'lite' ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'" @click="tab = 'lite'">整理稿</button>
          <button type="button" class="chip border" :class="tab === 'skel' ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'" @click="tab = 'skel'">六槽骨架</button>
        </div>
        <span class="ml-auto text-xs tabular-nums text-ink-faint">{{ tab === 'lite' ? count(lite.text) : count(skel.rows.filter((r) => r.filled).map((r) => r.t).join('')) }} 字</span>
      </div>
      <p class="mt-2 break-words text-xs leading-6 text-ink-faint">
        {{ tab === 'lite' ? '规则只动句读与口语词' : '按功能归位，可能错位' }}
      </p>

      <div v-if="tab === 'lite'" class="mt-3 space-y-2">
        <div v-for="(row, i) in lite.rows" :key="i" class="flex items-baseline gap-2">
          <span class="chip shrink-0 border border-line text-ink-soft">{{ row.role }}</span>
          <p class="min-w-0 break-words text-sm leading-7 text-ink-soft">{{ row.t }}</p>
        </div>
      </div>
      <div v-else class="mt-3 space-y-2">
        <div v-for="row in skel.rows" :key="row.slot" class="flex items-baseline gap-2">
          <span class="chip shrink-0 border border-line text-ink-soft">{{ row.slot }}</span>
          <p v-if="row.filled" class="min-w-0 break-words text-sm leading-7 text-ink-soft">{{ row.t }}</p>
          <p v-else class="min-w-0 break-words text-sm leading-6 text-ink-faint">空缺：{{ SLOT_HINT[row.slot] }} · 待你或 AI 补写</p>
        </div>
        <div v-if="skel.rest.length" class="rounded-xl bg-ink/[0.03] p-3.5">
          <p class="text-xs font-medium text-ink-soft">没进槽的原句</p>
          <p v-for="(t, i) in skel.rest" :key="i" class="mt-1 break-words text-sm leading-7 text-ink-soft">{{ t }}</p>
          <p class="mt-1 text-xs leading-6 text-ink-faint">这些句子功能不好归类，可并进「分析句」或删掉。</p>
        </div>
      </div>

      <div v-if="lite.notes.length" class="mt-4 rounded-xl bg-ink/[0.03] p-3.5">
        <p class="text-xs font-medium text-ink-soft">规则自述改了什么</p>
        <ul class="mt-1.5 space-y-1">
          <li v-for="(n, i) in lite.notes" :key="i" class="break-words text-sm leading-7 text-ink-soft">· {{ n }}</li>
        </ul>
      </div>
      <p v-if="lite.gaps.length" class="mt-2 break-words text-sm leading-6 text-ink-faint">规则认为还缺：{{ lite.gaps.join('、') }}（可能误报）</p>

      <div class="mt-4 flex flex-wrap gap-2 border-t border-line pt-4">
        <button type="button" class="btn-ghost h-10" @click="copyText(tab === 'lite' ? lite.text : skel.rows.filter((r) => r.filled).map((r) => r.t).join(''), '这一稿已复制')">复制这一稿</button>
        <button type="button" class="btn-ghost h-10" @click="useLite">用机器整理稿替换原文</button>
        <button type="button" class="btn-ghost h-10" @click="run">再生成一次机器参考</button>
        <button v-if="from.startsWith('pass:')" type="button" class="btn-ghost h-10" @click="saveBack">存回我的语段</button>
        <span class="self-center inline-flex items-center gap-1 text-xs text-ink-faint"><Sparkles class="h-3.5 w-3.5" aria-hidden="true" />规则稿仅供参考</span>
      </div>
    </section>

    <section v-if="adoptedPrev" class="card mt-4 min-w-0 p-4 sm:p-5" aria-label="已采纳 AI 建议">
      <div class="flex flex-wrap items-baseline gap-2">
        <b class="font-display text-lg font-medium text-ink">已采纳 AI 修改稿</b>
        <span class="chip border border-chinese/30 bg-chinese/[0.06] text-chinese">人工确认</span>
        <span class="ml-auto text-xs text-ink-faint">原稿保留可撤销</span>
      </div>
      <p class="mt-2 text-sm leading-7 text-ink-soft">只写「改后稿」，不改原稿</p>
      <div class="mt-2.5 flex flex-wrap gap-2">
        <button type="button" class="btn-ghost h-9" @click="undoAdopt">恢复采纳前</button>
        <button v-if="from.startsWith('pass:')" type="button" class="btn-ghost h-9" @click="saveAiBack(text)">保存回语段</button>
        <button type="button" class="btn-ghost h-9" @click="openReview">用当前稿再评审</button>
      </div>
    </section>
  </div>
</template>
