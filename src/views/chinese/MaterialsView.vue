<script setup lang="ts">
import FilterResults from '@/components/FilterResults.vue'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import { Pencil, Plus, Sparkles, Trash2, Wand2, X } from '@lucide/vue'
import { ApiError } from '@/api/client'
import { useMock } from '@/lib/mode'
import type { WritingMaterial } from '@/mock/types'
import {
  deleteWritingMaterial,
  fetchWritingMaterials,
  generateWritingMaterial,
  updateWritingMaterial,
  verifyWritingMaterial,
  type MaterialGenerateResult,
} from '@/api/chinese'
import OcrInput from './ChineseOcrInput.vue'
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'
import WebSearchButton from '@/components/search/WebSearchButton.vue'
import { safeWebUrl } from '@/api/web-search'
import WenshuCardsBook from './WenshuCardsBook.vue'
import ChineseOvenLoader from './ChineseOvenLoader.vue'
import ChineseMaterialDetail from './ChineseMaterialDetail.vue'
import MaterialCompactCard from './MaterialCompactCard.vue'
import { personalMaterialQuote } from './materialCards'
import { useWenshuLibrary } from './wenshuApi'
import { sameSession, sessionKey } from '@/views/library/sessionIdentity'

import { materialKinds as KIND_OPTIONS, splitMaterialTags } from './materialForm'
import { appendRecognizedText, useWritingLeaveGuard } from './writingDraft'

const KIND_LABELS: Record<string, string> = Object.fromEntries(
  KIND_OPTIONS.map((k) => [k.key, k.label]),
)

const PAGE_SIZE = 20

const route = useRoute()
const router = useRouter()
const { state: lib, ensure } = useWenshuLibrary()

const shelf = computed(() => deepScope.value ?? (route.query.tab === 'mine' ? 'mine' : 'public'))
const detailId = computed(() => typeof route.query.item === 'string' && /^\d+$/.test(route.query.item) ? route.query.item : '')

const deepScope = computed<'public' | null>(() => {
  const id = route.query.card
  if (typeof id !== 'string' || !id) return null
  return (lib.data?.cards ?? []).some((c) => c.id === id) ? 'public' : null
})

function pickShelf(next: 'public' | 'mine'): void {
  const query = { ...route.query }
  delete query.tab
  delete query.card
  delete query.item
  if (next === 'mine') query.tab = 'mine'
  void router.push({ path: '/chinese/materials', query })
}

const kindFilter = ref('all')
const themeFilter = ref('')
const materials = ref<WritingMaterial[]>([])
const cursor = ref<string | undefined>(undefined)
const hasMore = ref(false)
const listLoading = ref(true)
const listError = ref('')

const editingId = ref<number | null>(null)
const expandedId = ref<number | null>(null)
const editForm = ref(blankForm())
const editSaving = ref(false)
const editError = ref('')
const editSnapshot = ref('')

const editDirty = computed(() => editingId.value !== null && JSON.stringify(editForm.value) !== editSnapshot.value)
const detailRef = ref<{ dirty: boolean; busy: boolean } | null>(null)
const detailDirty = computed(() => !!detailRef.value?.dirty)
const detailBusy = computed(() => !!detailRef.value?.busy)
const anyDirty = computed(() => editDirty.value || detailDirty.value)
const anySaving = computed(() => editSaving.value || detailBusy.value)
const LEAVE_MESSAGE = '有尚未保存的素材修改，确定离开吗？'
useWritingLeaveGuard(() => anyDirty.value, LEAVE_MESSAGE, () => anySaving.value)

// 同路由 query 切换（detailId / shelf）不会触发路由离开守卫，在此统一拦截：
// 保存中直接阻断，未保存修改需二次确认；确认后丢弃内联编辑，详情编辑随新 detailId 重挂自然丢弃。
onBeforeRouteUpdate(() => {
  if (anySaving.value) return false
  if (anyDirty.value && !window.confirm(LEAVE_MESSAGE)) return false
  if (anyDirty.value) {
    editingId.value = null
    editError.value = ''
  }
  return true
})

const genTheme = ref('')
const genAngle = ref('')
const genLoading = ref(false)
const genError = ref('')
const genResult = ref<MaterialGenerateResult | null>(null)

