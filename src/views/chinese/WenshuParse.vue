<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Copy, MessageCircle, PenLine, Quote as QuoteIcon, ScanLine } from 'lucide-vue-next'
import { count, parseEssay, typeName } from './wenshuEngine'
import { useWenshuLibrary } from './wenshuApi'
import { askCoachStructure } from './wenshuCoach'
import { goW } from './wenshuNav'
import { copyText, showToast, takeHandoff, useWenshuMe } from './wenshuStore'
import type { WenshuMyPassage } from './wenshuTypes'
import MaterialMatches from './MaterialMatches.vue'
import WenshuState from './WenshuState.vue'

const router = useRouter()
const route = useRoute()
const { state: lib, ensure, reload } = useWenshuLibrary()
const { me, ensure: ensureMe, mutate } = useWenshuMe()

const parsed = ref<ReturnType<typeof parseEssay>>(null)
const titleEdit = ref('')
const examEdit = ref('')
const themesEdit = ref('')

onMounted(() => {
  void ensure()
  void ensureMe()
  const handoff = takeHandoff('parse')
  if (handoff) {
    mutate((m) => { m.drafts.parse = handoff.text })
    setTimeout(() => run(), 60)
  }
})

const text = computed({
  get: () => me.drafts.parse,
  set: (v: string) => { mutate((m) => { m.drafts.parse = v }) },
})

const cards = computed(() => [...(lib.data?.cards ?? []), ...(me.myCards ?? [])])
const frames = computed(() => lib.data?.frames ?? [])

const frameNames = computed(() => (parsed.value?.patterns ?? []).map((id) => frames.value.find((f) => f.id === id)?.name ?? id))

const matchSegments = computed(() => (parsed.value?.paras ?? []).map((p, i) => ({ label: `第 ${i + 1} 段`, text: p })))

function run(): void {
  const p = parseEssay(text.value, cards.value)
  if (!p) {
    showToast('还没内容')
    return
  }
  parsed.value = p
  titleEdit.value = p.title
  examEdit.value = '我的练习'
  themesEdit.value = p.themes.map((t) => t.key).join('，')
  showToast('解析完成')
}

function loadSample(): void {
  const e = lib.data?.essays[0]
  if (!e) {
    showToast('书库里还没有范文可作示例')
    return
  }
  text.value = e.title + '\n' + e.paras.join('\n')
  showToast('已载入一篇范文（示例内容）')
  run()
}

function clearAll(): void {
  text.value = ''
  parsed.value = null
}

function saveToLibrary(): void {
  const p = parsed.value
  if (!p) return
  const themes = themesEdit.value.split(/[，,、\s]+/).filter(Boolean)
  const id = 'my' + Date.now()
  mutate((m) => {
    m.myEssays.unshift({
      id,
      title: titleEdit.value || p.title,
      theme: themes[0] || '我的练习',
      themes: themes.length ? themes : ['我的练习'],
      exam: examEdit.value || '我的练习',
      questionId: '',
      words: p.words,
      paras: p.paras,
      intro: p.quotes[0] || (p.paras[0] || '').slice(0, 60),
      src: '我解析入库',
      score: '',
      blocks: [],
      comment: '',
      mine: true,
    })
  })
  showToast('已存入我的范文库（' + p.words + ' 字）')
  goW(router, 'essays', { essay: id })
}

function saveQuoteAsPassage(q: string): void {
  mutate((m) => {
    const obj: WenshuMyPassage = {
      id: 'mp' + Date.now(),
      text: q,
      themes: ['我的摘录'],
      skill: ['摘录'],
      frame: '（待整理）',
      hint: '解析时摘出来的金句，可补上骨架。',
      source: '我摘录的',
      at: Date.now(),
      rev: null,
    }
    m.myPassages.unshift(obj)
  })
  showToast('已存入我的语段')
}

function sendToReview(): void {
  const p = parsed.value
  if (!p) return
  void import('./wenshuStore').then(({ setHandoff }) => {
    setHandoff({ target: 'essay', title: titleEdit.value || p.title, text: p.paras.join('\n') })
  })
  void router.push('/chinese/composition/essay')
  showToast('已带入作文批改')
}
</script>

