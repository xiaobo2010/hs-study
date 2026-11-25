<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { BookmarkPlus, Check, MessageCircle, Pencil, Plus, Star, Trash2 } from 'lucide-vue-next'
import { composeFrame, typeName } from './wenshuEngine'
import { useWenshuLibrary } from './wenshuApi'
import { createWritingMaterial } from '@/api/chinese'
import { useAuthStore } from '@/stores/auth'
import { askCoachCompose } from './wenshuCoach'
import { goW } from './wenshuNav'
import { copyText, showToast, useWenshuMe } from './wenshuStore'
import type { WenshuMaterial, WenshuMyPassage } from './wenshuTypes'
import WenshuMaterialDetail from './WenshuMaterialDetail.vue'
import WenshuState from './WenshuState.vue'

const props = withDefaults(defineProps<{ embedded?: boolean; scope?: 'all' | 'public' | 'mine' }>(), {
  embedded: false,
  scope: 'all',
})
const emit = defineEmits<{ (e: 'saved-personal'): void }>()

function identityKey(): string {
  try {
    const auth = useAuthStore() as unknown as { user: { id: string } | null }
    return auth.user ? `user:${auth.user.id}` : 'anonymous'
  } catch {
    return 'unknown'
  }
}

const identity = computed(() => identityKey())

let alive = true
let saveSeq = 0
const savingId = ref('')
const savedIds = ref(new Set<string>())

onUnmounted(() => {
  alive = false
  saveSeq++
})

watch(identity, () => {
  saveSeq++
  savingId.value = ''
  savedIds.value = new Set<string>()
})

const route = useRoute()
const router = useRouter()
const { state: lib, ensure, reload } = useWenshuLibrary()
const { state: meState, me, ensure: ensureMe, mutate } = useWenshuMe()

onMounted(() => {
  void ensure()
  void ensureMe()
})

const ERA_TABS: [string, string][] = [
  ['cn-ancient', '中国古代'], ['cn-modern', '中国近现代'], ['cn-now', '中国当代'],
  ['fr-classic', '外国古典'], ['fr-modern', '外国近代'], ['fr-now', '外国现当代'],
]
const TYPE_TABS: [string, string][] = [
  ['', '全部'], ['person', '人物'], ['theory', '理论'], ['quote', '名言'], ['poem', '诗歌'], ['event', '现象'],
]
const FIELD_ORDER = ['文学', '艺术', '思想', '科学', '史学', '神话', '社会', '历史', '哲学', '心理学', '传播学', '社会学', '经济学', '逻辑学']
const TYPE_ORDER: Record<string, number> = { person: 0, theory: 1, quote: 2, poem: 3, event: 4 }

const typeFilter = ref('')
const eraFilter = ref('')
const fieldFilter = ref('')
const regionFilter = ref('')
const themeFilter = ref('')
const favOnly = ref(false)
const kw = ref('')
const detail = ref<WenshuMaterial | null>(null)
const form = ref<{ id: string; type: string; title: string; text: string; quote: string; themes: string; usage: string } | null>(null)
const tryClaim = ref('')
const tryOut = ref<ReturnType<typeof composeFrame> | null>(null)

const all = computed<WenshuMaterial[]>(() => {
  if (props.scope === 'public') return lib.data?.cards ?? []
  if (props.scope === 'mine') return me.myCards ?? []
  return [...(me.myCards ?? []), ...(lib.data?.cards ?? [])]
})

const themes = computed(() => {
  const map: Record<string, number> = {}
  all.value.forEach((m) => (m.themes || []).forEach((t) => { map[t] = (map[t] || 0) + 1 }))
  return Object.keys(map).sort((a, b) => map[b]! - map[a]!).slice(0, 16).map((t) => ({ t, n: map[t]! }))
})

const fields = computed(() => {
  const set = new Set<string>()
  all.value.forEach((m) => { if (m.field) set.add(m.field) })
  return FIELD_ORDER.filter((f) => set.has(f))
})

