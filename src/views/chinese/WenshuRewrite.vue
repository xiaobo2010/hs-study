<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { MessageCircle, PenLine, Sparkles } from 'lucide-vue-next'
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
import { askCoachRewrite } from './wenshuCoach'
import { copyText, showToast, takeHandoff, useWenshuMe } from './wenshuStore'
import WenshuState from './WenshuState.vue'

const route = useRoute()
const { state: lib, ensure, reload } = useWenshuLibrary()
const { me, ensure: ensureMe, mutate } = useWenshuMe()

const SAMPLE_TEXT = '随着社会的发展，人们越来越重视传统文化。我觉得传统文化非常的重要，它是我们民族的根。然后我们可以看到，现在很多年轻人开始穿汉服，这说明传统文化正在复兴。就拿故宫来说，它有很多文物，这些文物很多都很有价值，特别值得我们去了解和学习。我认为，我们应该多去博物馆，这样才能更好地传承文化。综上所述，传统文化的传承需要我们每个人的努力。'

const ran = ref(false)
const tab = ref<'lite' | 'skel'>('lite')
const from = ref('')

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

const report = computed(() => (ran.value ? diagnose(text.value) : null))
const lite = computed(() => (ran.value ? rewriteLite(text.value) : null))
const skel = computed(() => (ran.value ? buildSkeleton(text.value) : null))

const marked = computed(() => (report.value ? highlight(text.value, report.value.hits) : ''))

const themes = computed(() => (report.value ? classifyTheme(text.value) : []))

const suggestionFrames = computed(() => {
  const frames = lib.data?.frames ?? []
  if (!frames.length) return []
  const matched = new Set(report.value?.patterns ?? [])
  const matchedCats = new Set(frames.filter((f) => matched.has(f.id)).map((f) => f.cat))
  const preferred = ['对举', '定性', '升维', '设问']
  const missing = preferred.filter((c) => !matchedCats.has(c))
  const out = frames.filter((f) => missing.includes(f.cat)).slice(0, 3)
  return out.length ? out : frames.slice(0, 3)
})

const lvName: Record<string, string> = { h: '重', m: '中', l: '轻' }

function run(): void {
  if (count(text.value) < 4) {
    showToast('先写几句再诊断')
    return
  }
  ran.value = true
}

function clearAll(): void {
  text.value = ''
  ran.value = false
  showToast('已清空')
}

function useLite(): void {
  if (!lite.value) return
  text.value = lite.value.text
  showToast('已替换原文，可再诊断一遍')
}

function saveBack(): void {
  const lv = lite.value
  const sk = skel.value
  if (!lv || !from.value.startsWith('pass:')) return
  const id = from.value.slice(5)
  mutate((m) => {
    const p = m.myPassages.find((x) => x.id === id)
    if (!p) {
      showToast('这段已经不在了')
      return
    }
    p.rev = {
      t: tab.value === 'skel' ? (sk?.rows.filter((r) => r.filled).map((r) => r.t).join('') ?? '') : lv.text,
      at: Date.now(),
      kind: tab.value === 'skel' ? 'plus' : 'lite',
      notes: lv.notes.slice(0, 6),
    }
  })
  showToast('改后稿已存回我的语段')
}

