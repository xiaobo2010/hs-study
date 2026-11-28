<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { Bot, Copy, Eye, ImagePlus, Plus, Trash2, Undo2 } from '@lucide/vue'
import { count, SLOTS, SLOT_HINT } from './wenshuEngine'
import { copyText, showToast } from './wenshuStore'
import {
  applyFlowAdopt,
  applyFlowImport,
  emptyFlowPara,
  FLOW_PARA_MAX,
  FLOW_PARA_TEXT_MAX,
  FLOW_SLOT_TEXT_MAX,
  FLOW_TITLE_MAX,
  flowAssemble,
  flowParaBody,
  flowTransitionBlockers,
  nextParaId,
  paraModeConversionIssue,
  setParaMode,
  TRANSITION_BODY_SLOT,
  TRANSITION_SLOTS,
  type FlowAdoptRequest,
  type FlowImportItem,
} from './compositionFlow'
import type { WenshuFlowPara, WenshuParaMode } from './wenshuTypes'
import FlowAiAssist from './FlowAiAssist.vue'
import FlowImportPanel from './FlowImportPanel.vue'

const props = withDefaults(
  defineProps<{ topicText?: string; claim?: string; questionId?: string; disabled?: boolean }>(),
  { topicText: '', claim: '', questionId: '', disabled: false },
)

const title = defineModel<string>('title', { default: '' })
const intro = defineModel<string>('intro', { default: '' })
const paras = defineModel<WenshuFlowPara[]>('paras', { default: () => [] })
const outro = defineModel<string>('outro', { default: '' })

const MODE_LABEL: Record<WenshuParaMode, string> = { text: '整段输入', slots: '六格模板', transition: '过渡模板' }
const TRANSITION_HINT: Record<string, string> = {
  上文论点: '上文收在什么观点上（选填，帮 AI 和你理清衔接）',
  下文论点: '下文要接什么观点（选填，帮 AI 和你理清衔接）',
  过渡句: '承上启下的那一句（必填，进正文的就是它）',
}

const previewOpen = ref(true)
const previewEl = ref<HTMLElement | null>(null)
const importOpen = ref(false)
const importMounted = ref(false)
const aiOpen = ref(false)

function toggleImport(): void {
  importMounted.value = true
  importOpen.value = !importOpen.value
}

const fullText = computed(() => flowAssemble({ intro: intro.value, paras: paras.value, outro: outro.value }))
const fullCount = computed(() => count(fullText.value))
const full = computed(() => paras.value.length >= FLOW_PARA_MAX)
const transitionBlockers = computed(() => flowTransitionBlockers({ intro: intro.value, paras: paras.value, outro: outro.value }))

interface UndoEntry {
  label: string
  intro: string
  paras: WenshuFlowPara[]
  outro: string
}
const undoStack = ref<UndoEntry[]>([])
const undoTop = computed(() => undoStack.value[undoStack.value.length - 1] ?? null)

function pushUndo(label: string): void {
  undoStack.value = [...undoStack.value.slice(-9), { label, intro: intro.value, paras: paras.value, outro: outro.value }]
}

function undoLast(): void {
  const entry = undoStack.value[undoStack.value.length - 1]
  if (!entry) return
  undoStack.value = undoStack.value.slice(0, -1)
  intro.value = entry.intro
  paras.value = entry.paras
  outro.value = entry.outro
  showToast(`已撤销「${entry.label}」`)
}

function undoAdopt(): void {
  if (undoTop.value?.label !== 'AI 采纳') {
    showToast('最近一次改动不是 AI 采纳；右上「撤销」可退回最近一次导入或采纳')
    return
  }
  undoLast()
}

