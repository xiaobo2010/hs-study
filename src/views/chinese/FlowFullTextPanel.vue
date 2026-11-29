<script setup lang="ts">
import { computed } from 'vue'
import { Copy, PenLine } from '@lucide/vue'
import { count } from './wenshuEngine'
import { copyText } from './wenshuStore'
import { flowFullText, flowParaBody, flowTransitionBlockers } from './compositionFlow'
import type { WenshuFlowDoc } from './wenshuTypes'

const props = withDefaults(defineProps<{ doc: WenshuFlowDoc; disabled?: boolean }>(), { disabled: false })
const emit = defineEmits<{ edit: [] }>()

const text = computed(() => flowFullText(props.doc))
const words = computed(() => count(text.value))
const blockers = computed(() => flowTransitionBlockers(props.doc))
const bodyParas = computed(() => props.doc.paras.map((para, index) => ({
  id: para.id,
  index: index + 1,
  body: flowParaBody(para),
})).filter((para) => para.body.trim()))
</script>

<template>
  <section class="card paper-workspace min-w-0 space-y-4 p-4 sm:p-6" aria-label="四、全文预览">
    <div class="flex flex-wrap items-baseline justify-between gap-2 border-b border-line pb-3">
      <div>
        <h2 class="font-display text-xl font-medium text-ink">四、全文预览</h2>
        <p class="mt-1 text-xs leading-6 text-ink-faint">按归档顺序通读一遍；确认无误再进点评归档。</p>
      </div>
      <span class="text-xs tabular-nums text-ink-faint">全文 {{ words }} 字</span>
    </div>

    <div class="flex flex-wrap items-center gap-2">
      <button type="button" class="btn-ghost h-9" :disabled="!text.trim()" @click="copyText(text, '全文已复制')">
        <Copy class="h-4 w-4" aria-hidden="true" />复制全文
      </button>
      <button type="button" class="btn-ghost h-9" :disabled="disabled" @click="emit('edit')">
        <PenLine class="h-4 w-4" aria-hidden="true" />回写作修改
      </button>
    </div>

    <p v-if="blockers.length" class="rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger" role="alert">
      过渡段 {{ blockers.join('、') }} 的「过渡句」还没写（必填），这里只能预览；补完才能评析归档。
    </p>

    <article class="min-w-0 rounded-2xl border border-line bg-ink/[0.02] p-4 sm:p-5" aria-label="归档预览">
      <p v-if="doc.title.trim()" class="break-words text-center font-display text-xl font-medium leading-8 text-ink">{{ doc.title }}</p>
      <p v-else class="text-center text-xs leading-6 text-ink-faint">还没写标题；归档时会记为「未命名习作」。</p>

      <div v-if="text.trim()" class="mt-4 space-y-3">
        <p v-if="doc.intro.trim()" class="break-words whitespace-pre-wrap text-[15px] leading-8 text-ink-soft">
          <span class="mr-1 text-2xs text-ink-faint">开头</span>{{ doc.intro }}
        </p>
        <p
          v-for="para in bodyParas"
          :key="para.id"
          class="break-words whitespace-pre-wrap text-[15px] leading-8 text-ink-soft"
        >
          <span class="mr-1 text-2xs text-ink-faint">主体段 {{ para.index }}</span>{{ para.body }}
        </p>
        <p v-if="doc.outro.trim()" class="break-words whitespace-pre-wrap text-[15px] leading-8 text-ink-soft">
          <span class="mr-1 text-2xs text-ink-faint">结尾</span>{{ doc.outro }}
        </p>
      </div>
      <p v-else class="mt-4 rounded-xl border border-dashed border-line px-3 py-8 text-center text-xs leading-5 text-ink-faint">
        还没有正文。先回写作步写开头或主体段，再来全文预览。
      </p>
    </article>

    <p v-if="doc.claim.trim()" class="break-words text-xs leading-6 text-ink-faint">立意：{{ doc.claim }}</p>
  </section>
</template>
