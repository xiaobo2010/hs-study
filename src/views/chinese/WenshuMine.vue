<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { PenLine, Sparkles, Target } from 'lucide-vue-next'
import { count, SLOTS } from './wenshuEngine'
import { useWenshuLibrary } from './wenshuApi'
import { goW } from './wenshuNav'
import { copyText, fmtDay, setHandoff, showToast, useWenshuMe } from './wenshuStore'
import WenshuState from './WenshuState.vue'

type WenshuMinePurpose = 'all' | 'language' | 'imitation' | 'paragraph' | 'collection'

const props = defineProps<{ embedded?: boolean; purpose?: WenshuMinePurpose }>()

const router = useRouter()
const route = useRoute()
const { state: lib, ensure, reload } = useWenshuLibrary()
const { me, ensure: ensureMe, mutate } = useWenshuMe()

onMounted(() => {
  void ensure()
  void ensureMe()
})

const purpose = computed<WenshuMinePurpose>(() => {
  if (props.purpose) return props.purpose
  const raw = typeof route.query.purpose === 'string' ? route.query.purpose : ''
  return (['language', 'imitation', 'paragraph', 'collection'] as string[]).includes(raw) ? (raw as WenshuMinePurpose) : 'all'
})

const show = computed(() => ({
  language: purpose.value === 'all' || purpose.value === 'language',
  collection: purpose.value === 'all' || purpose.value === 'collection',
  imitation: purpose.value === 'all' || purpose.value === 'imitation',
  paragraph: purpose.value === 'all' || purpose.value === 'paragraph',
}))

const drills = computed(() => lib.data?.drills ?? [])
const questions = computed(() => lib.data?.questions ?? [])
const passages = computed(() => [...(lib.data?.passages ?? []), ...(me.myPassages ?? [])])

const drillOf = (id: string) => drills.value.find((d) => d.id === id) ?? null
const questionOf = (id: string) => questions.value.find((q) => q.id === id) ?? me.questionEdits[id] ?? null

const langupGroups = computed(() => {
  return Object.keys(me.langup.hist)
    .filter((id) => (me.langup.hist[id] ?? []).length)
    .map((id) => ({
      id,
      drill: drillOf(id),
      versions: me.langup.hist[id] ?? [],
    }))
    .sort((a, b) => ((b.versions[b.versions.length - 1]?.at ?? 0) - (a.versions[a.versions.length - 1]?.at ?? 0)))
})

const versionCount = computed(() => langupGroups.value.reduce((n, g) => n + g.versions.length, 0))

const imitations = computed(() => {
  return Object.keys(me.drafts.passNotes)
    .filter((id) => (me.drafts.passNotes[id] || '').trim().length > 10)
    .map((id) => ({
      id,
      passage: passages.value.find((p) => p.id === id) ?? null,
      text: me.drafts.passNotes[id]!,
    }))
})

const paragraphs = computed(() => {
  return Object.keys(me.drafts.practiceBlocks)
    .filter((qid) => Object.values(me.drafts.practiceBlocks[qid] ?? {}).some((t) => String(t || '').trim()))
    .map((qid) => {
      const blocks = me.drafts.practiceBlocks[qid] ?? {}
      const full = SLOTS.map((s) => blocks[s] || '').filter(Boolean).join('')
      const got = SLOTS.filter((s) => (blocks[s] || '').trim()).length
      return { qid, question: questionOf(qid), full, got }
    })
})

const isEmpty = computed(() => {
  if (show.value.language && langupGroups.value.length) return false
  if (show.value.collection && me.langup.star.length) return false
  if (show.value.imitation && imitations.value.length) return false
  if (show.value.paragraph && paragraphs.value.length) return false
  return true
})

const emptyTitleMap: Record<WenshuMinePurpose, string> = {
  all: '还空着',
  language: '还没有旧版升格稿',
  collection: '还没有旧版摘句',
  imitation: '还没有旧版仿写稿',
  paragraph: '还没有旧版主题段落',
}