watch(text, () => { if (ran.value) ran.value = ran.value && count(text.value) >= 4 })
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
            @keydown.ctrl.enter.prevent="run"
            @keydown.meta.enter.prevent="run"
          />
          <div class="mt-2.5 flex flex-wrap gap-2">
            <button type="button" class="btn-ink h-10" @click="run"><PenLine class="h-4 w-4" aria-hidden="true" />开始体检</button>
            <button type="button" class="btn-ghost h-10" @click="text = SAMPLE_TEXT; run()">填一段示例（示例内容）</button>
            <button type="button" class="btn-ghost h-10" @click="clearAll">清空</button>
            <button type="button" class="btn-ghost h-10" :disabled="!text.trim()" @click="copyText(text, '已复制')">复制</button>
            <span class="self-center text-xs text-ink-faint">Ctrl / ⌘ + Enter 也可运行</span>
          </div>
          <p class="mt-2 text-xs leading-6 text-ink-faint">体检只看形式：句子长度、口语弱词、套话、例子后有没有分析、判断有没有做成对举。</p>
        </section>

        <section v-if="report" class="card min-w-0 p-4 sm:p-5" aria-label="标注视图">
          <div class="flex flex-wrap items-baseline gap-2">
            <b class="font-display text-lg font-medium text-ink">标注视图</b>
            <span class="ml-auto text-xs text-ink-faint">
              <span class="bg-danger/10 px-1">长句</span>
              <span class="ml-1 bg-warn/10 px-1">口语</span>
              <span class="ml-1 bg-chinese/10 px-1">套话</span>
            </span>
          </div>
          <p class="mt-2.5 break-words whitespace-pre-wrap text-[15px] leading-8 text-ink-soft" v-html="marked" />
        </section>
      </div>

      <div class="min-w-0 space-y-4">
        <section v-if="!report" class="card min-w-0 p-5" aria-label="等待体检">
          <h2 class="font-display text-lg font-medium text-ink">等待体检</h2>
          <p class="mt-2 break-words text-sm leading-7 text-ink-faint">
            贴上片段，点「开始体检」。结果会给你：句长分布、形式问题清单、可以直接套的句式。<br />
            提醒：体检只看形式。真正的判断在「这一段到底想说清什么」——那是你的活，拿不准可以问写作教练。
          </p>
        </section>

        <template v-if="report">
          <section class="card min-w-0 p-4 sm:p-5" aria-label="句长分布">
            <b class="font-display text-lg font-medium text-ink">句长分布</b>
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
            <p class="mt-2 text-xs leading-6 text-ink-faint">{{ report.rhythm }}。议论文的理想区间：均长 24—34 字，起伏 12—24。</p>
          </section>

          <section class="card min-w-0 p-4 sm:p-5" aria-label="诊断">
            <b class="font-display text-lg font-medium text-ink">诊断 · {{ report.issues.length }} 项</b>
            <p v-if="!report.issues.length" class="mt-2 text-sm leading-6 text-success">形式上没挑出毛病。接下来该看的是：这一段有没有推动论点往前一步。</p>
            <div v-else class="mt-3 space-y-3">
              <div v-for="issue in report.issues" :key="issue.title" class="rounded-xl border-l-2 py-1 pl-3.5 pr-2" :class="issue.lv === 'h' ? 'border-danger' : issue.lv === 'm' ? 'border-warn' : 'border-line'">
                <div class="flex flex-wrap items-baseline gap-2">
                  <span class="chip border border-line text-ink-soft">{{ lvName[issue.lv] }}</span>
                  <b class="break-words text-sm font-medium text-ink">{{ issue.title }}</b>
                </div>
                <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">{{ issue.detail }}</p>
                <p class="mt-1 break-words text-sm leading-7 text-success">→ {{ issue.advice }}</p>
              </div>
            </div>
          </section>

          <section v-if="themes.length" class="card min-w-0 p-4 sm:p-5" aria-label="这段在谈">
            <b class="font-display text-lg font-medium text-ink">这段在谈</b>
            <div class="mt-2 flex flex-wrap gap-1.5">
              <span v-for="t in themes" :key="t.key" class="rounded-full border border-chinese/25 px-2.5 py-0.5 text-xs leading-5 text-chinese">{{ t.key }}</span>
            </div>
            <p class="mt-2 text-xs leading-6 text-ink-faint">按关键词粗判。判得不准，可能说明你的表达够独特。</p>
          </section>

          <section class="card min-w-0 p-4 sm:p-5" aria-label="可以直接套的句式">
            <b class="font-display text-lg font-medium text-ink">可以直接套的句式 · {{ suggestionFrames.length }} 条</b>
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

    <section v-if="lite && skel" class="card mt-4 min-w-0 p-4 sm:p-5" aria-label="修改后的文段">
      <div class="flex flex-wrap items-center gap-2">
        <b class="font-display text-lg font-medium text-ink">修改后的文段</b>
        <div class="flex gap-1.5">
          <button type="button" class="chip border" :class="tab === 'lite' ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'" @click="tab = 'lite'">整理稿</button>
          <button type="button" class="chip border" :class="tab === 'skel' ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'" @click="tab = 'skel'">六槽骨架</button>
        </div>
        <span class="ml-auto text-xs tabular-nums text-ink-faint">{{ tab === 'lite' ? count(lite.text) : count(skel.rows.filter((r) => r.filled).map((r) => r.t).join('')) }} 字</span>
      </div>
      <p class="mt-2 break-words text-xs leading-6 text-ink-faint">
        {{ tab === 'lite'
          ? '整理稿：你的句子一句没丢，只动句读、虚词、口语词。想保原貌就用它。'
          : '六槽骨架：把你自己的句子按功能归位，空着的槽不编造句子，标出来由你或 AI 补写。' }}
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
          <p class="mt-1 text-xs leading-6 text-ink-faint">这些句子本身不差，只是功能不好归类，可以并进「分析句」或删掉。</p>
        </div>
      </div>

      <div v-if="lite.notes.length" class="mt-4 rounded-xl bg-ink/[0.03] p-3.5">
        <p class="text-xs font-medium text-ink-soft">改了什么</p>
        <ul class="mt-1.5 space-y-1">
          <li v-for="(n, i) in lite.notes" :key="i" class="break-words text-sm leading-7 text-ink-soft">· {{ n }}</li>
        </ul>
      </div>
      <p v-if="lite.gaps.length" class="mt-2 break-words text-sm leading-6 text-warn">还缺：{{ lite.gaps.join('、') }}。可以自己补，也可以让 AI 按缺环写。</p>

      <div class="mt-4 flex flex-wrap gap-2 border-t border-line pt-4">
        <button type="button" class="btn-ghost h-10" @click="copyText(tab === 'lite' ? lite.text : skel.rows.filter((r) => r.filled).map((r) => r.t).join(''), '这一稿已复制')">复制这一稿</button>
        <button type="button" class="btn-ghost h-10" @click="useLite">用整理稿替换原文</button>
        <button type="button" class="btn-ghost h-10" @click="run">再体检一遍</button>
        <button type="button" class="btn-ink h-10" @click="askCoachRewrite(text, route.fullPath, lite.notes)">
          <MessageCircle class="h-4 w-4" aria-hidden="true" />请写作教练 AI 改写
        </button>
        <button v-if="from.startsWith('pass:')" type="button" class="btn-ghost h-10" @click="saveBack">存回我的语段</button>
        <span class="self-center inline-flex items-center gap-1 text-xs text-ink-faint"><Sparkles class="h-3.5 w-3.5" aria-hidden="true" />整理稿是本地形式整理，AI 改写会真正重写句子。</span>
      </div>
    </section>
  </div>
</template>
