<script setup lang="ts">
import { computed, onUnmounted, ref, useId, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Copy, Search } from 'lucide-vue-next'
import { ApiError } from '@/api/client'
import { useAuthStore } from '@/stores/auth'
import { count, typeName } from './wenshuEngine'
import {
  fetchWenshuMaterialMatches,
  MATERIAL_MATCH_TEXT_LIMIT,
  type MaterialMatchScope,
  type WenshuMaterialMatch,
  type WenshuMaterialMatchMeta,
  type WenshuMaterialMatchResult,
} from './wenshuApi'
import { goMaterials } from './wenshuNav'
import { copyText, showToast } from './wenshuStore'

const props = withDefaults(defineProps<{
  text: string
  segments?: { label: string; text: string }[]
  scope?: MaterialMatchScope
}>(), { scope: 'all' })

const router = useRouter()
const auth = useAuthStore()
const snippetId = useId()
const LIMIT = MATERIAL_MATCH_TEXT_LIMIT

const snippet = ref('')
const busy = ref(false)
const error = ref('')
const result = ref<WenshuMaterialMatchResult | null>(null)

let seq = 0
let alive = true

onUnmounted(() => { alive = false })

const identity = computed(() => (auth.user ? `user:${auth.user.id}` : 'anonymous'))

const segments = computed(() => {
  const fromProp = (props.segments ?? [])
    .map((s, i) => ({ label: s.label || `第 ${i + 1} 段`, text: String(s.text || '').trim() }))
    .filter((s) => s.text)
  if (fromProp.length) return fromProp
  return String(props.text || '')
    .split(/\n+/)
    .map((s) => s.trim())
    .filter(Boolean)
    .map((t, i) => ({ label: `第 ${i + 1} 段`, text: t }))
})

const isLong = computed(() => String(props.text || '').length > LIMIT)

function defaultSnippet(): string {
  let out = ''
  for (const s of segments.value) {
    if (!out) out = s.text
    else if ((out + s.text).length <= LIMIT) out += s.text
    else break
  }
  if (!out) out = String(props.text || '')
  return out.slice(0, LIMIT)
}

function reset(): void {
  seq++
  snippet.value = defaultSnippet()
  busy.value = false
  error.value = ''
  result.value = null
}

watch(() => props.text, () => { if (alive) reset() }, { immediate: true })
watch(() => props.scope, () => { if (alive) reset() })
watch(snippet, () => {
  if (!alive) return
  seq++
  busy.value = false
  error.value = ''
  result.value = null
})
watch(identity, () => {
  if (!alive) return
  seq++
  busy.value = false
  error.value = ''
  result.value = null
})

function useSegment(s: { label: string; text: string }): void {
  snippet.value = s.text.slice(0, LIMIT)
  showToast(`已换成${s.label}来查`)
}

const groups = computed(() => {
  const all = result.value?.matches ?? []
  return [
    {
      key: 'literal',
      label: '字面匹配',
      hint: '文字对上了才在这里，不代表文章用过它。',
      items: all.filter((m) => m.matchedBy !== 'semantic'),
    },
    {
      key: 'semantic',
      label: '可能相关',
      hint: '意思相近，只是可能有用，不算进上面的形式指标。',
      items: all.filter((m) => m.matchedBy === 'semantic'),
    },
  ].filter((g) => g.items.length)
})

const meta = computed(() => result.value?.meta ?? null)

const STATUS_LABEL: Record<string, string> = {
  ok: '正常',
  unconfigured: '还没配好检索',
  model_mismatch: '检索模型和索引对不上',
  index_empty: '索引里还没有素材',
  pending: '索引还在建',
  unavailable: '检索服务暂不可用',
  not_requested: '这次没查这一侧',
}

function statusLabel(s: string): string {
  return STATUS_LABEL[s] ?? s
}

const REASON_RULES: { re: RegExp; label: string }[] = [
  { re: /model_mismatch/i, label: '向量模型和索引对不上，需要重建索引' },
  { re: /unconfigured/i, label: '还没配好语义检索' },
  { re: /index_empty/i, label: '索引里还没有素材' },
  { re: /pending|building|indexing/i, label: '索引还在建，稍后再试' },
  { re: /timeout|timed[_ ]?out/i, label: '检索超时了，稍后再试' },
  { re: /rerank/i, label: '重排服务不可用，结果只按基础顺序排' },
  { re: /embedding|vector|dense/i, label: '向量检索不可用，只剩字面匹配' },
  { re: /upstream|downstream|service|backend/i, label: '依赖的检索服务出了问题' },
]