const emptyTextMap: Record<WenshuMinePurpose, string> = {
  all: '去「语言升格」写第一稿——写完点「看示例」，顺手划一句、收藏一句，这里就有东西了。',
  language: '在「语言升格」里写过多稿后，旧版存稿会留在这里。',
  collection: '看示例时划下句子收藏，旧版摘句会留在这里。',
  imitation: '在优秀语段里按骨架写一版，旧版仿写稿会留在这里。',
  paragraph: '在「主题练习」里六格成段，旧版主题段落会留在这里。',
}

function delVer(id: string, i: number): void {
  mutate((m) => {
    const list = m.langup.hist[id] ?? []
    list.splice(i, 1)
    if (!list.length) delete m.langup.hist[id]
  })
  showToast('已移除这一稿，正在保存到档案')
}

function unstar(id: string, i: number): void {
  mutate((m) => {
    const k = m.langup.star.findIndex((s) => s.id === id && s.i === i)
    if (k >= 0) m.langup.star.splice(k, 1)
  })
  showToast('已取消收藏，正在保存到档案')
}

function sendToDiagnose(text: string, label: string): void {
  if (count(text) < 20) {
    showToast('内容太短，先写几句')
    return
  }
  setHandoff({ target: 'rewrite', text })
  goW(router, 'rewrite', { from: 'mine:' + label })
  showToast('已带入片段修改')
}

function continuePractice(qid: string): void {
  mutate((m) => {
    m.practice.questionId = qid
    const q = questionOf(qid)
    m.practice.mother = q?.mother || ''
    m.practice.cardId = ''
  })
  goW(router, 'practice')
}
</script>