const list = computed(() => {
  let out = all.value.slice()
  if (typeFilter.value) out = out.filter((m) => m.type === typeFilter.value)
  if (eraFilter.value) out = out.filter((m) => m.eraKey === eraFilter.value)
  if (fieldFilter.value) out = out.filter((m) => m.field === fieldFilter.value)
  if (regionFilter.value) out = out.filter((m) => (m.region || '外国') === regionFilter.value)
  if (themeFilter.value) out = out.filter((m) => (m.themes || []).includes(themeFilter.value))
  if (favOnly.value) out = out.filter((m) => me.fav.includes(m.id))
  const k = kw.value.trim()
  if (k) out = out.filter((m) => (m.title + m.text + (m.quote || '') + (m.themes || []).join('')).includes(k))
  return out
})

const groups = computed(() => {
  const map: Record<string, { title: string; items: WenshuMaterial[]; order: number; type: string }> = {}
  const out: { title: string; items: WenshuMaterial[]; order: number; type: string }[] = []
  list.value.forEach((m) => {
    let gk = typeName(m.type)
    let order = TYPE_ORDER[m.type] ?? 9 * 1000
    if (typeFilter.value === 'person') {
      gk = m.era || '未分类'
      order = m.eraOrder ?? 999
    } else if (typeFilter.value === 'theory' || typeFilter.value === 'event') {
      gk = m.field || '其他'
      const i = FIELD_ORDER.indexOf(gk)
      order = i < 0 ? 99 : i
    } else if (typeFilter.value === 'quote' || typeFilter.value === 'poem') {
      gk = m.region === '中国' ? '中国' : '外国'
      order = gk === '中国' ? 0 : 1
    } else {
      const i = m.field ? FIELD_ORDER.indexOf(m.field) : -1
      order = order * 1000 + (i < 0 ? 99 : i)
    }
    if (!map[gk]) {
      map[gk] = { title: gk, items: [], order, type: m.type }
      out.push(map[gk])
    }
    map[gk]!.items.push(m)
  })
  return out.sort((a, b) => a.order - b.order)
})

const relPassages = computed(() => {
  const m = detail.value
  if (!m) return []
  return [...(lib.data?.passages ?? []), ...(me.myPassages ?? [])].filter((p) => {
    if (p.text.includes(m.title)) return true
    const shared = (p.themes || []).filter((t) => (m.themes || []).includes(t))
    return shared.length >= 1 && (p.themes || []).length <= 4
  }).slice(0, 3)
})

let resolvedCard = ''

function resolveCard(id: unknown): void {
  if (typeof id !== 'string' || !id) return
  const found = all.value.find((c) => c.id === id)
  if (found) {
    detail.value = found
    resolvedCard = id
  }
}

watch(() => route.query.card, (id) => resolveCard(id), { immediate: true })
watch(all, () => {
  const id = route.query.card
  if (typeof id === 'string' && id && id !== resolvedCard) resolveCard(id)
})

watch(detail, () => {
  tryClaim.value = ''
  tryOut.value = null
})

function pickType(t: string): void {
  typeFilter.value = t
  eraFilter.value = ''
  fieldFilter.value = ''
  regionFilter.value = ''
  themeFilter.value = ''
}

function toggleFav(m: WenshuMaterial): void {
  mutate((s) => {
    const i = s.fav.indexOf(m.id)
    if (i >= 0) s.fav.splice(i, 1)
    else s.fav.push(m.id)
  })
  showToast('正在保存…')
}

function openForm(m?: WenshuMaterial): void {
  form.value = m
    ? { id: m.id, type: m.type, title: m.title, text: m.text, quote: m.quote || '', themes: (m.themes || []).join('，'), usage: m.usage || '' }
    : { id: '', type: 'person', title: '', text: '', quote: '', themes: '', usage: '' }
}