function reasonLabel(reason: string): string {
  const t = String(reason || '').trim()
  if (!t) return ''
  const found = REASON_RULES.find((r) => r.re.test(t))
  if (found) return found.label
  if (!/^[\x21-\x7e]+$/.test(t)) return t
  return '检索走了降级流程，结果可能不全'
}

const VERIFICATION_LABEL: Record<string, string> = {
  verified: '已核验',
  unverified: '未核验',
  failed: '核验失败',
  pending: '待核验',
}

function verificationLabel(v: string): string {
  const known = VERIFICATION_LABEL[String(v || '').trim()]
  if (known) return known
  return /^[\x21-\x7e]+$/.test(String(v || '').trim()) ? '' : String(v || '')
}

function scoreText(m: WenshuMaterialMatch): string {
  const parts: string[] = []
  if (m.denseScore !== null) parts.push(m.denseScore.toFixed(2))
  if (m.rerankScore !== null) parts.push(m.rerankScore.toFixed(2))
  return parts.join(' / ')
}

function openMatch(m: WenshuMaterialMatch): void {
  if (m.scope === 'personal') {
    const bare = m.materialId.replace(/^writing_material:/, '')
    void router.push({ path: '/library', query: { purpose: 'material', item: `writing_material:${bare}` } })
    return
  }
  goMaterials(router, m.materialId)
}

async function search(): Promise<void> {
  const text = String(snippet.value || '').trim().slice(0, LIMIT)
  if (!text) {
    showToast('先写一段要查的文字')
    return
  }
  const mySeq = ++seq
  const myIdentity = identity.value
  busy.value = true
  error.value = ''
  try {
    const res = await fetchWenshuMaterialMatches({ text, scope: props.scope, limit: 8 })
    if (!alive || mySeq !== seq || identity.value !== myIdentity) return
    result.value = res
    if (!res.matches.length) showToast('这次没找到可能相关的素材')
  } catch (err) {
    if (!alive || mySeq !== seq || identity.value !== myIdentity) return
    result.value = null
    error.value = err instanceof ApiError
      ? `${err.message}（${err.code}）`
      : err instanceof Error ? err.message : '这次没查成，稍后再试'
  } finally {
    if (alive && mySeq === seq) busy.value = false
  }
}

function matchKey(m: WenshuMaterialMatch): string {
  return `${m.scope}:${m.materialId}`
}
</script>