async function togglePreview(): Promise<void> {
  previewOpen.value = !previewOpen.value
  if (!previewOpen.value) return
  await nextTick()
  previewEl.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

function patchPara(id: string, patch: (para: WenshuFlowPara) => WenshuFlowPara): void {
  paras.value = paras.value.map((para) => (para.id === id ? patch(para) : para))
}

function addPara(mode: WenshuParaMode = 'text'): void {
  if (full.value || props.disabled) return
  const para = emptyFlowPara(nextParaId(paras.value), mode)
  paras.value = [...paras.value, para]
}

function dropPara(id: string): void {
  if (props.disabled) return
  const para = paras.value.find((p) => p.id === id)
  if (para && flowParaBody(para).trim() && !window.confirm('这一段有内容，删掉后不保留。确定删除？')) return
  paras.value = paras.value.filter((p) => p.id !== id)
}

function switchMode(para: WenshuFlowPara, mode: WenshuParaMode): void {
  if (props.disabled || para.mode === mode) return
  const issue = paraModeConversionIssue(para, mode)
  if (issue) {
    showToast(issue)
    return
  }
  patchPara(para.id, (p) => setParaMode(p, mode))
}

function setParaText(para: WenshuFlowPara, value: string): void {
  patchPara(para.id, (p) => ({ ...p, text: value.slice(0, FLOW_PARA_TEXT_MAX) }))
}

function setSlot(para: WenshuFlowPara, slot: string, value: string): void {
  patchPara(para.id, (p) => ({ ...p, slots: { ...p.slots, [slot]: value.slice(0, FLOW_SLOT_TEXT_MAX) } }))
}

function applyImport(items: FlowImportItem[], done: (result: { ok: boolean; reason?: string }) => void): void {
  if (props.disabled) {
    done({ ok: false, reason: '当前不可编辑，暂存的文段都还在' })
    return
  }
  let overwriteIntro = false
  let overwriteOutro = false
  for (let attempt = 0; attempt < 3; attempt++) {
    const result = applyFlowImport({ intro: intro.value, paras: paras.value, outro: outro.value }, items, { overwriteIntro, overwriteOutro })
    if (result.ok && result.body) {
      pushUndo('导入文章')
      intro.value = result.body.intro
      paras.value = result.body.paras
      outro.value = result.body.outro
      showToast(`已导入：主体段新增 ${result.paraIds?.length ?? 0} 段，可用「撤销」退回`)
      done({ ok: true })
      return
    }
    if (result.code === 'intro_occupied' && !overwriteIntro) {
      if (!window.confirm('开头已有内容，导入会覆盖开头（覆盖前可撤销一次）。确定覆盖？点「取消」则什么都不改。')) {
        done({ ok: false, reason: '未导入：原文未动，暂存的文段都还在' })
        return
      }
      overwriteIntro = true
      continue
    }
    if (result.code === 'outro_occupied' && !overwriteOutro) {
      if (!window.confirm('结尾已有内容，导入会覆盖结尾（覆盖前可撤销一次）。确定覆盖？点「取消」则什么都不改。')) {
        done({ ok: false, reason: '未导入：原文未动，暂存的文段都还在' })
        return
      }
      overwriteOutro = true
      continue
    }
    done({ ok: false, reason: result.reason || '未导入：原文未动，暂存的文段都还在' })
    return
  }
  done({ ok: false, reason: '未导入：原文未动，暂存的文段都还在' })
}

function applyAdopt(req: FlowAdoptRequest, done: (result: { ok: boolean; reason?: string }) => void): void {
  if (props.disabled) {
    done({ ok: false, reason: '当前不可编辑' })
    return
  }
  const targets = req.scope === 'full'
    ? { intro: intro.value, paras: paras.value.map((p) => flowParaBody(p)), outro: outro.value }
    : {
        intro: '',
        paras: req.paraIds.map((id) => {
          const para = paras.value.find((p) => p.id === id)
          return para ? flowParaBody(para) : ''
        }),
        outro: '',
      }
  const busy = Boolean(targets.intro.trim() || targets.outro.trim() || targets.paras.some((t) => t.trim()))
  if (busy && !window.confirm('采纳会替换目标范围的现有正文（保留各写法草稿，可用「恢复采纳前」退回）。确定采纳？')) {
    done({ ok: false, reason: '未采纳：原文未动' })
    return
  }
  const result = applyFlowAdopt({ intro: intro.value, paras: paras.value, outro: outro.value }, req)
  if (!result.ok || !result.body) {
    done({ ok: false, reason: result.reason || '未采纳：原文未动' })
    return
  }
  pushUndo('AI 采纳')
  intro.value = result.body.intro
  paras.value = result.body.paras
  outro.value = result.body.outro
  done({ ok: true })
}
</script>

<template>
  <section class="card paper-workspace min-w-0 space-y-5 p-4 sm:p-6" aria-label="写作">
    <div class="flex flex-wrap items-baseline justify-between gap-2">
      <h2 class="font-display text-xl font-medium text-ink">写作</h2>
      <span class="text-xs tabular-nums text-ink-faint">全文 {{ fullCount }} 字</span>
    </div>
    <p class="text-xs leading-6 text-ink-faint">标题→开头→主体（整段／六格／过渡）→结尾</p>

    <div class="flex flex-wrap items-center gap-2 border-t border-line pt-3">
      <button type="button" class="btn-ghost h-9" @click="togglePreview">
        <Eye class="h-4 w-4" aria-hidden="true" />{{ previewOpen ? '收起全文预览' : '全文预览' }}
      </button>
      <button type="button" class="btn-ghost h-9" :disabled="!fullText.trim()" @click="copyText(fullText, '全文已复制')">
        <Copy class="h-4 w-4" aria-hidden="true" />复制全文
      </button>
      <button type="button" class="btn-ghost h-9" :aria-expanded="importOpen" @click="toggleImport">
        <ImagePlus class="h-4 w-4" aria-hidden="true" />拍照导入文章
      </button>
      <button type="button" class="btn-ghost h-9" :aria-expanded="aiOpen" @click="aiOpen = !aiOpen">
        <Bot class="h-4 w-4" aria-hidden="true" />AI 写作助手
      </button>
      <button v-if="undoTop" type="button" class="btn-ghost ml-auto h-9" @click="undoLast">
        <Undo2 class="h-4 w-4" aria-hidden="true" />撤销：{{ undoTop.label }}
      </button>
    </div>

    <FlowImportPanel
      v-if="importMounted"
      v-show="importOpen"
      :disabled="disabled"
      :target-key="questionId || 'flow-import'"
      :body-count="paras.length"
      @apply="applyImport"
      @close="importOpen = false"
    />

    <div>
      <label for="flow-title" class="label">作文标题</label>
      <input
        id="flow-title"
        :value="title"
        class="input"
        :maxlength="FLOW_TITLE_MAX"
        placeholder="例如：向内寻找答案"
        :disabled="disabled"
        @input="title = ($event.target as HTMLInputElement).value.slice(0, FLOW_TITLE_MAX)"
      />
    </div>

    <div>
      <label for="flow-intro" class="label">开头</label>
      <textarea
        id="flow-intro"
        :value="intro"
        rows="3"
        class="input block resize-y !text-base"
        placeholder="引材料、亮观点，一两段内说清你要证明什么。"
        :disabled="disabled"
        @input="intro = ($event.target as HTMLTextAreaElement).value.slice(0, FLOW_PARA_TEXT_MAX)"
      />
    </div>

    <div class="space-y-4">
      <div class="flex flex-wrap items-baseline justify-between gap-2">
        <b class="font-display text-lg font-medium text-ink">主体段</b>
        <span class="text-xs tabular-nums text-ink-faint">{{ paras.length }} / {{ FLOW_PARA_MAX }} 段</span>
      </div>

      <article v-for="(para, index) in paras" :key="para.id" class="rounded-2xl border border-line bg-surface p-3.5 sm:p-4">
        <div class="flex flex-wrap items-center gap-1.5">
          <b class="text-sm font-medium text-ink">主体段 {{ index + 1 }}</b>
          <span class="chip h-6 px-2 text-2xs text-ink-faint">{{ count(flowParaBody(para)) }} 字</span>
          <div class="ml-auto flex flex-wrap items-center gap-1">
            <div class="flex rounded-lg border border-line p-0.5" role="group" :aria-label="`主体段 ${index + 1} 写法`">
              <button
                v-for="mode in (['text', 'slots', 'transition'] as WenshuParaMode[])"
                :key="mode"
                type="button"
                class="rounded-md px-2.5 py-1 text-2xs transition-colors"
                :class="para.mode === mode ? 'bg-chinese/[0.08] text-chinese' : 'text-ink-soft hover:bg-ink/[0.04]'"
                :aria-pressed="para.mode === mode"
                :disabled="disabled"
                @click="switchMode(para, mode)"
              >{{ MODE_LABEL[mode] }}</button>
            </div>
            <button
              type="button"
              class="tree-tool text-danger/80"
              :disabled="disabled"
              :aria-label="`删除主体段 ${index + 1}`"
              @click="dropPara(para.id)"
            ><Trash2 class="h-3.5 w-3.5" /></button>
          </div>
        </div>

        <p class="mt-1 text-2xs leading-5 text-ink-faint">切换不丢稿：整段、六格、过渡三种写法各自保留草稿</p>

        <template v-if="para.mode === 'text'">
          <label :for="`flow-para-${para.id}`" class="sr-only">主体段 {{ index + 1 }} 整段</label>
          <textarea
            :id="`flow-para-${para.id}`"
            :value="para.text"
            rows="5"
            class="input mt-2 block resize-y !text-base"
            placeholder="这一段整体写：观点、事例、分析，一段成篇。"
            :disabled="disabled"
            @input="setParaText(para, ($event.target as HTMLTextAreaElement).value)"
          />
        </template>
        <template v-else-if="para.mode === 'slots'">
          <div class="mt-2 space-y-2.5">
            <div v-for="slot in SLOTS" :key="slot" class="grid items-start gap-1.5 sm:grid-cols-[7.5rem_minmax(0,1fr)]">
              <div>
                <b class="block text-sm font-medium text-ink">{{ slot }}</b>
                <span class="mt-0.5 block text-xs leading-5 text-ink-faint">{{ SLOT_HINT[slot] }}</span>
              </div>
              <label :for="`flow-para-${para.id}-${slot}`" class="sr-only">主体段 {{ index + 1 }} {{ slot }}</label>
              <textarea
                :id="`flow-para-${para.id}-${slot}`"
                :value="para.slots[slot] || ''"
                :rows="slot === '事例句' ? 3 : 2"
                class="input block resize-y !text-base"
                :placeholder="SLOT_HINT[slot]"
                :disabled="disabled"
                @input="setSlot(para, slot, ($event.target as HTMLTextAreaElement).value)"
              />
            </div>
          </div>
        </template>
        <template v-else>
          <div class="mt-2 space-y-2.5">
            <div v-for="slot in TRANSITION_SLOTS" :key="slot" class="grid items-start gap-1.5 sm:grid-cols-[7.5rem_minmax(0,1fr)]">
              <div>
                <b class="block text-sm font-medium text-ink">
                  {{ slot }}
                  <span v-if="slot === TRANSITION_BODY_SLOT" class="ml-1 text-2xs text-danger">必填</span>
                </b>
                <span class="mt-0.5 block text-xs leading-5 text-ink-faint">{{ TRANSITION_HINT[slot] }}</span>
              </div>
              <div>
                <label :for="`flow-para-${para.id}-${slot}`" class="sr-only">主体段 {{ index + 1 }} {{ slot }}</label>
                <textarea
                  :id="`flow-para-${para.id}-${slot}`"
                  :value="para.slots[slot] || ''"
                  :rows="slot === TRANSITION_BODY_SLOT ? 3 : 2"
                  class="input block resize-y !text-base"
                  :class="slot === TRANSITION_BODY_SLOT && !(para.slots[slot] || '').trim() ? '!border-danger/50' : ''"
                  :placeholder="TRANSITION_HINT[slot]"
                  :required="slot === TRANSITION_BODY_SLOT"
                  :disabled="disabled"
                  @input="setSlot(para, slot, ($event.target as HTMLTextAreaElement).value)"
                />
                <p
                  v-if="slot === TRANSITION_BODY_SLOT && !(para.slots[slot] || '').trim()"
                  class="mt-1 text-2xs leading-5 text-danger"
                  :data-testid="`flow-transition-required-${para.id}`"
                >过渡句必填：只有它进正文，上文／下文论点只作衔接依据。</p>
              </div>
            </div>
          </div>
        </template>
      </article>

      <div class="flex flex-wrap items-center gap-2">
        <button type="button" class="btn-ghost min-h-11" :disabled="disabled || full" @click="addPara('text')">
          <Plus class="h-4 w-4" aria-hidden="true" />加一段
        </button>
        <button type="button" class="btn-ghost min-h-11" :disabled="disabled || full" @click="addPara('transition')">加过渡段</button>
      </div>
      <p v-if="full" class="text-2xs text-ink-faint">主体段已到上限（{{ FLOW_PARA_MAX }} 段）。</p>
      <p v-if="transitionBlockers.length" class="text-2xs leading-5 text-danger" data-testid="flow-transition-blockers">
        过渡段 {{ transitionBlockers.join('、') }} 的「过渡句」还没写（必填）；写完或改回整段写法，才算写作完成、才能进点评。
      </p>
    </div>

    <div>
      <label for="flow-outro" class="label">结尾</label>
      <textarea
        id="flow-outro"
        :value="outro"
        rows="3"
        class="input block resize-y !text-base"
        placeholder="回扣观点收束，不重复原话。"
        :disabled="disabled"
        @input="outro = ($event.target as HTMLTextAreaElement).value.slice(0, FLOW_PARA_TEXT_MAX)"
      />
    </div>

    <FlowAiAssist
      v-model:open="aiOpen"
      :question-id="questionId"
      :topic-text="topicText"
      :claim="claim"
      :intro="intro"
      :paras="paras"
      :outro="outro"
      :disabled="disabled"
      @adopt="applyAdopt"
      @undo="undoAdopt"
    />

    <div v-show="previewOpen" id="flow-preview" ref="previewEl" class="rounded-2xl border border-line bg-ink/[0.02] p-4" aria-label="本地全文预览">
      <div class="flex flex-wrap items-baseline justify-between gap-2">
        <b class="font-display text-lg font-medium text-ink">本地全文预览</b>
        <span class="text-xs tabular-nums text-ink-faint">{{ fullCount }} 字</span>
      </div>
      <p v-if="title.trim()" class="mt-3 break-words font-display text-lg font-medium text-ink">{{ title }}</p>
      <p v-if="fullText.trim()" class="mt-2 break-words whitespace-pre-wrap text-[15px] leading-8 text-ink-soft">{{ fullText }}</p>
      <p v-else class="mt-2 rounded-xl border border-dashed border-line px-3 py-6 text-center text-xs leading-5 text-ink-faint">先写开头或一段正文</p>
      <div class="mt-3 flex flex-wrap gap-2">
        <button type="button" class="btn-ghost h-9" :disabled="!fullText.trim()" @click="copyText(fullText, '全文已复制')">复制全文</button>
      </div>
    </div>
    <p v-if="!previewOpen" class="rounded-2xl border border-dashed border-line px-3 py-2.5 text-center text-xs leading-5 text-ink-faint">
      全文预览已收起 · 当前 {{ fullCount }} 字
      <button type="button" class="ml-1 rounded-sm underline" @click="togglePreview">展开</button>
    </p>
  </section>
</template>

<style scoped>
@reference "../../style.css";
.tree-tool {
  @apply inline-flex min-h-8 items-center justify-center gap-0.5 rounded-md border border-transparent px-1.5 text-2xs text-ink-soft transition-colors hover:border-line hover:bg-sand/50 disabled:pointer-events-none disabled:opacity-40 focus-visible:outline-2 focus-visible:outline-brand;
}
</style>