<template>
  <div class="min-w-0">
    <div v-if="embedded" class="mb-3 flex flex-wrap items-baseline gap-2">
      <b class="font-display text-lg font-medium text-ink">旧版练习档案</b>
      <span class="text-xs text-ink-faint">存在早期「我的练习」数据里，仍可查看、复制、删掉；新的练习会存进上面的新版列表</span>
    </div>

    <WenshuState
      v-if="!embedded"
      :loading="lib.loading && !lib.loaded"
      :error="lib.error && !lib.loaded ? lib.error : ''"
      :empty="lib.loaded && isEmpty"
      :empty-title="emptyTitleMap[purpose]"
      :empty-text="emptyTextMap[purpose]"
      @retry="reload"
    >
      <template #actions>
        <button type="button" class="btn-ink" @click="goW(router, 'langup')">去语言升格</button>
        <button type="button" class="btn-ghost" @click="goW(router, 'practice')">去主题练习</button>
      </template>
    </WenshuState>
    <p v-else-if="lib.loading && !lib.loaded" class="text-xs text-ink-faint" role="status">正在读取旧版练习档案…</p>
    <p v-else-if="lib.error && !lib.loaded" class="text-xs leading-6 text-danger" role="alert">
      旧版练习档案暂时读不到：{{ lib.error }}
      <button type="button" class="btn-ghost ml-2 h-8" @click="reload">重试</button>
    </p>
    <p v-else-if="lib.loaded && isEmpty" class="text-xs leading-6 text-ink-faint">旧版档案里没有{{ purpose === 'all' ? '记录' : '这一类记录' }}。</p>

    <template v-if="lib.loaded && !isEmpty">
      <div v-if="purpose === 'all'" class="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div class="card p-4">
          <b class="font-display text-2xl font-medium tabular-nums text-chinese">{{ versionCount }}</b>
          <span class="ml-1.5 text-xs text-ink-faint">升格稿</span>
          <p class="mt-1 text-xs text-ink-faint">{{ langupGroups.length }} 组</p>
        </div>
        <div class="card p-4">
          <b class="font-display text-2xl font-medium tabular-nums text-chinese">{{ me.langup.star.length }}</b>
          <span class="ml-1.5 text-xs text-ink-faint">摘句收藏</span>
          <p class="mt-1 text-xs text-ink-faint">从示例里划的</p>
        </div>
        <div class="card p-4">
          <b class="font-display text-2xl font-medium tabular-nums text-chinese">{{ imitations.length }}</b>
          <span class="ml-1.5 text-xs text-ink-faint">语段仿写</span>
          <p class="mt-1 text-xs text-ink-faint">优秀语段页</p>
        </div>
        <div class="card p-4">
          <b class="font-display text-2xl font-medium tabular-nums text-chinese">{{ paragraphs.length }}</b>
          <span class="ml-1.5 text-xs text-ink-faint">主题段落</span>
          <p class="mt-1 text-xs text-ink-faint">六格成段</p>
        </div>
      </div>

      <section v-if="show.language && langupGroups.length" class="mt-6" aria-label="语言升格我的稿">
        <div class="flex flex-wrap items-baseline gap-2">
          <b class="font-display text-xl font-medium text-ink">语言升格 · 我的稿</b>
          <span class="text-xs text-ink-faint">同一组写多稿，看得出自己哪儿在进步</span>
          <button type="button" class="btn-ghost ml-auto h-8" @click="goW(router, 'langup')"><Sparkles class="h-3.5 w-3.5" aria-hidden="true" />再练一组</button>
        </div>
        <div class="mt-3 space-y-3">
          <article v-for="g in langupGroups" :key="g.id" class="card min-w-0 p-4">
            <div class="flex flex-wrap items-baseline gap-2">
              <span class="chip shrink-0 border border-danger/25 bg-danger/[0.05] text-danger">升格</span>
              <p class="min-w-0 break-words text-sm leading-6 text-ink-soft">{{ g.drill ? g.drill.plain : '（这组练习已不在书库里）' }}</p>
              <button v-if="g.drill" type="button" class="btn-ghost ml-auto h-8 shrink-0" @click="mutate((m) => { m.langup.tab = 'drill' }); goW(router, 'langup', { drill: g.id })">再写一版 →</button>
            </div>
            <div v-for="(v, vi) in g.versions" :key="vi" class="mt-2.5 flex gap-2.5 rounded-xl bg-ink/[0.03] p-3">
              <span class="shrink-0 text-xs font-medium text-ink-faint">v{{ vi + 1 }}</span>
              <div class="min-w-0 flex-1">
                <p class="break-words whitespace-pre-wrap text-sm leading-7 text-ink-soft">{{ v.t }}</p>
                <div class="mt-1.5 flex flex-wrap items-center gap-2">
                  <span class="text-xs text-ink-faint">{{ count(v.t) }} 字 · {{ fmtDay(v.at) }}</span>
                  <button type="button" class="btn-ghost h-7" @click="copyText(v.t, '已复制')">复制</button>
                  <button type="button" class="btn-ghost h-7" @click="sendToDiagnose(v.t, g.id)"><PenLine class="h-3.5 w-3.5" aria-hidden="true" />诊断</button>
                  <button type="button" class="btn-ghost h-7 text-danger" @click="delVer(g.id, vi)">删掉</button>
                </div>
              </div>
            </div>
          </article>
        </div>
      </section>

      <section v-if="show.collection && me.langup.star.length" class="mt-6" aria-label="摘句收藏">
        <b class="font-display text-xl font-medium text-ink">摘句收藏</b>
        <span class="ml-2 text-xs text-ink-faint">看示例时划下来的句子</span>
        <div class="mt-3 grid gap-3 sm:grid-cols-2">
          <article v-for="(s, i) in me.langup.star" :key="s.id + '-' + s.i + '-' + i" class="card min-w-0 p-4">
            <p class="break-words text-[15px] leading-8 text-ink underline decoration-chinese decoration-2 underline-offset-4">{{ s.t }}</p>
            <div class="mt-2 flex flex-wrap items-center gap-2">
              <span class="text-xs text-ink-faint">出自「{{ (drillOf(s.id)?.plain ?? '已移除').slice(0, 16) }}」</span>
              <button v-if="drillOf(s.id)" type="button" class="btn-ghost ml-auto h-8" @click="mutate((m) => { m.langup.tab = 'drill' }); goW(router, 'langup', { drill: s.id })">回原处</button>
              <button type="button" class="btn-ghost h-8" @click="copyText(s.t, '已复制')">复制</button>
              <button type="button" class="btn-ghost h-8 text-danger" @click="unstar(s.id, s.i)">取消收藏</button>
            </div>
          </article>
        </div>
      </section>

      <section v-if="show.imitation && imitations.length" class="mt-6" aria-label="语段仿写">
        <div class="flex flex-wrap items-baseline gap-2">
          <b class="font-display text-xl font-medium text-ink">语段仿写</b>
          <span class="text-xs text-ink-faint">在优秀语段里按骨架写的</span>
          <button type="button" class="btn-ghost ml-auto h-8" @click="goW(router, 'passages')">去语段库</button>
        </div>
        <div class="mt-3 space-y-3">
          <article v-for="n in imitations" :key="n.id" class="card min-w-0 p-4">
            <div class="flex flex-wrap items-baseline gap-2">
              <span class="chip shrink-0 border border-warn/30 bg-warn/[0.06] text-warn">仿写</span>
              <p class="min-w-0 break-words text-sm leading-6 text-ink-soft">{{ n.passage ? n.passage.text.slice(0, 34) + '……' : '（这段已删除）' }}</p>
              <span class="ml-auto shrink-0 text-xs tabular-nums text-ink-faint">{{ count(n.text) }} 字</span>
            </div>
            <p class="mt-2 break-words whitespace-pre-wrap text-sm leading-7 text-ink-soft">{{ n.text }}</p>
            <div class="mt-2 flex flex-wrap gap-2">
              <button type="button" class="btn-ghost h-8" @click="copyText(n.text, '已复制')">复制</button>
              <button type="button" class="btn-ghost h-8" @click="sendToDiagnose(n.text, 'pass:' + n.id)"><PenLine class="h-3.5 w-3.5" aria-hidden="true" />诊断</button>
              <button type="button" class="btn-ghost h-8" @click="goW(router, 'passages', { pass: n.id })">回去接着改</button>
            </div>
          </article>
        </div>
      </section>

      <section v-if="show.paragraph && paragraphs.length" class="mt-6" aria-label="主题段落">
        <div class="flex flex-wrap items-baseline gap-2">
          <b class="font-display text-xl font-medium text-ink">主题段落</b>
          <span class="text-xs text-ink-faint">分论点 + 六格成段</span>
          <button type="button" class="btn-ghost ml-auto h-8" @click="goW(router, 'practice')"><Target class="h-3.5 w-3.5" aria-hidden="true" />去主题练习</button>
        </div>
        <div class="mt-3 space-y-3">
          <article v-for="p in paragraphs" :key="p.qid" class="card min-w-0 p-4">
            <div class="flex flex-wrap items-baseline gap-2">
              <span class="chip shrink-0 border border-chinese/25 text-chinese">整段</span>
              <p class="min-w-0 break-words text-sm leading-6 text-ink-soft">{{ p.question ? (p.question.material || p.question.region).slice(0, 34) + '……' : '（题目已删除）' }}</p>
              <span class="ml-auto shrink-0 text-xs tabular-nums text-ink-faint">{{ count(p.full) }} 字 · {{ p.got }}/6 格</span>
            </div>
            <p class="mt-2 break-words whitespace-pre-wrap text-sm leading-7 text-ink-soft">{{ p.full }}</p>
            <div class="mt-2 flex flex-wrap gap-2">
              <button type="button" class="btn-ink h-8" @click="continuePractice(p.qid)">接着写 →</button>
              <button type="button" class="btn-ghost h-8" @click="copyText(p.full, '已复制')">复制</button>
              <button type="button" class="btn-ghost h-8" @click="sendToDiagnose(p.full, 'q:' + p.qid)"><PenLine class="h-3.5 w-3.5" aria-hidden="true" />诊断</button>
            </div>
          </article>
        </div>
      </section>
    </template>
  </div>
</template>