function saveForm(): void {
  const f = form.value
  if (!f) return
  if (!f.text.trim()) {
    showToast('表述不能为空')
    return
  }
  mutate((s) => {
    const patch: Pick<WenshuMaterial, 'type' | 'title' | 'text' | 'quote' | 'themes' | 'usage'> = {
      type: f.type,
      title: f.title.trim() || '未命名素材',
      text: f.text.trim(),
      quote: f.quote.trim() || undefined,
      themes: f.themes.split(/[，,、\s]+/).filter(Boolean),
      usage: f.usage.trim() || undefined,
    }
    const idx = s.myCards.findIndex((x) => x.id === f.id)
    if (idx >= 0) {
      s.myCards[idx] = { ...s.myCards[idx]!, ...patch }
    } else {
      s.myCards.unshift({ id: f.id || 'my' + Date.now(), ...patch, source: '我添加的', mine: true })
    }
  })
  form.value = null
  showToast('正在保存…')
}

function removeCard(m: WenshuMaterial): void {
  if (!window.confirm(`删掉素材卡「${m.title}」？`)) return
  mutate((s) => {
    s.myCards = s.myCards.filter((x) => x.id !== m.id)
    s.fav = s.fav.filter((x) => x !== m.id)
  })
  if (detail.value?.id === m.id) detail.value = null
  showToast('正在保存…')
}

function runTry(): void {
  const m = detail.value
  if (!m) return
  const claim = tryClaim.value.trim()
  if (!claim) {
    showToast('先写一句分论点')
    return
  }
  tryOut.value = composeFrame(claim, m)
}

function pushToPractice(m: WenshuMaterial): void {
  mutate((s) => {
    if (tryClaim.value.trim()) s.practice.claim = tryClaim.value.trim()
    s.practice.cardId = m.id
  })
  goW(router, 'practice')
  showToast('已带到主题练习')
}

function saveQuoteAsPassage(text: string): void {
  mutate((s) => {
    const obj: WenshuMyPassage = {
      id: 'mp' + Date.now(),
      text,
      themes: ['我的摘录'],
      skill: ['摘录'],
      frame: '（待整理）',
      hint: '摘自素材卡，可补上骨架。',
      source: '我摘录的',
      at: Date.now(),
      rev: null,
    }
    s.myPassages.unshift(obj)
  })
  showToast('正在保存…')
}

const KIND_OF: Record<string, string> = { person: 'person', quote: 'quote', event: 'event', theory: 'expression', poem: 'expression' }

async function saveToMine(m: WenshuMaterial): Promise<void> {
  if (savingId.value || savedIds.value.has(m.id)) return
  const idKey = identityKey()
  const seq = ++saveSeq
  savingId.value = m.id
  try {
    await createWritingMaterial({
      kind: KIND_OF[m.type] ?? 'expression',
      title: m.title,
      content: m.quote ? `${m.text}\n金句：「${m.quote}」` : m.text,
      themes: m.themes ?? [],
      angles: [],
      source: m.source ?? null,
      note: m.usage ? `适用：${m.usage}` : null,
    })
    if (!alive || seq !== saveSeq || idKey !== identityKey()) return
    savedIds.value.add(m.id)
    showToast('已存入个人素材库')
    emit('saved-personal')
  } catch (err) {
    if (!alive || seq !== saveSeq || idKey !== identityKey()) return
    showToast(`保存失败，没有存入个人素材库${err instanceof Error && err.message ? '：' + err.message : ''}`)
  } finally {
    if (seq === saveSeq) savingId.value = ''
  }
}
</script>