const verifyLoadingId = ref<number | null>(null)
const verifyError = ref('')

const identity = computed(() => sessionKey())

let alive = true
let listSeq = 0
let editSeq = 0
let genSeq = 0
let verifySeq = 0
let delSeq = 0

onUnmounted(() => {
  alive = false
  listSeq++
  editSeq++
  genSeq++
  verifySeq++
  delSeq++
})

watch(identity, (next, prev) => {
  if (prev === 'anonymous' && next !== 'anonymous' && sameSession('anonymous')) return
  listSeq++
  editSeq++
  genSeq++
  verifySeq++
  delSeq++
  listLoading.value = false
  editSaving.value = false
  genLoading.value = false
  verifyLoadingId.value = null
  materials.value = []
  cursor.value = undefined
  hasMore.value = false
  editingId.value = null
  expandedId.value = null
  editError.value = ''
  genResult.value = null
  void loadPage(true)
})

interface MaterialForm {
  kind: string
  title: string
  content: string
  themes: string
  angles: string
  source: string
  note: string
}

function blankForm(): MaterialForm {
  return { kind: 'person', title: '', content: '', themes: '', angles: '', source: '', note: '' }
}

function errorText(err: unknown): string {
  if (err instanceof ApiError) return `${err.message}（${err.code}）`
  return err instanceof Error ? err.message : String(err)
}

const originBadge: Record<string, { label: string; cls: string }> = {
  self: { label: '手写录入', cls: 'bg-ink/[0.06] text-ink-soft' },
  ai: { label: 'AI 生成', cls: 'bg-warn/10 text-warn' },
  web: { label: '网页来源', cls: 'bg-chinese/10 text-chinese' },
}

function sourceLink(source: string): string | null {
  return safeWebUrl(source)
}

function sourceHost(source: string): string {
  try {
    return new URL(source).hostname
  } catch {
    return source
  }
}

const verificationBadge: Record<string, { label: string; cls: string }> = {
  verified: { label: '已核实', cls: 'bg-success/10 text-success' },
  unverified: { label: '未核实', cls: 'bg-danger/10 text-danger' },
  failed: { label: '核实未通过', cls: 'bg-danger/10 text-danger' },
}

const unverifiedCount = computed(
  () => materials.value.filter((m) => m.verification !== 'verified').length,
)

async function loadPage(reset: boolean) {
  const seq = ++listSeq
  const idKey = sessionKey()
  if (reset) {
    materials.value = []
    cursor.value = undefined
    hasMore.value = false
  }
  listLoading.value = true
  listError.value = ''
  try {
    const items = await fetchWritingMaterials({
      kind: kindFilter.value === 'all' ? undefined : kindFilter.value,
      theme: themeFilter.value.trim() || undefined,
      cursor: cursor.value,
      limit: PAGE_SIZE,
    })
    if (!alive || seq !== listSeq || !sameSession(idKey)) return
    materials.value = reset ? items : [...materials.value, ...items]
    hasMore.value = items.length === PAGE_SIZE
    cursor.value = items.length > 0 ? String(items[items.length - 1].id) : undefined
  } catch (err) {
    if (!alive || seq !== listSeq || !sameSession(idKey)) return
    listError.value = errorText(err)
  } finally {
    if (seq === listSeq) listLoading.value = false
  }
}

function applyFilter() {
  void loadPage(true)
}

onMounted(() => {
  void ensure()
  void loadPage(true)
})

watch(shelf, (next) => {
  if (next === 'mine') void loadPage(true)
})

function startEdit(material: WritingMaterial) {
  if (editSaving.value || detailBusy.value) return
  if (anyDirty.value && !window.confirm('有尚未保存的素材修改，确定放弃吗？')) return
  expandedId.value = material.id
  editingId.value = material.id
  editForm.value = {
    kind: material.kind,
    title: material.title,
    content: material.content,
    themes: material.themes.join('，'),
    angles: material.angles.join('，'),
    source: material.source ?? '',
    note: material.note ?? '',
  }
  editSnapshot.value = JSON.stringify(editForm.value)
  editError.value = ''
}

