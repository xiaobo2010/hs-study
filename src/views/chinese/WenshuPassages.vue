<script setup lang="ts">
import FilterResults from '@/components/FilterResults.vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter, onBeforeRouteLeave } from 'vue-router'
import { MessageCircle, PenLine, Plus } from '@lucide/vue'
import { classifyTheme, count, findMaterials } from './wenshuEngine'
import { motherIdsOfThemes, wenshuMothers } from './wenshuMothers'
import { useWenshuLibrary } from './wenshuApi'
import { askCoachImitate } from './wenshuCoach'
import { goW } from './wenshuNav'
import { copyText, flushWenshuMe, showToast, useWenshuMe } from './wenshuStore'
import { usePracticeSaver } from './wenshuPracticeSave'
import type { WenshuMyPassage, WenshuPassage } from './wenshuTypes'
import { sameSession, sessionKey } from '../library/sessionIdentity'
import MaterialMatches from './MaterialMatches.vue'
import WenshuState from './WenshuState.vue'

const route = useRoute()
const router = useRouter()
const { state: lib, reload } = useWenshuLibrary()
const { state: meState, me, ensure: ensureMe, mutate } = useWenshuMe()
const practice = usePracticeSaver()
let disposed = false

onMounted(() => {
  void ensureMe()
})

onBeforeUnmount(() => {
  disposed = true
})

const tab = ref<'all' | 'mine'>('all')
const motherFilter = ref('')
const kw = ref('')
const openIds = ref<Set<string>>(new Set())
const savingId = ref('')
const formSaving = ref(false)
const formPending = ref(false)
const retrying = ref(false)
const form = ref<{ id: string; text: string; source: string; themes: string; frame: string; hint: string } | null>(null)

const all = computed<(WenshuPassage | WenshuMyPassage)[]>(() => [...(lib.data?.passages ?? []), ...(me.myPassages ?? [])])
const mine = computed(() => me.myPassages ?? [])

function passageMothers(p: WenshuPassage | WenshuMyPassage): string[] {
  return motherIdsOfThemes(p.themes)
}

const motherCounts = computed(() => {
  const out: Record<string, number> = {}
  for (const mo of wenshuMothers) out[mo.id] = 0
  all.value.forEach((p) => passageMothers(p).forEach((id) => { out[id] = (out[id] ?? 0) + 1 }))
  return out
})

const list = computed(() => {
  let out = tab.value === 'mine' ? mine.value.slice() : all.value.slice()
  if (motherFilter.value) out = out.filter((p) => passageMothers(p).includes(motherFilter.value))
  const k = kw.value.trim()
  if (k) out = out.filter((p) => p.text.includes(k))
  return out
})

const cards = computed(() => [...(lib.data?.cards ?? []), ...(me.myCards ?? [])])

function isMine(p: WenshuPassage | WenshuMyPassage): p is WenshuMyPassage {
  return 'at' in p
}