<template>
  <div class="min-w-0">
    <WenshuState
      :loading="scope === 'mine' ? meState.loading && !meState.loaded : lib.loading && !lib.loaded"
      :error="scope === 'mine' ? (meState.error && !meState.loaded ? meState.error : '') : (lib.error && !lib.loaded ? lib.error : '')"
      :empty="scope === 'mine' ? meState.loaded && !list.length : lib.loaded && !list.length"
      :empty-title="scope === 'mine' ? '还没有历史素材卡' : '没有匹配的素材'"
      :empty-text="scope === 'mine' ? '旧版素材卡会出现在这里，仍可查看与编辑；新素材请用「录入素材」或「AI 生成」。' : '换个筛选条件试试。'"
      @retry="scope === 'mine' ? ensureMe() : reload()"
    >
      <template #actions>
        <button type="button" class="btn-ghost" @click="pickType(''); favOnly = false; kw = ''">清掉筛选</button>
        <button v-if="!embedded" type="button" class="btn-ink" @click="openForm()">新建素材卡</button>
      </template>
    </WenshuState>

    <template v-if="lib.loaded">
      <div class="card mb-4 flex flex-wrap items-center gap-2 p-4">
        <div class="flex flex-wrap gap-1.5">
          <button
            v-for="t in TYPE_TABS"
            :key="t[0]"
            type="button"
            class="chip border"
            :class="typeFilter === t[0] ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
            @click="pickType(t[0])"
          >{{ t[1] }}</button>
          <button
            type="button"
            class="chip border"
            :class="favOnly ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
            @click="favOnly = !favOnly"
          >我的收藏</button>
        </div>
        <label for="card-kw" class="sr-only">搜人物、金句、话题</label>
        <input id="card-kw" v-model="kw" class="input ml-auto h-10 min-w-40 flex-1 sm:max-w-56" placeholder="搜人物、金句、话题" />
        <button v-if="!embedded" type="button" class="btn-ink h-10" @click="openForm()"><Plus class="h-4 w-4" aria-hidden="true" />新建素材卡</button>
      </div>

      <div v-if="scope !== 'mine' && typeFilter === 'person'" class="mb-2 flex flex-wrap items-center gap-1.5">
        <span class="text-xs text-ink-faint">时代</span>
        <button
          type="button"
          class="chip border"
          :class="!eraFilter ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
          @click="eraFilter = ''"
        >全部</button>
        <button
          v-for="e in ERA_TABS"
          :key="e[0]"
          type="button"
          class="chip border"
          :class="eraFilter === e[0] ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
          @click="eraFilter = e[0]"
        >{{ e[1] }}</button>
      </div>
      <div v-if="scope !== 'mine' && (typeFilter === 'theory' || typeFilter === 'event' || typeFilter === 'person')" class="mb-2 flex flex-wrap items-center gap-1.5">
        <span class="text-xs text-ink-faint">领域</span>
        <button
          type="button"
          class="chip border"
          :class="!fieldFilter ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
          @click="fieldFilter = ''"
        >全部</button>
        <button
          v-for="f in fields"
          :key="f"
          type="button"
          class="chip border"
          :class="fieldFilter === f ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
          @click="fieldFilter = f"
        >{{ f }}</button>
      </div>
      <div v-if="scope !== 'mine' && (typeFilter === 'quote' || typeFilter === 'poem')" class="mb-2 flex flex-wrap items-center gap-1.5">
        <span class="text-xs text-ink-faint">国别</span>
        <button
          v-for="r in ['', '中国', '外国']"
          :key="r"
          type="button"
          class="chip border"
          :class="regionFilter === r ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
          @click="regionFilter = r"
        >{{ r || '全部' }}</button>
      </div>
      <div class="mb-4 flex flex-wrap items-center gap-1.5">
        <span class="text-xs text-ink-faint">话题</span>
        <button
          type="button"
          class="chip border"
          :class="!themeFilter ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
          @click="themeFilter = ''"
        >全部</button>
        <button
          v-for="t in themes"
          :key="t.t"
          type="button"
          class="chip border"
          :class="themeFilter === t.t ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
          @click="themeFilter = t.t"
        >{{ t.t }}</button>
        <span class="ml-auto text-xs text-ink-faint">当前 {{ list.length }} 张 · {{ groups.length }} 组</span>
      </div>

      <section v-for="g in groups" :key="g.title" class="mb-6" :aria-label="g.title">
        <div class="mb-2.5 flex items-baseline gap-2">
          <b class="font-display text-lg font-medium text-ink">{{ g.title }}</b>
          <span class="text-xs text-ink-faint">{{ g.items.length }} 张</span>
        </div>
        <div class="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          <article v-for="m in g.items" :key="m.id" class="card flex min-w-0 flex-col p-4">
            <div class="flex flex-wrap items-center gap-1.5">
              <span class="chip border border-chinese/25 bg-chinese/[0.05] text-chinese">{{ typeName(m.type) }}</span>
              <span v-if="(m.type === 'person' || m.type === 'theory') && m.field" class="chip border border-line text-ink-soft">{{ m.field }}</span>
              <span v-if="m.mine" class="chip border border-warn/30 bg-warn/[0.06] text-warn">我的</span>
              <button type="button" class="btn-ghost ml-auto h-8 w-8 p-0" :aria-label="me.fav.includes(m.id) ? '取消收藏' : '收藏'" @click="toggleFav(m)">
                <Star class="h-4 w-4" :class="me.fav.includes(m.id) ? 'fill-warn text-warn' : 'text-ink-faint'" aria-hidden="true" />
              </button>
            </div>
            <h3 class="mt-2 break-words font-display text-lg font-medium text-ink">{{ m.title }}</h3>
            <p v-if="m.quote" class="mt-1.5 break-words text-sm leading-7 text-chinese">「{{ m.quote }}」</p>
            <p class="mt-1.5 line-clamp-4 break-words text-sm leading-7 text-ink-soft">{{ m.text }}</p>
            <p v-if="m.usage" class="mt-1.5 break-words text-xs leading-6 text-ink-faint">适用：{{ m.usage }}</p>
            <div class="mt-2 flex flex-wrap gap-1.5">
              <span v-for="t in (m.themes || []).slice(0, 4)" :key="t" class="rounded-full border border-line px-2 py-0.5 text-xs leading-5 text-ink-soft">{{ t }}</span>
            </div>
            <div class="mt-3 flex flex-wrap gap-1.5">
              <button type="button" class="btn-ghost h-8" @click="detail = m">配段</button>
              <button type="button" class="btn-ghost h-8" @click="copyText(m.text, '表述已复制')">复制</button>
              <button
                v-if="!m.mine"
                type="button"
                class="btn-ghost h-8"
                :disabled="savingId === m.id || savedIds.has(m.id)"
                @click="saveToMine(m)"
              >
                <Check v-if="savedIds.has(m.id)" class="h-3.5 w-3.5" aria-hidden="true" />
                <BookmarkPlus v-else class="h-3.5 w-3.5" aria-hidden="true" />
                {{ savedIds.has(m.id) ? '已存入个人素材库' : savingId === m.id ? '存入中…' : '存到个人素材库' }}
              </button>
              <template v-if="m.mine">
                <button type="button" class="btn-ghost h-8" @click="openForm(m)"><Pencil class="h-3.5 w-3.5" aria-hidden="true" />编辑</button>
                <button type="button" class="btn-ghost h-8 text-danger" @click="removeCard(m)"><Trash2 class="h-3.5 w-3.5" aria-hidden="true" />删</button>
              </template>
            </div>
          </article>
        </div>
      </section>
    </template>

    <div v-if="detail" class="fixed inset-0 z-40 flex items-end justify-center bg-ink/40 p-3 sm:items-center" @click.self="detail = null">
      <div class="card max-h-[88vh] w-full max-w-xl overflow-y-auto p-5" role="dialog" aria-modal="true">
        <WenshuMaterialDetail :card="detail">
          <template #actions>
            <button type="button" class="btn-ghost h-9" @click="copyText(detail.text, '表述已复制')">复制表述</button>
            <button type="button" class="btn-ghost h-9" @click="saveQuoteAsPassage(detail.quote || detail.text)"><QuoteIcon class="h-3.5 w-3.5" aria-hidden="true" />存为语段</button>
            <button type="button" class="btn-ghost h-9" @click="detail = null">关闭</button>
          </template>
        </WenshuMaterialDetail>

        <div v-if="relPassages.length" class="mt-4 border-t border-line pt-3.5">
          <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">可对照的语段</p>
          <div class="mt-2 space-y-1.5">
            <button
              v-for="p in relPassages"
              :key="p.id"
              type="button"
              class="block w-full rounded-lg bg-ink/[0.03] px-3 py-2 text-left text-xs leading-6 text-ink-soft"
              @click="detail = null; goW(router, 'passages', { pass: p.id })"
            >{{ p.text.slice(0, 34) }}…… <span class="text-chinese">看骨架</span></button>
          </div>
        </div>

        <div class="mt-4 rounded-xl border border-line p-3.5">
          <div class="flex flex-wrap items-baseline gap-2">
            <b class="text-sm font-medium text-ink">试配一段</b>
            <span class="text-xs text-ink-faint">写一句分论点，看这张卡怎么用</span>
          </div>
          <div class="mt-2 flex flex-wrap gap-2">
            <label for="mt-claim" class="sr-only">分论点</label>
            <input id="mt-claim" v-model="tryClaim" class="input h-10 min-w-40 flex-1" placeholder="例：真正的宽容不是对错误的纵容" @keydown.enter="runTry" />
            <button type="button" class="btn-ink h-10" @click="runTry">装配</button>
          </div>
          <div v-if="tryOut" class="mt-3 space-y-2">
            <div v-for="part in tryOut.parts" :key="part.role" class="flex items-baseline gap-2">
              <span class="chip shrink-0 border border-line text-ink-soft">{{ part.role }}</span>
              <p v-if="part.filled" class="min-w-0 break-words text-sm leading-7 text-ink-soft">{{ part.t }}</p>
              <p v-else class="min-w-0 break-words text-sm leading-6 text-ink-faint">空缺 · 待你或 AI 补写</p>
            </div>
            <p class="text-xs leading-6 text-ink-faint">已装配 {{ tryOut.words }} 字（观点句是你的分论点，其余来自素材卡原文，空缺不编造）。</p>
            <div class="flex flex-wrap gap-2">
              <button type="button" class="btn-ghost h-8" @click="askCoachCompose(tryClaim, `${detail.title}：${detail.text}`, tryOut.text, tryOut.gaps, route.fullPath)">
                <MessageCircle class="h-3.5 w-3.5" aria-hidden="true" />请教练补写缺环
              </button>
              <button type="button" class="btn-ghost h-8" :disabled="!tryOut.text" @click="copyText(tryOut.text, '整段已复制')">复制已装配部分</button>
              <button type="button" class="btn-ink h-8" @click="pushToPractice(detail)">带去主题练习</button>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div v-if="form" class="fixed inset-0 z-40 flex items-end justify-center bg-ink/40 p-3 sm:items-center" @click.self="form = null">
      <div class="card max-h-[88vh] w-full max-w-xl overflow-y-auto p-5" role="dialog" aria-modal="true">
        <h2 class="font-display text-xl font-medium text-ink">{{ form.id ? '编辑素材卡' : '新建素材卡' }}</h2>
        <div class="mt-4 space-y-3">
          <div class="grid gap-3 sm:grid-cols-2">
            <div>
              <label for="fm-type" class="label">类型</label>
              <select id="fm-type" v-model="form.type" class="input h-10">
                <option v-for="t in [['person', '人物'], ['theory', '理论'], ['quote', '名言'], ['poem', '诗歌'], ['event', '现象']] as const" :key="t[0]" :value="t[0]">{{ t[1] }}</option>
              </select>
            </div>
            <div>
              <label for="fm-title" class="label">标题（人物名／概念名）</label>
              <input id="fm-title" v-model="form.title" class="input" placeholder="如：伦勃朗" />
            </div>
          </div>
          <div>
            <label for="fm-text" class="label">可直接写进段落的表述</label>
            <textarea id="fm-text" v-model="form.text" rows="4" class="input block resize-y !text-base" />
          </div>
          <div>
            <label for="fm-quote" class="label">金句（可留空）</label>
            <input id="fm-quote" v-model="form.quote" class="input" placeholder="原句，注意作者与出处准确" />
          </div>
          <div>
            <label for="fm-themes" class="label">话题标签（逗号分隔）</label>
            <input id="fm-themes" v-model="form.themes" class="input" placeholder="苦难，创造，尊严" />
          </div>
          <div>
            <label for="fm-usage" class="label">适用话题说明</label>
            <input id="fm-usage" v-model="form.usage" class="input" placeholder="论……；反驳……" />
          </div>
        </div>
        <div class="mt-4 flex flex-wrap justify-end gap-2">
          <button type="button" class="btn-ghost" @click="form = null">取消</button>
          <button type="button" class="btn-ink" @click="saveForm">保存</button>
        </div>
      </div>
    </div>
  </div>
</template>