async function submitEdit() {
  const targetId = editingId.value
  if (targetId === null) return
  if (!editForm.value.title.trim() || !editForm.value.content.trim()) {
    editError.value = '标题与正文必填'
    return
  }
  const seq = ++editSeq
  const idKey = sessionKey()
  editSaving.value = true
  editError.value = ''
  try {
    const updated = await updateWritingMaterial(targetId, {
      title: editForm.value.title.trim(),
      content: editForm.value.content.trim(),
      themes: splitMaterialTags(editForm.value.themes),
      angles: splitMaterialTags(editForm.value.angles),
      source: editForm.value.source.trim() || null,
      note: editForm.value.note.trim() || null,
    })
    if (!alive || seq !== editSeq || !sameSession(idKey)) return
    const idx = materials.value.findIndex((m) => m.id === targetId)
    if (idx >= 0) materials.value[idx] = updated
    if (editingId.value === targetId) editingId.value = null
  } catch (err) {
    if (!alive || seq !== editSeq || !sameSession(idKey)) return
    editError.value = errorText(err)
  } finally {
    if (seq === editSeq) editSaving.value = false
  }
}

function cancelEdit() {
  if (editSaving.value) return
  if (editDirty.value && !window.confirm('有尚未保存的素材修改，确定放弃吗？')) return
  editingId.value = null
}

function toggleMaterial(material: WritingMaterial): void {
  if (editingId.value === material.id) return
  expandedId.value = expandedId.value === material.id ? null : material.id
}

function collapseMaterial(material: WritingMaterial): void {
  if (editingId.value === material.id) {
    cancelEdit()
    if (editingId.value === material.id) return
  }
  if (expandedId.value === material.id) expandedId.value = null
}

function appendEditOcr(text: string) {
  if (!editSaving.value) editForm.value.content = appendRecognizedText(editForm.value.content, text)
}

async function removeMaterial(material: WritingMaterial) {
  if (!window.confirm(`删除素材「${material.title}」？此操作不可恢复。`)) return
  const seq = ++delSeq
  const idKey = sessionKey()
  try {
    await deleteWritingMaterial(material.id)
    if (!alive || seq !== delSeq || !sameSession(idKey)) return
    await loadPage(true)
  } catch (err) {
    if (!alive || seq !== delSeq || !sameSession(idKey)) return
    listError.value = errorText(err)
  }
}

async function runGenerate() {
  if (!genTheme.value.trim()) {
    genError.value = '请先填写主题'
    return
  }
  const seq = ++genSeq
  const idKey = sessionKey()
  genLoading.value = true
  genError.value = ''
  try {
    const result = await generateWritingMaterial({
      theme: genTheme.value.trim(),
      angle: genAngle.value.trim() || undefined,
    })
    if (!alive || seq !== genSeq || !sameSession(idKey)) return
    genResult.value = result
  } catch (err) {
    if (!alive || seq !== genSeq || !sameSession(idKey)) return
    genError.value = errorText(err)
  } finally {
    if (seq === genSeq) genLoading.value = false
  }
}

async function closeGenerated() {
  genResult.value = null
  await loadPage(true)
}

async function discardGenerated() {
  if (!genResult.value) return
  const seq = ++genSeq
  const idKey = sessionKey()
  try {
    await deleteWritingMaterial(genResult.value.materialId)
  } catch (err) {
    if (!alive || seq !== genSeq || !sameSession(idKey)) return
    genError.value = errorText(err)
    return
  }
  if (!alive || seq !== genSeq || !sameSession(idKey)) return
  await closeGenerated()
}

async function verifyMaterial(material: WritingMaterial) {
  const seq = ++verifySeq
  const idKey = sessionKey()
  verifyLoadingId.value = material.id
  verifyError.value = ''
  try {
    const result = await verifyWritingMaterial(material.id)
    if (!alive || seq !== verifySeq || !sameSession(idKey)) return
    const target = materials.value.find((m) => m.id === material.id)
    if (target) {
      target.verification = result.verification
      target.note = result.note ?? target.note
    }
  } catch (err) {
    if (!alive || seq !== verifySeq || !sameSession(idKey)) return
    verifyError.value = errorText(err)
  } finally {
    if (seq === verifySeq) verifyLoadingId.value = null
  }
}
</script>

