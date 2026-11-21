<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { Pencil, Plus, Sparkles, Trash2, Wand2, X } from 'lucide-vue-next'
import { ApiError } from '@/api/client'
import { useMock } from '@/lib/mode'
import type { WritingMaterial } from '@/mock/types'
import {
  createWritingMaterial,
  deleteWritingMaterial,
  fetchWritingMaterials,
  generateWritingMaterial,
  updateWritingMaterial,
  verifyWritingMaterial,
  type MaterialDraft,
  type MaterialGenerateResult,
} from '@/api/chinese'
import { PageHeader } from 'xiaobo-ui'

const KIND_OPTIONS = [
  { key: 'person', label: '人物事例' },
  { key: 'quote', label: '名言警句' },
  { key: 'event', label: '时事热点' },
  { key: 'data', label: '数据事实' },
  { key: 'expression', label: '金句表达' },
] as const

const KIND_LABELS: Record<string, string> = Object.fromEntries(
  KIND_OPTIONS.map((k) => [k.key, k.label]),
)

const PAGE_SIZE = 20

const kindFilter = ref('all')
const themeFilter = ref('')
const materials = ref<WritingMaterial[]>([])
const cursor = ref<string | undefined>(undefined)
const hasMore = ref(false)
const listLoading = ref(true)
const listError = ref('')

const showCreate = ref(false)
const createForm = ref(blankForm())
const createSaving = ref(false)
const createError = ref('')

const editingId = ref<number | null>(null)
const editForm = ref(blankForm())
const editSaving = ref(false)
const editError = ref('')

const genTheme = ref('')
const genAngle = ref('')
const genLoading = ref(false)
const genError = ref('')
const genResult = ref<MaterialGenerateResult | null>(null)

const verifyLoadingId = ref<number | null>(null)
const verifyError = ref('')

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

function splitTags(raw: string): string[] {
  return raw
    .split(/[,，;；、\s]+/)
    .map((s) => s.trim())
    .filter(Boolean)
}

function formToDraft(form: MaterialForm): MaterialDraft {
  return {
    kind: form.kind,
    title: form.title.trim(),
    content: form.content.trim(),
    themes: splitTags(form.themes),
    angles: splitTags(form.angles),
    source: form.source.trim() || null,
    note: form.note.trim() || null,
  }
}

const originBadge: Record<string, { label: string; cls: string }> = {
  self: { label: '手写录入', cls: 'bg-ink/[0.06] text-ink-soft' },
  ai: { label: 'AI 生成', cls: 'bg-warn/10 text-warn' },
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
    materials.value = reset ? items : [...materials.value, ...items]
    hasMore.value = items.length === PAGE_SIZE
    cursor.value = items.length > 0 ? String(items[items.length - 1].id) : undefined
  } catch (err) {
    listError.value = errorText(err)
  } finally {
    listLoading.value = false
  }
}

function applyFilter() {
  void loadPage(true)
}

onMounted(() => {
  void loadPage(true)
})

async function submitCreate() {
  if (!createForm.value.title.trim() || !createForm.value.content.trim()) {
    createError.value = '标题与正文必填'
    return
  }
  createSaving.value = true
  createError.value = ''
  try {
    await createWritingMaterial(formToDraft(createForm.value))
    showCreate.value = false
    createForm.value = blankForm()
    await loadPage(true)
  } catch (err) {
    createError.value = errorText(err)
  } finally {
    createSaving.value = false
  }
}

function startEdit(material: WritingMaterial) {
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
  editError.value = ''
}

async function submitEdit() {
  if (editingId.value === null) return
  if (!editForm.value.title.trim() || !editForm.value.content.trim()) {
    editError.value = '标题与正文必填'
    return
  }
  editSaving.value = true
  editError.value = ''
  try {
    const updated = await updateWritingMaterial(editingId.value, {
      title: editForm.value.title.trim(),
      content: editForm.value.content.trim(),
      themes: splitTags(editForm.value.themes),
      angles: splitTags(editForm.value.angles),
      source: editForm.value.source.trim() || null,
      note: editForm.value.note.trim() || null,
    })
    const idx = materials.value.findIndex((m) => m.id === editingId.value)
    if (idx >= 0) materials.value[idx] = updated
    editingId.value = null
  } catch (err) {
    editError.value = errorText(err)
  } finally {
    editSaving.value = false
  }
}

function cancelEdit() {
  editingId.value = null
}

async function removeMaterial(material: WritingMaterial) {
  if (!window.confirm(`删除素材「${material.title}」？此操作不可恢复。`)) return
  try {
    await deleteWritingMaterial(material.id)
    await loadPage(true)
  } catch (err) {
    listError.value = errorText(err)
  }
}

