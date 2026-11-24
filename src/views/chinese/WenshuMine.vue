<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { PenLine, Sparkles, Target } from 'lucide-vue-next'
import { count, SLOTS } from './wenshuEngine'
import { useWenshuLibrary } from './wenshuApi'
import { goW } from './wenshuNav'
import { copyText, fmtDay, setHandoff, showToast, useWenshuMe } from './wenshuStore'
import WenshuState from './WenshuState.vue'

const router = useRouter()
const { state: lib, ensure, reload } = useWenshuLibrary()
const { me, ensure: ensureMe, mutate } = useWenshuMe()

onMounted(() => {
  void ensure()
  void ensureMe()
})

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

const isEmpty = computed(() => !versionCount.value && !me.langup.star.length && !imitations.value.length && !paragraphs.value.length)

function delVer(id: string, i: number): void {
  mutate((m) => {
    const list = m.langup.hist[id] ?? []
    list.splice(i, 1)
    if (!list.length) delete m.langup.hist[id]
  })
  showToast('已删掉这一稿')
}

function unstar(id: string, i: number): void {
  mutate((m) => {
    const k = m.langup.star.findIndex((s) => s.id === id && s.i === i)
    if (k >= 0) m.langup.star.splice(k, 1)
  })
  showToast('已取消收藏')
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
    <WenshuState
      :loading="lib.loading && !lib.loaded"
      :error="lib.error && !lib.loaded ? lib.error : ''"
      :empty="lib.loaded && isEmpty"
      empty-title="还空着"
      empty-text="去「语言升格」写第一稿——写完点「看示例」，顺手划一句、收藏一句，这里就有东西了。"
      @retry="reload"
    >
      <template #actions>
        <button type="button" class="btn-ink" @click="goW(router, 'langup')">去语言升格</button>
        <button type="button" class="btn-ghost" @click="goW(router, 'practice')">去母题练习</button>
      </template>
    </WenshuState>

    <template v-if="lib.loaded">
      <div class="grid grid-cols-2 gap-3 sm:grid-cols-4">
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
          <span class="ml-1.5 text-xs text-ink-faint">母题整段</span>
          <p class="mt-1 text-xs text-ink-faint">六格成段</p>
        </div>
      </div>

      <section v-if="langupGroups.length" class="mt-6" aria-label="语言升格我的稿">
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

      <section v-if="me.langup.star.length" class="mt-6" aria-label="摘句收藏">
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

      <section v-if="imitations.length" class="mt-6" aria-label="语段仿写">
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

      <section v-if="paragraphs.length" class="mt-6" aria-label="母题整段">
        <div class="flex flex-wrap items-baseline gap-2">
          <b class="font-display text-xl font-medium text-ink">母题整段</b>
          <span class="text-xs text-ink-faint">分论点 + 六格成段</span>
          <button type="button" class="btn-ghost ml-auto h-8" @click="goW(router, 'practice')"><Target class="h-3.5 w-3.5" aria-hidden="true" />去母题练习</button>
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
