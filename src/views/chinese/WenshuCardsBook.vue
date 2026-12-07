<script setup lang="ts">
import FilterResults from '@/components/FilterResults.vue'
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { MessageCircle, Quote as QuoteIcon } from '@lucide/vue'
import { composeFrame, typeName } from './wenshuEngine'
import { useWenshuLibrary } from './wenshuApi'
import {
  collectWritingMaterial,
  fetchCollectedWritingMaterials,
  uncollectWritingMaterial,
} from '@/api/chinese'
import { useAuthStore } from '@/stores/auth'
import WebSearchButton from '@/components/search/WebSearchButton.vue'
import { askCoachCompose } from './wenshuCoach'
import { goW } from './wenshuNav'
import { filterByMother, wenshuMothers } from './wenshuMothers'
import { copyText, showToast, useWenshuMe } from './wenshuStore'
import type { WenshuMaterial, WenshuMyPassage } from './wenshuTypes'
import MaterialCompactCard from './MaterialCompactCard.vue'
import { wenshuCardQuote, wenshuCollectDraft } from './materialCards'
import WenshuMaterialDetail from './WenshuMaterialDetail.vue'
import WenshuState from './WenshuState.vue'

withDefaults(defineProps<{ embedded?: boolean }>(), {
  embedded: false,
})
const emit = defineEmits<{ (e: 'collected-change'): void }>()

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
let collectSeq = 0
let identityVersion = 0
const collectedByCard = ref(new Map<string, number>())
const starPending = ref(new Set<string>())
const loadingStars = ref(true)

onUnmounted(() => {
  alive = false
  identityVersion++
  collectSeq++
})

watch(identity, () => {
  identityVersion++
  collectSeq++
  starPending.value = new Set<string>()
  collectedByCard.value = new Map<string, number>()
  void loadCollected()
})

const route = useRoute()
const router = useRouter()
const { state: lib, ensure, reload } = useWenshuLibrary()
const { me, ensure: ensureMe, mutate } = useWenshuMe()

onMounted(() => {
  void ensure()
  void ensureMe()
  void loadCollected()
})

async function loadCollected(): Promise<void> {
  const seq = ++collectSeq
  const idKey = identityKey()
  loadingStars.value = true
  try {
    const materials = await fetchCollectedWritingMaterials()
    if (!alive || seq !== collectSeq || idKey !== identityKey()) return
    const next = new Map<string, number>()
    materials.forEach((material) => {
      if (material.wenshuCardId) next.set(material.wenshuCardId, material.id)
    })
    collectedByCard.value = next
  } catch {
    // 拉不到服务端素材时仍保留旧版 wenshu 收藏，不阻断公开素材浏览。
  } finally {
    if (alive && seq === collectSeq) loadingStars.value = false
  }
}

// 收藏真源：服务端 collectedByCard；旧版 me.fav 仅在服务端无关联时做兼容显示。
const serverCollectedIds = computed(() => new Set(collectedByCard.value.keys()))

function isCollected(id: string): boolean {
  if (serverCollectedIds.value.has(id)) return true
  return me.fav.includes(id)
}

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
const motherFilter = ref('')
const favOnly = ref(false)
const kw = ref('')
const previewId = ref('')
const detail = ref<WenshuMaterial | null>(null)
const tryClaim = ref('')
const tryOut = ref<ReturnType<typeof composeFrame> | null>(null)

const all = computed<WenshuMaterial[]>(() => lib.data?.cards ?? [])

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
  if (motherFilter.value) out = filterByMother(out, motherFilter.value)
  if (favOnly.value) out = out.filter((m) => isCollected(m.id))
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

function clearCardQuery(): void {
  if (!route.query.card) return
  const { card: _drop, ...rest } = route.query
  void router.replace({ path: route.path, query: rest })
}

function resolveCard(id: unknown): void {
  if (typeof id !== 'string' || !id) {
    if (detail.value !== null) detail.value = null
    resolvedCard = ''
    return
  }
  const found = all.value.find((c) => c.id === id)
  if (found) {
    detail.value = found
    previewId.value = id
    resolvedCard = id
    void nextTick(() => {
      document.getElementById(`wenshu-card-${id}`)?.scrollIntoView({ block: 'nearest' })
    })
  } else if (lib.loaded) {
    // 未知卡收敛：关弹层并清 URL，避免深链悬空；库未加载完时等待 all 就绪后重试。
    if (detail.value !== null) detail.value = null
    resolvedCard = ''
    clearCardQuery()
  }
}

function openDetail(m: WenshuMaterial): void {
  if (route.query.card === m.id) {
    resolveCard(m.id)
    return
  }
  void router.push({ path: route.path, query: { ...route.query, card: m.id } })
}

function closeDetail(): void {
  detail.value = null
  resolvedCard = ''
  clearCardQuery()
}

function goPassageAndClose(passId: string): void {
  detail.value = null
  resolvedCard = ''
  goW(router, 'passages', { pass: passId })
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
  motherFilter.value = ''
}

function togglePreview(id: string): void {
  previewId.value = previewId.value === id ? '' : id
}

function collapsePreview(id: string): void {
  if (previewId.value === id) previewId.value = ''
}

