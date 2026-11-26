<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { Copy, Eye, Plus, Trash2 } from 'lucide-vue-next'
import { count, SLOTS, SLOT_HINT } from './wenshuEngine'
import { copyText } from './wenshuStore'
import {
  emptyFlowPara,
  FLOW_PARA_MAX,
  FLOW_PARA_TEXT_MAX,
  FLOW_SLOT_TEXT_MAX,
  FLOW_TITLE_MAX,
  flowAssemble,
  flowParaBody,
  nextParaId,
  setParaMode,
} from './compositionFlow'
import type { WenshuFlowPara, WenshuParaMode } from './wenshuTypes'

const props = withDefaults(defineProps<{ topicText?: string; disabled?: boolean }>(), { topicText: '', disabled: false })

const title = defineModel<string>('title', { default: '' })
const intro = defineModel<string>('intro', { default: '' })
const paras = defineModel<WenshuFlowPara[]>('paras', { default: () => [] })
const outro = defineModel<string>('outro', { default: '' })

const MODE_LABEL: Record<WenshuParaMode, string> = { text: '整段输入', slots: '六格模板' }

const previewOpen = ref(true)
const previewEl = ref<HTMLElement | null>(null)

const fullText = computed(() => flowAssemble({ intro: intro.value, paras: paras.value, outro: outro.value }))
const fullCount = computed(() => count(fullText.value))
const full = computed(() => paras.value.length >= FLOW_PARA_MAX)

async function togglePreview(): Promise<void> {
  previewOpen.value = !previewOpen.value
  if (!previewOpen.value) return
  await nextTick()
  previewEl.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

function patchPara(id: string, patch: (para: WenshuFlowPara) => WenshuFlowPara): void {
  paras.value = paras.value.map((para) => (para.id === id ? patch(para) : para))
}

function addPara(): void {
  if (full.value || props.disabled) return
  const para = emptyFlowPara(nextParaId(paras.value), 'text')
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
  patchPara(para.id, (p) => setParaMode(p, mode))
}

function setParaText(para: WenshuFlowPara, value: string): void {
  patchPara(para.id, (p) => ({ ...p, text: value.slice(0, FLOW_PARA_TEXT_MAX) }))
}

function setSlot(para: WenshuFlowPara, slot: string, value: string): void {
  patchPara(para.id, (p) => ({ ...p, slots: { ...p.slots, [slot]: value.slice(0, FLOW_SLOT_TEXT_MAX) } }))
}
</script>

<template>
  <section class="card paper-workspace min-w-0 space-y-5 p-4 sm:p-6" aria-label="写作">
    <div class="flex flex-wrap items-baseline justify-between gap-2">
      <h2 class="font-display text-xl font-medium text-ink">写作</h2>
      <span class="text-xs tabular-nums text-ink-faint">全文 {{ fullCount }} 字</span>
    </div>
    <p class="text-xs leading-6 text-ink-faint">题目、标题 → 开头 → 主体段（可增删）→ 结尾。每段可选「整段输入」或「六格模板」，切换都保稿。</p>

    <div class="flex flex-wrap items-center gap-2 border-t border-line pt-3">
      <button type="button" class="btn-ghost h-9" @click="togglePreview">
        <Eye class="h-4 w-4" aria-hidden="true" />{{ previewOpen ? '收起全文预览' : '全文预览' }}
      </button>
      <button type="button" class="btn-ghost h-9" :disabled="!fullText.trim()" @click="copyText(fullText, '全文已复制')">
        <Copy class="h-4 w-4" aria-hidden="true" />复制全文
      </button>
      <span class="text-xs text-ink-faint">预览随输入实时拼接，随时点「全文预览」直接看。</span>
    </div>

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
                v-for="mode in (['text', 'slots'] as WenshuParaMode[])"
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

        <p class="mt-1 text-2xs leading-5 text-ink-faint">两种写法随时切，切走的稿留着，回来还在。</p>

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
        <template v-else>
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
      </article>

      <button type="button" class="btn-ghost min-h-11" :disabled="disabled || full" @click="addPara">
        <Plus class="h-4 w-4" aria-hidden="true" />加一段
      </button>
      <p v-if="full" class="text-2xs text-ink-faint">主体段已到上限（{{ FLOW_PARA_MAX }} 段）。</p>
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

    <div v-show="previewOpen" id="flow-preview" ref="previewEl" class="rounded-2xl border border-line bg-ink/[0.02] p-4" aria-label="本地全文预览">
      <div class="flex flex-wrap items-baseline justify-between gap-2">
        <b class="font-display text-lg font-medium text-ink">本地全文预览</b>
        <span class="text-xs tabular-nums text-ink-faint">{{ fullCount }} 字</span>
      </div>
      <p class="mt-1 text-xs leading-6 text-ink-faint">这是本地拼装的全文，还没经过 AI。下一步可以 AI 点评或润色，也可以直接保存归档。</p>
      <p v-if="title.trim()" class="mt-3 break-words font-display text-lg font-medium text-ink">{{ title }}</p>
      <p v-if="fullText.trim()" class="mt-2 break-words whitespace-pre-wrap text-[15px] leading-8 text-ink-soft">{{ fullText }}</p>
      <p v-else class="mt-2 rounded-xl border border-dashed border-line px-3 py-6 text-center text-xs leading-5 text-ink-faint">还没写正文。先写开头或一段主体段，这里会实时拼出全文。</p>
      <div class="mt-3 flex flex-wrap gap-2">
        <button type="button" class="btn-ghost h-9" :disabled="!fullText.trim()" @click="copyText(fullText, '全文已复制')">复制全文</button>
      </div>
    </div>
    <p v-if="!previewOpen" class="rounded-2xl border border-dashed border-line px-3 py-2.5 text-center text-xs leading-5 text-ink-faint">
      全文预览已收起 · 当前 {{ fullCount }} 字
      <button type="button" class="ml-1 rounded underline" @click="togglePreview">展开</button>
    </p>
  </section>
</template>

<style scoped>
.tree-tool {
  @apply inline-flex min-h-8 items-center justify-center gap-0.5 rounded-md border border-transparent px-1.5 text-2xs text-ink-soft transition-colors hover:border-line hover:bg-sand/50 disabled:pointer-events-none disabled:opacity-40 focus-visible:outline focus-visible:outline-2 focus-visible:outline-brand;
}
</style>