<template>
  <div class="min-w-0">
    <div class="lg:flex lg:items-start lg:gap-8">
      <div class="min-w-0 flex-1">
        <StudyWorkspaceHeader
          class="mb-5"
          eyebrow="语文 · 素材库"
          title="作文素材库"
          :description="useMock
            ? '公开素材库收录人物事例、名言与现象；个人素材库存自己的积累和 AI 生成内容。'
            : '公开素材库收录人物事例、名言与现象；个人素材库存自己的积累和 AI 生成内容。AI 生成内容会标注未核实，引用前请自查。'"
          subject="chinese"
        />

        <div class="mb-4 flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            class="chip border"
            :class="shelf === 'public' ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
            :aria-pressed="shelf === 'public'"
            @click="pickShelf('public')"
          >公开素材库</button>
          <button
            type="button"
            class="chip border"
            :class="shelf === 'mine' ? 'border-chinese/30 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-soft'"
            :aria-pressed="shelf === 'mine'"
            @click="pickShelf('mine')"
          >个人素材库</button>
          <span class="ml-auto self-center text-xs text-ink-faint">公开素材直接用；个人素材可录入、生成和管理</span>
        </div>

        <ChineseMaterialDetail ref="detailRef" v-if="shelf === 'mine' && detailId" :key="detailId" :material-id="detailId" />

        <WenshuCardsBook v-else-if="shelf === 'public'" embedded @collected-change="loadPage(true)" />

        <template v-else>
          <div class="card p-5 md:p-6">
            <h2 class="font-display text-xl font-medium text-ink">AI 生成素材</h2>
            <p class="mt-1 text-xs leading-5 text-ink-faint">自动存入「我的素材」· 未核实，请查证</p>
            <div class="mt-4 grid gap-3 sm:grid-cols-[1fr_1fr_auto]">
              <div>
                <label class="label">主题</label>
                <input v-model="genTheme" class="input" placeholder="如：边界 / 创新 / 挫折" @keydown.enter="runGenerate" />
              </div>
              <div>
                <label class="label">切入角度（可选）</label>
                <input v-model="genAngle" class="input" placeholder="如：心理边界" @keydown.enter="runGenerate" />
              </div>
              <div class="flex items-end">
                <button class="btn-ink w-full sm:w-auto" :disabled="genLoading" @click="runGenerate">
                  <Wand2 class="h-4 w-4" />{{ genLoading ? '生成中…' : '生成素材' }}
                </button>
              </div>
            </div>
            <ChineseOvenLoader v-if="genLoading" class="mt-3" />
            <p v-if="genError" class="mt-3 rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger">
              生成失败：{{ genError }}
            </p>

            <div v-if="genResult" class="mt-4 rounded-xl border border-warn/25 bg-warn/[0.03] p-4">
              <div class="flex flex-wrap items-center gap-2">
                <span class="chip bg-warn/10 text-warn">AI 生成</span>
                <span class="chip bg-danger/10 text-danger">未核实</span>
                <span class="chip border border-line text-ink-faint">{{ KIND_LABELS[genResult.material.kind] ?? genResult.material.kind }}</span>
                <span class="text-xs text-ink-faint">已自动保存至个人素材库（#{{ genResult.materialId }}）</span>
              </div>
              <p class="mt-3 font-display text-[17px] font-medium text-ink">{{ genResult.material.title }}</p>
              <p class="mt-1.5 text-[15px] leading-7 text-ink-soft">{{ genResult.material.content }}</p>
              <p v-if="genResult.material.source" class="mt-2 text-xs leading-6 text-ink-faint">
                标注来源：{{ genResult.material.source }}
              </p>
              <p v-else class="mt-2 text-xs leading-6 text-warn">AI 未标注来源，引用前请查证。</p>
              <p class="mt-2 text-xs leading-6 text-warn">
                未经核实，不要直接当作事实；点「AI 核实」或人工查证后再用。
              </p>
              <div class="mt-3 flex gap-2">
                <button class="btn-ghost" @click="closeGenerated">保留并查看我的素材</button>
                <button class="btn-ghost text-danger" @click="discardGenerated">
                  <Trash2 class="h-4 w-4" />不合适，删除
                </button>
              </div>
            </div>
          </div>

          <div class="mt-5 card p-5 md:p-6">
            <div class="flex flex-wrap items-center justify-between gap-3">
              <h2 class="font-display text-xl font-medium text-ink">我的素材</h2>
              <WebSearchButton default-target="material" />
              <RouterLink to="/chinese/materials/new" class="btn-ink">
                <Plus class="h-4 w-4" aria-hidden="true" /> 录入素材
              </RouterLink>
            </div>
            <p v-if="unverifiedCount" class="mt-1 text-xs text-warn">
              {{ unverifiedCount }} 条未核实，请查证
            </p>

            <div class="mt-4 flex flex-wrap items-end gap-3 border-t border-line pt-4">
              <div>
                <label class="label">类型</label>
                <div class="flex flex-wrap gap-1.5">
                  <button
                    class="chip border"
                    :class="kindFilter === 'all' ? 'border-chinese/40 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-faint'"
                    @click="kindFilter = 'all'; applyFilter()"
                  >全部</button>
                  <button
                    v-for="k in KIND_OPTIONS"
                    :key="k.key"
                    class="chip border"
                    :class="kindFilter === k.key ? 'border-chinese/40 bg-chinese/[0.06] text-chinese' : 'border-line text-ink-faint'"
                    @click="kindFilter = k.key; applyFilter()"
                  >{{ k.label }}</button>
                </div>
              </div>
              <div class="min-w-0 flex-1 basis-48">
                <label class="label">主题</label>
                <input
                  v-model="themeFilter"
                  class="input"
                  placeholder="按主题筛选，如：边界"
                  @keydown.enter="applyFilter"
                />
              </div>
              <button class="btn-ghost h-9" @click="applyFilter"><Sparkles class="h-3.5 w-3.5" />筛选</button>
            </div>

            <p v-if="listError" class="mt-4 rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger">
              素材加载失败：{{ listError }}
            </p>
            <p v-if="verifyError" class="mt-4 rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger">
              AI 核实失败：{{ verifyError }}
            </p>

            <Transition name="study-load" mode="out-in">
            <ChineseOvenLoader v-if="listLoading && !materials.length" class="mt-6" />
            <div v-else-if="!materials.length && !listError" class="mt-6 text-center text-[15px] text-ink-faint">
              还没有素材，试试上方「AI 生成素材」或「录入素材」。
            </div>

            <div v-else class="mt-4 space-y-3">
            <FilterResults class="space-y-2">
              <MaterialCompactCard
                v-for="m in materials"
                :key="m.id"
                :dom-id="`material-${m.id}`"
                :badge="KIND_LABELS[m.kind] ?? m.kind"
                :title="m.title"
                :quote="personalMaterialQuote(m)"
                :expanded="expandedId === m.id || editingId === m.id"
                @toggle="toggleMaterial(m)"
                @collapse="collapseMaterial(m)"
              >
                <template v-if="editingId === m.id">
                  <fieldset :disabled="editSaving" class="min-w-0">
                    <div class="grid gap-3 sm:grid-cols-2">
                      <div>
                        <label class="label">类型（不可改）</label>
                        <input class="input" :value="KIND_LABELS[m.kind] ?? m.kind" disabled />
                      </div>
                      <div>
                        <label class="label">标题</label>
                        <input v-model="editForm.title" class="input" />
                      </div>
                    </div>
                    <div class="mt-3">
                      <label class="label">正文</label>
                      <textarea v-model="editForm.content" rows="3" class="input" />
                    </div>
                    <div class="mt-3">
                      <OcrInput :key="editingId ?? 'none'" :disabled="editSaving" @recognized="appendEditOcr" />
                      <p class="mt-2 text-xs leading-5 text-ink-faint">识别文字追加到末尾，可校对</p>
                    </div>
                    <div class="mt-3 grid gap-3 sm:grid-cols-2">
                      <div>
                        <label class="label">适用主题（逗号分隔）</label>
                        <input v-model="editForm.themes" class="input" />
                      </div>
                      <div>
                        <label class="label">适用角度（逗号分隔）</label>
                        <input v-model="editForm.angles" class="input" />
                      </div>
                    </div>
                    <div class="mt-3 grid gap-3 sm:grid-cols-2">
                      <div>
                        <label class="label">来源</label>
                        <input v-model="editForm.source" class="input" />
                      </div>
                      <div>
                        <label class="label">备注</label>
                        <input v-model="editForm.note" class="input" />
                      </div>
                    </div>
                    <div class="mt-3 flex items-center gap-3">
                      <button class="btn-ink" :disabled="editSaving" @click="submitEdit">
                        {{ editSaving ? '保存中…' : '保存修改' }}
                      </button>
                      <button class="btn-ghost" @click="cancelEdit"><X class="h-4 w-4" />取消</button>
                      <ChineseOvenLoader v-if="editSaving" compact />
                      <p v-if="editError" class="text-sm text-danger">{{ editError }}</p>
                    </div>
                  </fieldset>
                </template>

                <template v-else>
                  <div class="flex flex-wrap items-center gap-2">
                    <span class="chip border border-chinese/25 text-chinese">{{ KIND_LABELS[m.kind] ?? m.kind }}</span>
                    <span v-if="m.wenshuCardId" class="chip border border-warn/30 bg-warn/[0.06] text-warn">来自公开素材</span>
                    <span class="chip" :class="originBadge[m.origin]?.cls ?? 'bg-ink/[0.06] text-ink-soft'">
                      {{ originBadge[m.origin]?.label ?? m.origin }}
                    </span>
                    <span class="chip" :class="verificationBadge[m.verification]?.cls ?? 'bg-ink/[0.06] text-ink-soft'">
                      {{ verificationBadge[m.verification]?.label ?? m.verification }}
                    </span>
                  </div>
                  <p class="mt-2.5 whitespace-pre-wrap break-words text-[15px] leading-7 text-ink-soft">{{ m.content }}</p>
                  <p v-if="m.source" class="mt-2 text-xs leading-6 text-ink-faint">
                    来源：<a
                      v-if="sourceLink(m.source)"
                      class="underline-offset-4 hover:underline"
                      :href="sourceLink(m.source)!"
                      target="_blank"
                      rel="noopener noreferrer"
                    >{{ sourceHost(m.source) }}</a><template v-else>{{ m.source }}</template>
                  </p>
                  <p v-else-if="m.origin === 'ai'" class="mt-2 text-xs leading-6 text-warn">AI 未标注来源，引用前请查证。</p>
                  <p v-if="m.note" class="mt-1.5 text-xs leading-6 text-ink-faint">备注：{{ m.note }}</p>
                  <div v-if="m.themes.length || m.angles.length" class="mt-3 flex flex-wrap items-center gap-2">
                    <span v-for="t in m.themes" :key="t" class="chip border border-line text-ink-faint">{{ t }}</span>
                    <span v-for="a in m.angles" :key="a" class="chip border border-chinese/20 bg-chinese/[0.04] text-chinese">{{ a }}</span>
                  </div>
                  <div class="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3">
                    <button v-if="m.verification !== 'verified'" class="btn-ghost h-8 text-chinese" :disabled="verifyLoadingId === m.id" @click="verifyMaterial(m)">
                      <Sparkles class="h-3.5 w-3.5" />{{ verifyLoadingId === m.id ? '核实中…' : 'AI 核实' }}
                    </button>
                    <ChineseOvenLoader v-if="verifyLoadingId === m.id" compact />
                    <RouterLink
                      class="btn-ghost h-8"
                      :to="{ path: '/chinese/materials', query: { ...route.query, tab: 'mine', item: String(m.id) } }"
                    >打开详情</RouterLink>
                    <button class="btn-ghost h-8" @click="startEdit(m)">
                      <Pencil class="h-3.5 w-3.5" />编辑
                    </button>
                    <button class="btn-ghost h-8 text-danger" @click="removeMaterial(m)">
                      <Trash2 class="h-3.5 w-3.5" />删除
                    </button>
                  </div>
                </template>
              </MaterialCompactCard>

            </FilterResults>
              <ChineseOvenLoader v-if="listLoading && materials.length" compact class="py-2" />
              <div v-if="hasMore && !listLoading" class="pt-1 text-center">
                <button class="btn-ghost" @click="loadPage(false)">加载更多</button>
              </div>
            </div>
            </Transition>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>