async function runGenerate() {
  if (!genTheme.value.trim()) {
    genError.value = '请先填写主题'
    return
  }
  genLoading.value = true
  genError.value = ''
  try {
    genResult.value = await generateWritingMaterial({
      theme: genTheme.value.trim(),
      angle: genAngle.value.trim() || undefined,
    })
  } catch (err) {
    genError.value = errorText(err)
  } finally {
    genLoading.value = false
  }
}

async function closeGenerated() {
  genResult.value = null
  await loadPage(true)
}

async function discardGenerated() {
  if (!genResult.value) return
  try {
    await deleteWritingMaterial(genResult.value.materialId)
  } catch (err) {
    genError.value = errorText(err)
    return
  }
  await closeGenerated()
}

async function verifyMaterial(material: WritingMaterial) {
  verifyLoadingId.value = material.id
  verifyError.value = ''
  try {
    const result = await verifyWritingMaterial(material.id)
    const target = materials.value.find((m) => m.id === material.id)
    if (target) {
      target.verification = result.verification
      target.note = result.note ?? target.note
    }
  } catch (err) {
    verifyError.value = errorText(err)
  } finally {
    verifyLoadingId.value = null
  }
}
</script>

<template>
  <div>
    <PageHeader
      eyebrow="语文 · 素材库"
      title="写作素材库"
      :desc="useMock
        ? '一座可生长的素材库：手写录入你的积累，AI 帮你按主题生成新素材。'
        : '一座可生长的素材库：手写录入你的积累，AI 帮你按主题生成新素材，未核实的 AI 内容绝不伪装成事实。'"
      accent="chinese"
    />

    <div class="card p-5 md:p-6">
      <h2 class="font-display text-xl font-semibold text-ink">AI 生成素材</h2>
      <p class="mt-1 text-xs leading-5 text-ink-faint">
        按主题生成一条可直接引用的素材。生成结果会自动保存，并标记「AI 生成 · 未核实」；引用前请自行查证来源。
      </p>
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
      <p v-if="genLoading" class="mt-3 text-[15px] leading-7 text-ink-faint">
        AI 正在生成素材，通常需要十几秒，请稍候…
      </p>
      <p v-if="genError" class="mt-3 rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger">
        生成失败：{{ genError }}
      </p>

      <div v-if="genResult" class="mt-4 rounded-xl border border-warn/25 bg-warn/[0.03] p-4">
        <div class="flex flex-wrap items-center gap-2">
          <span class="chip bg-warn/10 text-warn">AI 生成</span>
          <span class="chip bg-danger/10 text-danger">未核实</span>
          <span class="chip border border-line text-ink-faint">{{ KIND_LABELS[genResult.material.kind] ?? genResult.material.kind }}</span>
          <span class="text-xs text-ink-faint">已自动保存至素材库（#{{ genResult.materialId }}）</span>
        </div>
        <p class="mt-3 font-display text-[17px] font-medium text-ink">{{ genResult.material.title }}</p>
        <p class="mt-1.5 text-[15px] leading-7 text-ink-soft">{{ genResult.material.content }}</p>
        <p v-if="genResult.material.source" class="mt-2 text-xs leading-6 text-ink-faint">
          标注来源：{{ genResult.material.source }}
        </p>
        <p v-else class="mt-2 text-xs leading-6 text-warn">AI 未标注来源，引用前务必自行查证。</p>
        <p class="mt-2 text-xs leading-6 text-warn">
          该素材尚未经过核实，不得直接当作事实引用；请在列表中点击「AI 核实」或人工查证后再用。
        </p>
        <div class="mt-3 flex gap-2">
          <button class="btn-ghost" @click="closeGenerated">保留并查看素材库</button>
          <button class="btn-ghost text-danger" @click="discardGenerated">
            <Trash2 class="h-4 w-4" />不合适，删除
          </button>
        </div>
      </div>
    </div>

    <div class="mt-5 card p-5 md:p-6">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <h2 class="font-display text-xl font-semibold text-ink">我的素材</h2>
        <button class="btn-ghost h-8" @click="showCreate = !showCreate; createError = ''">
          <Plus class="h-3.5 w-3.5" />{{ showCreate ? '收起表单' : '手写录入' }}
        </button>
      </div>
      <p v-if="unverifiedCount" class="mt-1 text-xs text-warn">
        {{ unverifiedCount }} 条素材未核实，引用前请先查证或使用「AI 核实」。
      </p>

      <div v-if="showCreate" class="mt-4 rounded-xl border border-line p-4">
        <div class="grid gap-3 sm:grid-cols-2">
          <div>
            <label class="label">类型</label>
            <select v-model="createForm.kind" class="input">
              <option v-for="k in KIND_OPTIONS" :key="k.key" :value="k.key">{{ k.label }}</option>
            </select>
          </div>
          <div>
            <label class="label">标题</label>
            <input v-model="createForm.title" class="input" placeholder="素材标题" />
          </div>
        </div>
        <div class="mt-3">
          <label class="label">正文</label>
          <textarea v-model="createForm.content" rows="3" class="input" placeholder="素材内容，建议凝练成可直接引用的一段" />
        </div>
        <div class="mt-3 grid gap-3 sm:grid-cols-2">
          <div>
            <label class="label">适用主题（逗号分隔）</label>
            <input v-model="createForm.themes" class="input" placeholder="如：边界，自律" />
          </div>
          <div>
            <label class="label">适用角度（逗号分隔）</label>
            <input v-model="createForm.angles" class="input" placeholder="如：心理边界" />
          </div>
        </div>
        <div class="mt-3 grid gap-3 sm:grid-cols-2">
          <div>
            <label class="label">来源（人物 / 出处 / 机构）</label>
            <input v-model="createForm.source" class="input" placeholder="如：陶渊明《饮酒·其五》" />
          </div>
          <div>
            <label class="label">备注</label>
            <input v-model="createForm.note" class="input" placeholder="个人批注（可选）" />
          </div>
        </div>
        <div class="mt-4 flex items-center gap-3">
          <button class="btn-ink" :disabled="createSaving" @click="submitCreate">
            <Plus class="h-4 w-4" />{{ createSaving ? '保存中…' : '保存素材' }}
          </button>
          <p v-if="createError" class="text-sm text-danger">{{ createError }}</p>
        </div>
      </div>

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
        <div class="min-w-[12rem] flex-1">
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

      <div v-if="listLoading && !materials.length" class="mt-6 text-center text-sm text-ink-faint">正在加载素材…</div>
      <div v-else-if="!materials.length" class="mt-6 text-center text-[15px] text-ink-faint">
        还没有素材，试试上方「AI 生成素材」或「手写录入」。
      </div>

      <div v-else class="mt-4 space-y-3">
        <div
          v-for="m in materials"
          :key="m.id"
          class="rounded-xl border border-line p-4"
        >
          <template v-if="editingId === m.id">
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
              <p v-if="editError" class="text-sm text-danger">{{ editError }}</p>
            </div>
          </template>

          <template v-else>
            <div class="flex flex-wrap items-center gap-2">
              <span class="chip border border-chinese/25 text-chinese">{{ KIND_LABELS[m.kind] ?? m.kind }}</span>
              <span class="chip" :class="originBadge[m.origin]?.cls ?? 'bg-ink/[0.06] text-ink-soft'">
                {{ originBadge[m.origin]?.label ?? m.origin }}
              </span>
              <span class="chip" :class="verificationBadge[m.verification]?.cls ?? 'bg-ink/[0.06] text-ink-soft'">
                {{ verificationBadge[m.verification]?.label ?? m.verification }}
              </span>
            </div>
            <p class="mt-2.5 font-display text-[17px] font-medium text-ink">{{ m.title }}</p>
            <p class="mt-1.5 text-[15px] leading-7 text-ink-soft">{{ m.content }}</p>
            <p v-if="m.source" class="mt-2 text-xs leading-6 text-ink-faint">来源：{{ m.source }}</p>
            <p v-else-if="m.origin === 'ai'" class="mt-2 text-xs leading-6 text-warn">AI 未标注来源，引用前务必自行查证。</p>
            <p v-if="m.note" class="mt-1.5 text-xs leading-6 text-ink-faint">备注：{{ m.note }}</p>
            <div class="mt-3 flex flex-wrap items-center gap-2">
              <span v-for="t in m.themes" :key="t" class="chip border border-line text-ink-faint">{{ t }}</span>
              <span v-for="a in m.angles" :key="a" class="chip border border-chinese/20 bg-chinese/[0.04] text-chinese">{{ a }}</span>
            </div>
            <div class="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3">
              <button v-if="m.verification !== 'verified'" class="btn-ghost h-8 text-chinese" :disabled="verifyLoadingId === m.id" @click="verifyMaterial(m)">
                <Sparkles class="h-3.5 w-3.5" />{{ verifyLoadingId === m.id ? '核实中…' : 'AI 核实' }}
              </button>
              <button class="btn-ghost h-8" @click="startEdit(m)">
                <Pencil class="h-3.5 w-3.5" />编辑
              </button>
              <button class="btn-ghost h-8 text-danger" @click="removeMaterial(m)">
                <Trash2 class="h-3.5 w-3.5" />删除
              </button>
            </div>
          </template>
        </div>

        <div v-if="listLoading && materials.length" class="py-2 text-center text-sm text-ink-faint">正在加载…</div>
        <div v-if="hasMore && !listLoading" class="pt-1 text-center">
          <button class="btn-ghost" @click="loadPage(false)">加载更多</button>
        </div>
      </div>
    </div>
  </div>
</template>