async function toggleFav(m: WenshuMaterial): Promise<void> {
  if (loadingStars.value || starPending.value.has(m.id)) return
  const linked = collectedByCard.value.has(m.id)
  const favOn = me.fav.includes(m.id)
  const on = linked || favOn
  const idKey = identityKey()
  const version = identityVersion
  starPending.value = new Set(starPending.value).add(m.id)
  try {
    if (on) {
      if (!linked) {
        // 无服务端关联的旧收藏行：仅静默同步本地 fav，不调服务端取消，不报“已移除”。
        if (favOn) mutate((s) => { s.fav = s.fav.filter((id) => id !== m.id) })
        showToast('该收藏已是未收藏状态，已同步')
        return
      }
      await uncollectWritingMaterial(m.id)
      if (!alive || version !== identityVersion || idKey !== identityKey()) return
      const next = new Map(collectedByCard.value)
      next.delete(m.id)
      collectedByCard.value = next
      if (me.fav.includes(m.id)) mutate((s) => { s.fav = s.fav.filter((id) => id !== m.id) })
      showToast('已从个人素材库移除')
    } else {
      const material = await collectWritingMaterial(wenshuCollectDraft(m))
      if (!alive || version !== identityVersion || idKey !== identityKey()) return
      const next = new Map(collectedByCard.value)
      next.set(m.id, material.id)
      collectedByCard.value = next
      showToast('已加入个人素材库')
    }
    emit('collected-change')
  } catch (err) {
    if (!alive || version !== identityVersion || idKey !== identityKey()) return
    showToast(`${on ? '取消收藏' : '收藏'}失败${err instanceof Error && err.message ? '：' + err.message : ''}`)
  } finally {
    if (alive && version === identityVersion) {
      const next = new Set(starPending.value)
      next.delete(m.id)
      starPending.value = next
    }
  }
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


</script>

<template>
  <div class="min-w-0">
    <div class="mb-3 flex justify-end">
      <WebSearchButton default-target="material" />
    </div>

    <WenshuState
      :loading="lib.loading && !lib.loaded"
      :error="lib.error && !lib.loaded ? lib.error : ''"
      :empty="lib.loaded && !list.length"
      empty-title="没有匹配的素材"
      empty-text="换个筛选条件试试。"
      @retry="reload()"
    >
      <template #actions>
        <button type="button" class="btn-ghost" @click="pickType(''); favOnly = false; kw = ''">清掉筛选</button>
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
      </div>

      <div v-if="typeFilter === 'person'" class="mb-2 flex flex-wrap items-center gap-1.5">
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
      <div v-if="typeFilter === 'theory' || typeFilter === 'event' || typeFilter === 'person'" class="mb-2 flex flex-wrap items-center gap-1.5">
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
      <div v-if="typeFilter === 'quote' || typeFilter === 'poem'" class="mb-2 flex flex-wrap items-center gap-1.5">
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
        <span class="text-xs text-ink-faint">母题</span>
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
          @click="motherFilter = mo.id"
        >{{ mo.name }}</button>
        <span class="ml-auto text-xs text-ink-faint">当前 {{ list.length }} 张 · {{ groups.length }} 组</span>
      </div>

      <section v-for="g in groups" :key="g.title" class="mb-6" :aria-label="g.title">
        <div class="mb-2.5 flex items-baseline gap-2">
          <b class="font-display text-lg font-medium text-ink">{{ g.title }}</b>
          <span class="text-xs text-ink-faint">{{ g.items.length }} 张</span>
        </div>
        <FilterResults class="space-y-2">
          <MaterialCompactCard
            v-for="m in g.items"
            :key="m.id"
            :dom-id="`wenshu-card-${m.id}`"
            :title="m.title"
            :quote="wenshuCardQuote(m)"
            :expanded="previewId === m.id"
            :starred="isCollected(m.id)"
            :star-label="isCollected(m.id) ? '取消收藏，从个人素材库移除' : '收藏到个人素材库'"
            :star-pending="loadingStars || starPending.has(m.id)"
            @toggle="togglePreview(m.id)"
            @star="toggleFav(m)"
            @collapse="collapsePreview(m.id)"
          >
            <div v-if="(m.type === 'person' || m.type === 'theory') && (m.field || m.era)" class="mb-2 flex flex-wrap gap-1.5">
              <span v-if="m.field" class="chip border border-line text-ink-soft">{{ m.field }}</span>
              <span v-if="m.era" class="chip border border-line text-ink-soft">{{ m.era }}</span>
            </div>
            <p class="whitespace-pre-wrap break-words text-sm leading-7 text-ink-soft">{{ m.text }}</p>
            <p v-if="m.usage" class="mt-2 break-words text-xs leading-6 text-ink-faint">适用：{{ m.usage }}</p>
            <div v-if="(m.themes || []).length" class="mt-2 flex flex-wrap gap-1.5">
              <span v-for="t in (m.themes || []).slice(0, 6)" :key="t" class="rounded-full border border-line px-2 py-0.5 text-xs leading-5 text-ink-soft">{{ t }}</span>
            </div>
            <div class="mt-3 flex flex-wrap gap-1.5">
              <button type="button" class="btn-ghost h-8" @click="openDetail(m)">配段</button>
              <button type="button" class="btn-ghost h-8" @click="copyText(m.text, '表述已复制')">复制</button>
            </div>
          </MaterialCompactCard>
        </FilterResults>
      </section>
    </template>

    <div v-if="detail" class="fixed inset-0 z-40 flex items-end justify-center bg-ink/40 p-3 sm:items-center" @click.self="closeDetail">
      <div class="card max-h-[88vh] w-full max-w-xl overflow-y-auto p-5" role="dialog" aria-modal="true">
        <WenshuMaterialDetail :card="detail">
          <template #actions>
            <button type="button" class="btn-ghost h-9" @click="copyText(detail.text, '表述已复制')">复制表述</button>
            <button type="button" class="btn-ghost h-9" @click="saveQuoteAsPassage(detail.quote || detail.text)"><QuoteIcon class="h-3.5 w-3.5" aria-hidden="true" />存为语段</button>
            <button type="button" class="btn-ghost h-9" @click="closeDetail">关闭</button>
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
              @click="goPassageAndClose(p.id)"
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
  </div>
</template>