<template>
  <div class="min-w-0">
    <WenshuState
      :loading="lib.loading && !lib.loaded"
      :error="lib.error && !lib.loaded ? lib.error : ''"
      @retry="reload"
    />

    <section class="card paper-workspace min-w-0 p-4 sm:p-5" aria-label="原文">
      <div class="mb-3 grid gap-2 sm:grid-cols-4">
        <div v-for="(s, i) in [['1', '贴入全文'], ['2', '自动拆解'], ['3', '核对主题与素材'], ['4', '存入我的范文库']]" :key="s[0]" class="rounded-xl bg-ink/[0.03] px-3.5 py-2.5">
          <b class="block text-sm font-medium text-ink">{{ s[0] }} · {{ s[1] }}</b>
          <span class="mt-0.5 block text-xs leading-5 text-ink-faint">{{ ['整篇粘贴，不必手动分段', '段落角色·主题·素材·金句', '可改标题、主题、题源', '入库后可被题库关联'][i] }}</span>
        </div>
      </div>
      <div class="flex items-baseline justify-between">
        <b class="font-display text-lg font-medium text-ink">原文</b>
        <span class="text-xs tabular-nums text-ink-faint">{{ count(text) }} 字</span>
      </div>
      <label for="ps-input" class="sr-only">原文全文</label>
      <textarea
        id="ps-input"
        v-model="text"
        rows="9"
        class="input mt-2 block resize-y !text-base sm:min-h-[16rem]"
        placeholder="第一行写标题，之后每段一行。"
        @keydown.ctrl.enter.prevent="run"
        @keydown.meta.enter.prevent="run"
      />
      <div class="mt-2.5 flex flex-wrap gap-2">
        <button type="button" class="btn-ink h-10" @click="run"><ScanLine class="h-4 w-4" aria-hidden="true" />开始解析</button>
        <button type="button" class="btn-ghost h-10" @click="loadSample">载入一篇范文试试（示例内容）</button>
        <button type="button" class="btn-ghost h-10" @click="clearAll">清空</button>
        <span class="self-center text-xs text-ink-faint">Ctrl / ⌘ + Enter 也可运行</span>
      </div>
    </section>

    <div v-if="parsed" class="mt-4 grid items-start gap-4 xl:grid-cols-2">
      <div class="min-w-0 space-y-4">
        <section class="card min-w-0 p-4 sm:p-5" aria-label="拆解结果">
          <div class="flex items-baseline justify-between">
            <b class="font-display text-lg font-medium text-ink">拆解结果</b>
            <span class="chip border border-line text-ink-soft">共 {{ parsed.paras.length }} 段</span>
          </div>
          <div class="mt-3 space-y-3">
            <div>
              <label for="ps-title" class="label">标题（可改）</label>
              <input id="ps-title" v-model="titleEdit" class="input" />
            </div>
            <div class="grid gap-3 sm:grid-cols-2">
              <div>
                <label for="ps-exam" class="label">题源</label>
                <input id="ps-exam" v-model="examEdit" class="input" placeholder="如：2026 全国I卷" />
              </div>
              <div>
                <label for="ps-themes" class="label">主题（逗号分隔）</label>
                <input id="ps-themes" v-model="themesEdit" class="input" />
              </div>
            </div>
            <div class="grid grid-cols-2 gap-2 text-sm text-ink-soft sm:grid-cols-3">
              <span>字数 <b class="tabular-nums text-ink">{{ parsed.words }}</b></span>
              <span>段落 <b class="tabular-nums text-ink">{{ parsed.paras.length }}</b></span>
              <span>最长句 <b class="tabular-nums text-ink">{{ parsed.longest }} 字</b></span>
              <span>结构得分点 <b class="tabular-nums text-ink">{{ parsed.stats.marked }} 处</b></span>
              <span>句式 <b class="tabular-nums text-ink">{{ parsed.stats.rhetoric }} 种</b></span>
              <span>引证 <b class="tabular-nums text-ink">{{ parsed.stats.quotes }}</b></span>
            </div>
            <div class="space-y-2">
              <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">形式指标（本地计算，非 AI 评分）</p>
              <div v-for="x in parsed.parts" :key="x.k">
                <div class="flex items-baseline justify-between text-xs">
                  <span class="text-ink-soft">{{ x.k }}</span>
                  <span class="tabular-nums text-ink-faint">{{ Math.round(x.v) }}</span>
                </div>
                <div class="mt-1 h-1.5 overflow-hidden rounded-full bg-ink/[0.06]">
                  <div class="h-full rounded-full bg-chinese" :style="{ width: `${x.v}%` }" />
                </div>
              </div>
              <p class="text-xs leading-6 text-ink-faint">这些指标只看篇幅、结构、句式等形式要素，不判立意，也不是阅卷分数。需要进一步反馈可送作文批改，AI 反馈供修改参考。</p>
            </div>
            <div class="flex flex-wrap gap-2">
              <button type="button" class="btn-ink h-10" @click="saveToLibrary">存入我的范文库</button>
              <button type="button" class="btn-ghost h-10" @click="sendToReview"><PenLine class="h-4 w-4" aria-hidden="true" />送去作文批改</button>
              <button type="button" class="btn-ghost h-10" @click="askCoachStructure(parsed!.paras.join('\n'), route.fullPath)"><MessageCircle class="h-4 w-4" aria-hidden="true" />请教练点评结构</button>
            </div>
          </div>
        </section>

        <section class="card min-w-0 p-4 sm:p-5" aria-label="段落功能">
          <b class="font-display text-lg font-medium text-ink">段落功能</b>
          <div class="mt-3 space-y-2">
            <div v-for="(p, i) in parsed.paras" :key="i" class="rounded-lg border-l-2 border-line py-2 pl-3.5 pr-2">
              <span class="block text-xs font-medium text-ink">第 {{ i + 1 }} 段 · {{ parsed.marks[i] }}</span>
              <p class="mt-1 break-words text-sm leading-6 text-ink-faint">{{ p.replace(/\s+/g, '').slice(0, 62) }}……</p>
            </div>
          </div>
        </section>
      </div>

      <div class="min-w-0 space-y-4">
        <section class="card min-w-0 p-4 sm:p-5" aria-label="主题归类">
          <b class="font-display text-lg font-medium text-ink">主题归类</b>
          <p v-if="!parsed.themes.length" class="mt-2 text-sm text-ink-faint">没有命中主题词，可手动填写。</p>
          <div v-else class="mt-2 space-y-1.5">
            <div v-for="t in parsed.themes" :key="t.key" class="flex items-baseline justify-between text-sm">
              <b class="text-ink">{{ t.key }}</b>
              <span class="text-xs tabular-nums text-ink-faint">权重 {{ t.score }}</span>
            </div>
          </div>
          <p class="mt-2 text-xs leading-6 text-ink-faint">自动归类靠关键词，命中的词少不代表写得差。</p>
        </section>

        <section class="card min-w-0 p-4 sm:p-5" aria-label="字面匹配的素材">
          <b class="font-display text-lg font-medium text-ink">字面匹配的素材 · {{ parsed.materials.length }}</b>
          <p v-if="!parsed.materials.length" class="mt-2 text-sm text-ink-faint">未匹配到公开素材条目。这里只做关键词匹配，不能据此判断文章是否使用了素材。</p>
          <div v-else class="mt-2 space-y-1.5">
            <div v-for="h in parsed.materials" :key="h.id + h.word" class="flex items-baseline gap-2">
              <b class="min-w-0 break-words text-sm font-medium text-ink">{{ h.name }}</b>
              <span class="text-xs text-ink-faint">{{ typeName(h.type) }}</span>
              <button type="button" class="btn-ghost ml-auto h-8 shrink-0" @click="goW(router, 'cards', { card: h.id })">看卡</button>
            </div>
          </div>
        </section>

        <MaterialMatches :text="text" :segments="matchSegments" />

        <section v-if="parsed.quotes.length" class="card min-w-0 p-4 sm:p-5" aria-label="可摘金句">
          <b class="font-display text-lg font-medium text-ink">可摘金句 · {{ parsed.quotes.length }}</b>
          <div v-for="(q, i) in parsed.quotes" :key="i" class="mt-2 border-b border-dashed border-line pb-2">
            <p class="break-words text-sm leading-7 text-ink">{{ q }}</p>
            <span class="mt-1 flex flex-wrap gap-1.5">
              <button type="button" class="btn-ghost h-7" @click="copyText(q)"><Copy class="h-3.5 w-3.5" aria-hidden="true" />复制</button>
              <button type="button" class="btn-ghost h-7" @click="saveQuoteAsPassage(q)"><QuoteIcon class="h-3.5 w-3.5" aria-hidden="true" />存为语段</button>
            </span>
          </div>
        </section>

        <section class="card min-w-0 p-4 sm:p-5" aria-label="命中的句式">
          <b class="font-display text-lg font-medium text-ink">命中的句式</b>
          <div class="mt-2 flex flex-wrap gap-1.5">
            <span v-for="n in frameNames" :key="n" class="rounded-full border border-line px-2.5 py-0.5 text-xs leading-5 text-ink-soft">{{ n }}</span>
            <span v-if="!frameNames.length" class="text-xs text-ink-faint">未匹配</span>
          </div>
        </section>
      </div>
    </div>
  </div>
</template>