<template>
  <section class="card min-w-0 p-4 sm:p-5" aria-label="查找相关素材">
    <div class="flex items-baseline justify-between gap-2">
      <b class="font-display text-lg font-medium text-ink">可能相关的素材</b>
      <span class="text-xs text-ink-faint">点了才会查，一次一段</span>
    </div>
    <p class="mt-1.5 text-xs leading-6 text-ink-faint">
      这里找的是「可能相关」的素材，只是意思相近，不代表你用过，也不算进形式指标。字面匹配那几条同理：文字对上了，不等于文章引用过。
    </p>

    <div v-if="isLong" class="mt-3 rounded-xl bg-ink/[0.03] p-3.5">
      <div class="flex items-baseline justify-between">
        <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">检索片段 · 可改，不是全文</p>
        <span class="text-xs tabular-nums text-ink-faint">{{ snippet.length }} / {{ LIMIT }} 字</span>
      </div>
      <label :for="snippetId" class="sr-only">检索片段</label>
      <textarea
        :id="snippetId"
        v-model="snippet"
        rows="3"
        :maxlength="LIMIT"
        class="input mt-2 block resize-y !text-base"
        placeholder="挑一段最能代表这篇的文字来查……"
      />
      <p class="mt-1.5 text-xs leading-6 text-ink-faint">
        全文 {{ count(text) }} 字，超过 {{ LIMIT }} 字，一次只查这 {{ snippet.length }} 字的片段，不会逐段都发。
      </p>
      <div v-if="segments.length > 1" class="mt-2 flex flex-wrap gap-1.5">
        <button
          v-for="(s, i) in segments"
          :key="i"
          type="button"
          class="chip border border-line text-ink-soft"
          :title="s.text.slice(0, 40)"
          @click="useSegment(s)"
        >{{ s.label }} · {{ s.text.length }} 字</button>
      </div>
    </div>
    <p v-else class="mt-2 text-xs leading-6 text-ink-faint">这次查的是这一段全文（{{ count(text) }} 字）。</p>

    <div class="mt-3 flex flex-wrap items-center gap-2">
      <button type="button" class="btn-ink h-9" :disabled="busy" @click="search">
        <Search class="h-4 w-4" aria-hidden="true" />{{ busy ? '检索中…' : '查找相关素材' }}
      </button>
    </div>

    <div v-if="error" class="mt-3 rounded-xl border border-danger/30 p-3.5" role="alert">
      <p class="break-words text-sm leading-6 text-danger">这次没查成：{{ error }}</p>
    </div>

    <div v-if="meta && (meta.degraded || meta.personalStatus !== 'ok' || meta.publicStatus !== 'ok')" class="mt-3 rounded-xl border border-warn/30 bg-warn/[0.05] p-3.5">
      <p class="break-words text-xs leading-6 text-ink-soft" :title="meta.degradedReason || undefined">
        这次是降级检索{{ meta.degradedReason ? '：' + reasonLabel(meta.degradedReason) : '（没给出具体原因）' }}
      </p>
      <p class="mt-1 text-xs leading-6 text-ink-faint">
        个人素材：{{ statusLabel(meta.personalStatus) }} · 公开素材：{{ statusLabel(meta.publicStatus) }}
      </p>
      <p v-if="meta.personalStatus !== 'ok'" class="mt-1 text-xs leading-6 text-ink-faint">
        旧版个人素材卡仅支持字面匹配；在素材库保存为个人素材后，可建立语义索引。
      </p>
    </div>

    <template v-if="result">
      <div v-for="g in groups" :key="g.key" class="mt-3">
        <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">{{ g.label }} · {{ g.items.length }}</p>
        <p class="mt-0.5 text-xs leading-5 text-ink-faint">{{ g.hint }}</p>
        <div class="mt-2 space-y-1.5">
          <div v-for="m in g.items" :key="matchKey(m)" class="rounded-lg border-l-2 py-2 pl-3.5 pr-2" :class="g.key === 'semantic' ? 'border-chinese/40' : 'border-line'">
            <div class="flex flex-wrap items-baseline gap-1.5">
              <b class="min-w-0 break-words text-sm font-medium text-ink">{{ m.title || '（无标题）' }}</b>
              <span v-if="m.type" class="text-xs text-ink-faint">{{ typeName(m.type) }}</span>
              <span class="chip border" :class="m.scope === 'personal' ? 'border-warn/30 bg-warn/[0.06] text-warn' : 'border-line text-ink-soft'">{{ m.scope === 'personal' ? '个人' : '公开' }}</span>
              <span v-if="verificationLabel(m.verification)" class="chip border border-line text-ink-soft">{{ verificationLabel(m.verification) }}</span>
            </div>
            <p v-if="m.snippet" class="mt-1 break-words text-sm leading-6 text-ink-faint">{{ m.snippet }}</p>
            <p v-if="m.source" class="mt-1 break-words text-xs text-ink-faint">来源：{{ m.source }}</p>
            <div class="mt-1.5 flex flex-wrap items-center gap-2">
              <button type="button" class="btn-ghost h-7" @click="openMatch(m)">{{ m.scope === 'personal' ? '去个人空间看' : '去素材库看' }}</button>
              <button v-if="m.snippet" type="button" class="btn-ghost h-7" @click="copyText(m.snippet, '片段已复制')"><Copy class="h-3.5 w-3.5" aria-hidden="true" />复制片段</button>
              <span v-if="scoreText(m)" class="ml-auto text-xs tabular-nums text-ink-faint" title="只作排序参考，不是概率">参考分 {{ scoreText(m) }}</span>
            </div>
          </div>
        </div>
      </div>
      <p v-if="!result.matches.length" class="mt-3 text-sm text-ink-faint">这次没找到可能相关的素材。可以换个检索片段，或者去素材库翻翻。</p>
      <p v-else class="mt-2 text-xs leading-6 text-ink-faint">参考分只用来排序，不是概率。</p>
    </template>
  </section>
</template>