function toggle(id: string): void {
  const next = new Set(openIds.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  openIds.value = next
}

const targetPass = ref('')

watch(() => route.query.pass, (id) => {
  if (typeof id === 'string' && id) {
    tab.value = 'all'
    motherFilter.value = ''
    kw.value = ''
    targetPass.value = id
    openIds.value = new Set([id])
  }
}, { immediate: true })

watch([list, targetPass, () => lib.loaded], async ([rows, id, loaded]) => {
  if (!loaded || !id || !rows.some((p) => p.id === id)) return
  targetPass.value = ''
  await nextTick()
  if (disposed) return
  document.getElementById(`passage-${id}`)?.scrollIntoView({ block: 'start', behavior: 'smooth' })
}, { immediate: true })

function noteOf(id: string): string {
  return me.drafts.passNotes[id] ?? ''
}

function setNote(id: string, value: string): void {
  mutate((m) => { m.drafts.passNotes[id] = value })
}

function hitsOf(p: WenshuPassage | WenshuMyPassage) {
  return findMaterials(p.text, cards.value).filter((h) => h.known).slice(0, 6)
}

function openForm(p?: WenshuMyPassage): void {
  if (formSaving.value) return
  formPending.value = false
  form.value = p
    ? { id: p.id, text: p.text, source: p.source, themes: (p.themes || []).join('，'), frame: p.frame === '（待整理）' ? '' : p.frame, hint: p.hint }
    : { id: '', text: '', source: '', themes: '', frame: '', hint: '' }
}

function closeForm(): void {
  if (formSaving.value) return
  if (formPending.value && !window.confirm('这段语段还没保存成功，关闭后只能留在本页本地改动里。建议先复制正文或重试保存。确定关闭？')) return
  form.value = null
  formPending.value = false
}

onBeforeRouteLeave(() => {
  if (!formPending.value) return true
  return window.confirm('这段语段还没保存成功，离开后只能留在本页本地改动里。建议先复制正文或重试保存。确定离开？')
})

async function saveForm(): Promise<void> {
  const f = form.value
  if (!f || formSaving.value) return
  if (count(f.text) < 20) {
    showToast('至少写 20 字再存')
    return
  }
  const themes = f.themes.split(/[，,、;；\s]+/).filter(Boolean)
  const resolved = themes.length ? themes : classifyTheme(f.text).map((x) => x.key)
  const editing = Boolean(f.id)
  const owner = sessionKey()
  if (!f.id) f.id = 'mp' + Date.now()
  formSaving.value = true
  try {
    mutate((m) => {
      const obj: WenshuMyPassage = {
        id: f.id,
        text: f.text,
        source: f.source || '我写的',
        themes: resolved.length ? resolved : ['我的语段'],
        frame: f.frame || '（待整理）',
        hint: f.hint || '我的语段，骨架和理由可以稍后补。',
        skill: ['我的'],
        at: Date.now(),
        rev: null,
      }
      const idx = m.myPassages.findIndex((x) => x.id === obj.id)
      if (idx >= 0) m.myPassages[idx] = { ...obj, rev: m.myPassages[idx]!.rev, prev: m.myPassages[idx]!.prev }
      else m.myPassages.unshift(obj)
    })
    const persisted = await flushWenshuMe()
    if (disposed || !sameSession(owner) || form.value !== f) return
    if (!persisted) {
      formPending.value = true
      return
    }
    formPending.value = false
    form.value = null
    tab.value = 'mine'
    showToast(editing ? '已保存' : '已存入我的语段')
  } catch (cause) {
    if (!disposed && sameSession(owner) && form.value === f) {
      formPending.value = true
      showToast(cause instanceof Error ? cause.message : '保存失败，内容还在表单里，请重试')
    }
  } finally {
    if (!disposed) formSaving.value = false
  }
}

async function retrySave(): Promise<void> {
  if (retrying.value) return
  if (form.value) {
    await saveForm()
    return
  }
  const owner = sessionKey()
  retrying.value = true
  try {
    const persisted = await flushWenshuMe()
    if (disposed || !sameSession(owner)) return
    if (persisted) {
      formPending.value = false
      showToast('已保存')
    } else {
      showToast('仍未保存成功，内容还在本地')
    }
  } finally {
    if (!disposed) retrying.value = false
  }
}

async function removePass(id: string): Promise<void> {
  if (!window.confirm('删掉这段我的语段？改后的稿子也会一起删。')) return
  const owner = sessionKey()
  mutate((m) => {
    m.myPassages = m.myPassages.filter((x) => x.id !== id)
    delete m.drafts.passNotes[id]
  })
  const persisted = await flushWenshuMe()
  if (disposed || !sameSession(owner)) return
  showToast(persisted ? '已删除' : '删除未保存成功，改动还在本地')
}

async function adoptRevision(p: WenshuMyPassage): Promise<void> {
  if (!p.rev) return
  const owner = sessionKey()
  mutate((m) => {
    const target = m.myPassages.find((x) => x.id === p.id)
    if (!target || !target.rev) return
    target.prev = target.text
    target.text = target.rev.t
    target.rev = null
  })
  const persisted = await flushWenshuMe()
  if (disposed || !sameSession(owner)) return
  showToast(persisted ? '已采用改后的版本为正文' : '采用结果未保存成功，改动还在本地')
}

function sendToRewrite(p: WenshuMyPassage): void {
  void import('./wenshuStore').then(({ setHandoff }) => {
    setHandoff({ target: 'recap', text: p.rev ? p.rev.t : p.text })
  })
  goW(router, 'recap', { from: 'pass:' + p.id })
  showToast('已带入写作复盘')
}

async function saveRevision(p: WenshuMyPassage, text: string, kind: string, notes: string[]): Promise<void> {
  const owner = sessionKey()
  mutate((m) => {
    const target = m.myPassages.find((x) => x.id === p.id)
    if (!target) return
    target.rev = { t: text, at: Date.now(), kind, notes: notes.slice(0, 6) }
  })
  const persisted = await flushWenshuMe()
  if (disposed || !sameSession(owner)) return
  showToast(persisted ? '改后稿已存回，可对照原文' : '改后稿未保存成功，改动还在本地')
}

async function saveImitate(p: WenshuPassage | WenshuMyPassage): Promise<void> {
  const note = noteOf(p.id).trim()
  if (!note || savingId.value === p.id) return
  savingId.value = p.id
  try {
    const result = await practice.save({
      title: `语段仿写 · ${p.text.slice(0, 16)}`,
      kind: 'imitation',
      content: note,
      source: `passages:${p.id}`,
      metadata: {
        sourceType: 'passage',
        sourceId: p.id,
        themes: p.themes,
        frame: p.frame,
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
    if (savingId.value === p.id) savingId.value = ''
  }
}
</script>

<template>
  <div class="min-w-0">
    <div v-if="meState.dirty && meState.error" class="card mb-3 flex flex-wrap items-center gap-2 border border-danger/30 bg-danger/[0.03] p-3 text-sm leading-6 text-danger" role="alert">
      <p class="min-w-0 flex-1">保存失败，本地还在；先重试</p>
      <button type="button" class="btn-ink h-8 shrink-0" :disabled="retrying || formSaving" @click="retrySave">{{ retrying || formSaving ? '保存中…' : '重试保存' }}</button>
    </div>
    <WenshuState
      :loading="lib.loading && !lib.loaded"
      :error="lib.error && !lib.loaded ? lib.error : ''"
      :empty="lib.loaded && !list.length"
      :empty-title="tab === 'mine' ? '还没有自己的语段' : '没有匹配的语段'"
      :empty-text="tab === 'mine' ? '放自己写或改过的段落' : '换个主题看看'"
      @retry="reload"
    >
      <template #actions>
        <button v-if="tab === 'mine'" type="button" class="btn-ink" @click="openForm()">加第一段</button>
        <button v-else type="button" class="btn-ghost" @click="motherFilter = ''; kw = ''">清掉筛选</button>
      </template>
    </WenshuState>

    <template v-if="lib.loaded">
      <div class="card mb-4 flex flex-wrap items-center gap-2 p-4">
        <div class="flex flex-wrap gap-1.5">
          <button
            v-for="x in ([['all', '全部语段'], ['mine', '我的语段']] as const)"
            :key="x[0]"
            type="button"
            class="chip border"
            :class="tab === x[0] ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
            @click="tab = x[0]"
          >{{ x[1] }} <span class="opacity-60">{{ x[0] === 'all' ? all.length : mine.length }}</span></button>
        </div>
        <button type="button" class="btn-ink ml-auto h-10" @click="openForm()"><Plus class="h-4 w-4" aria-hidden="true" />加一段我的语段</button>
      </div>

      <template v-if="tab === 'all'">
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
          <label for="pass-kw" class="sr-only">搜语段正文</label>
          <input id="pass-kw" v-model="kw" class="input ml-auto h-9 min-w-36 flex-1 sm:max-w-48" placeholder="搜语段正文" />
        </div>
      </template>

      <FilterResults class="space-y-3">
        <article v-for="(p, i) in list" :id="`passage-${p.id}`" :key="p.id" class="card min-w-0 p-4 sm:p-5">
          <button type="button" class="flex w-full items-baseline gap-2.5 text-left" :aria-expanded="openIds.has(p.id)" @click="toggle(p.id)">
            <span class="chip shrink-0 border border-danger/25 bg-danger/[0.05] text-danger">{{ tab === 'mine' ? '我' : i + 1 }}</span>
            <span class="min-w-0 flex-1 break-words text-[15px] font-medium leading-7 text-ink">{{ p.text.slice(0, 30) }}……</span>
            <span class="shrink-0 text-xs text-ink-faint">{{ (p.skill || []).slice(0, 2).join('／') }}</span>
            <span class="shrink-0 text-ink-faint transition-transform" :class="openIds.has(p.id) ? 'rotate-90' : ''">▸</span>
          </button>

          <div v-if="openIds.has(p.id)" class="mt-4 space-y-4">
            <p class="break-words whitespace-pre-wrap text-[15px] leading-8 text-ink-soft">{{ p.text }}</p>

            <div class="rounded-xl bg-ink/[0.03] p-3.5">
              <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">句式骨架 · 方括号是可替换的槽位</p>
              <p class="mt-1.5 break-words whitespace-pre-wrap text-sm leading-7 text-ink-soft">{{ p.frame }}</p>
              <div class="mt-2 flex flex-wrap items-center gap-2">
                <button type="button" class="btn-ghost h-8" @click="copyText(p.frame, '骨架已复制')">复制骨架</button>
                <button type="button" class="btn-ghost h-8" @click="copyText(p.text, '原段已复制')">复制原段</button>
                <span class="text-xs text-ink-faint">{{ p.source }}</span>
              </div>
            </div>

            <div v-if="hitsOf(p).length" class="rounded-xl bg-ink/[0.03] p-3.5">
              <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">这段的字面匹配</p>
              <div class="mt-2 flex flex-wrap gap-1.5">
                <button
                  v-for="h in hitsOf(p)"
                  :key="h.id"
                  type="button"
                  class="chip border border-chinese/25 text-chinese"
                  @click="goW(router, 'cards', { card: h.id })"
                >{{ h.name }}</button>
              </div>
            </div>

            <MaterialMatches :text="p.text" />

            <div class="rounded-xl bg-ink/[0.03] p-3.5">
              <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">为什么这段好</p>
              <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">{{ p.hint }}</p>
            </div>

            <div class="rounded-xl border border-line p-3.5">
              <div class="flex items-baseline justify-between">
                <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">我的议论仿写</p>
                <span class="text-xs text-ink-faint">{{ noteOf(p.id) ? count(noteOf(p.id)) + ' 字' : '未写' }}</span>
              </div>
              <label :for="`imitate-${p.id}`" class="sr-only">我的议论仿写</label>
              <textarea
                :id="`imitate-${p.id}`"
                :value="noteOf(p.id)"
                rows="4"
                class="input mt-2 block resize-y !text-base"
                placeholder="按上面的骨架，把方括号换成你的观点、论据与分析，说明因果或边界……"
                @input="setNote(p.id, ($event.target as HTMLTextAreaElement).value)"
              />
              <div class="mt-2 flex flex-wrap gap-2">
                <button type="button" class="btn-ink h-8 disabled:opacity-40" :disabled="!noteOf(p.id).trim() || savingId === p.id" @click="saveImitate(p)">
                  {{ savingId === p.id ? '保存中…' : '保存到我的练习' }}
                </button>
                <button type="button" class="btn-ghost h-8" :disabled="!noteOf(p.id).trim()" @click="askCoachImitate(p.text, p.frame, noteOf(p.id), route.fullPath)">
                  <MessageCircle class="h-3.5 w-3.5" aria-hidden="true" />请教练批改仿写
                </button>
                <button type="button" class="btn-ghost h-8" :disabled="!noteOf(p.id).trim()" @click="copyText(noteOf(p.id), '仿写已复制')">复制我的仿写</button>
                <button type="button" class="btn-ghost h-8" :disabled="!noteOf(p.id).trim()" @click="mutate((m) => { m.drafts.rewrite = noteOf(p.id) }); goW(router, 'recap', { from: 'note:' + p.id })">
                  <PenLine class="h-3.5 w-3.5" aria-hidden="true" />送去写作复盘
                </button>
              </div>
            </div>

            <template v-if="isMine(p)">
              <div v-if="p.rev" class="rounded-xl border border-chinese/25 bg-chinese/[0.03] p-3.5">
                <div class="flex items-baseline gap-2">
                  <span class="chip border border-warn/30 bg-warn/[0.06] text-warn">改后</span>
                  <span class="text-xs text-ink-faint">{{ p.rev.kind === 'plus' ? '骨架整理' : '整理稿' }}</span>
                </div>
                <p class="mt-2 break-words whitespace-pre-wrap text-sm leading-7 text-ink-soft">{{ p.rev.t }}</p>
                <ul v-if="p.rev.notes?.length" class="mt-2 space-y-1">
                  <li v-for="(n, j) in p.rev.notes" :key="j" class="break-words text-xs leading-6 text-ink-faint">· {{ n }}</li>
                </ul>
                <div class="mt-2.5 flex flex-wrap gap-2">
                  <button type="button" class="btn-ink h-8" @click="adoptRevision(p)">采用为正文</button>
                  <button type="button" class="btn-ghost h-8" @click="copyText(p.rev.t, '改后稿已复制')">复制改后</button>
                  <button type="button" class="btn-ghost h-8" @click="sendToRewrite(p)">再改一遍</button>
                </div>
              </div>
              <div class="flex flex-wrap gap-2">
                <button type="button" class="btn-ghost h-8" @click="sendToRewrite(p)">{{ p.rev ? '再改一版' : '送去改一版' }}</button>
                <button type="button" class="btn-ghost h-8" @click="openForm(p)">编辑</button>
                <button type="button" class="btn-ghost h-8" @click="copyText(p.text, '已复制')">复制</button>
                <button type="button" class="btn-ghost h-8 text-danger" @click="removePass(p.id)">删除</button>
                <button
                  v-if="p.rev"
                  type="button"
                  class="btn-ghost h-8"
                  @click="saveRevision(p, p.rev.t, p.rev.kind, p.rev.notes ?? [])"
                >把改后稿再存一次</button>
              </div>
              <p v-if="p.source || (p.themes || []).length" class="text-xs leading-6 text-ink-faint">
                来源：{{ p.source }}<template v-if="(p.themes || []).length"> · {{ p.themes.map((t) => '#' + t).join(' ') }}</template>
              </p>
            </template>
          </div>
        </article>
      </FilterResults>
    </template>

    <div v-if="form" class="fixed inset-0 z-40 flex items-end justify-center bg-ink/40 p-3 sm:items-center" @click.self="closeForm">
      <div class="card max-h-[88vh] w-full max-w-xl overflow-y-auto p-5" role="dialog" aria-modal="true">
        <h2 class="font-display text-xl font-medium text-ink">{{ form.id ? '编辑我的语段' : '加一段我的语段' }}</h2>
        <div class="mt-4 space-y-3">
          <div>
            <label for="pf-text" class="label">语段正文</label>
            <textarea id="pf-text" v-model="form.text" rows="6" class="input block resize-y !text-base" :disabled="formSaving" placeholder="把你写的、改过的段落贴进来。一段 150—400 字最好用。" />
          </div>
          <div>
            <label for="pf-src" class="label">来源 / 题目（可留空）</label>
            <input id="pf-src" v-model="form.source" class="input" :disabled="formSaving" placeholder="例：2026 杭州一模 · 我的第 3 稿" />
          </div>
          <div>
            <label for="pf-theme" class="label">主题（逗号分隔，留空自动判）</label>
            <input id="pf-theme" v-model="form.themes" class="input" :disabled="formSaving" placeholder="例：苦难与创造，人与自我" />
          </div>
          <div>
            <label for="pf-frame" class="label">骨架（可留空）</label>
            <textarea id="pf-frame" v-model="form.frame" rows="2" class="input block resize-y !text-base" :disabled="formSaving" placeholder="例：真正值得追问的，不是【A】，而是【B】。" />
          </div>
          <div>
            <label for="pf-hint" class="label">为什么好（一句就行）</label>
            <textarea id="pf-hint" v-model="form.hint" rows="2" class="input block resize-y !text-base" :disabled="formSaving" />
          </div>
        </div>
        <p v-if="meState.conflict" class="mt-4 rounded-xl border border-warn/30 bg-warn/[0.05] px-3 py-2 text-xs leading-6 text-warn" role="alert">先在上方选保留哪边</p>
        <p v-else-if="meState.error" class="mt-4 rounded-xl border border-danger/30 bg-danger/[0.04] px-3 py-2 text-xs leading-6 text-danger" role="alert">保存失败：{{ meState.error }}。内容还在表单里，可直接重试。</p>
        <div class="mt-4 flex flex-wrap justify-end gap-2">
          <button type="button" class="btn-ghost" :disabled="formSaving" @click="closeForm">取消</button>
          <button type="button" class="btn-ink" :disabled="formSaving" @click="saveForm">{{ formSaving ? '保存中…' : (form.id ? '保存' : '存入我的语段') }}</button>
        </div>
      </div>
    </div>
  </div>
</template>
