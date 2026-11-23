<script setup lang="ts">
import { ref } from 'vue'
import { ArrowUpRight, Download, MapPin, PenLine, Presentation } from 'lucide-vue-next'
import InkCanvas from '@/components/ink/InkCanvas.vue'

export interface BlackboardStep { heading: string; body: string }
export interface BlackboardPointer { page: number; quote: string }
export interface TeachingBoard { title: string; steps: BlackboardStep[]; pointers: BlackboardPointer[] }

defineProps<{ board: TeachingBoard }>()
const emit = defineEmits<{ locate: [pointer: BlackboardPointer] }>()
const ink = ref<InstanceType<typeof InkCanvas> | null>(null)
const exportMessage = ref('')

async function exportNotes() {
  try {
    const blob = await ink.value!.exportPng(1.4)
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = '课件黑板手写.png'
    anchor.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
    exportMessage.value = '已下载手写黑板 PNG，未上传到个人空间'
  } catch (cause) {
    exportMessage.value = cause instanceof Error ? cause.message : '手写图片导出失败'
  }
}
</script>

<template>
  <section class="overflow-hidden rounded-2xl border border-ink bg-ink text-paper shadow-card" aria-labelledby="blackboard-title" data-od-id="teaching-blackboard">
    <header class="flex flex-wrap items-center justify-between gap-3 border-b border-paper/20 px-4 py-3 sm:px-6">
      <div class="flex items-center gap-2"><Presentation class="size-5 text-paper/80" aria-hidden="true" /><h2 id="blackboard-title" class="font-display text-xl font-medium leading-[1.4]">课堂黑板</h2></div>
      <span class="text-xs tracking-[0.02em] text-paper/70">跟着指示回到课件原文</span>
    </header>
    <div class="grid gap-6 px-4 py-5 sm:px-6 lg:grid-cols-[minmax(0,1fr)_16rem]">
      <div>
        <h3 class="font-display text-2xl font-medium leading-[1.4] text-paper">{{ board.title }}</h3>
        <ol class="mt-5 space-y-5">
          <li v-for="(step, index) in board.steps" :key="`${index}-${step.heading}`" class="grid grid-cols-[2rem_minmax(0,1fr)] gap-3">
            <span class="grid size-8 place-items-center rounded-full border border-paper/30 font-display text-lg">{{ index + 1 }}</span>
            <div><h4 class="font-display text-lg font-medium leading-[1.5] text-paper">{{ step.heading }}</h4><p class="mt-1 whitespace-pre-wrap text-sm leading-7 text-paper/80">{{ step.body }}</p></div>
          </li>
        </ol>
      </div>
      <aside class="border-t border-paper/20 pt-4 lg:border-l lg:border-t-0 lg:pl-5 lg:pt-0" aria-label="课件位置指示">
        <p class="flex items-center gap-2 text-xs font-medium tracking-[0.02em] text-paper/75"><MapPin class="size-4" aria-hidden="true" />指示课件</p>
        <div class="mt-3 space-y-2">
          <button v-for="pointer in board.pointers" :key="`${pointer.page}-${pointer.quote}`" type="button" class="group min-h-14 w-full rounded-lg border border-paper/20 px-3 py-2 text-left transition-colors hover:bg-paper/10 focus-visible:outline focus-visible:outline-2 focus-visible:outline-paper" @click="emit('locate', pointer)">
            <span class="flex items-center justify-between gap-2 text-xs font-medium text-paper">第 {{ pointer.page }} 页<ArrowUpRight class="size-3.5 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5" aria-hidden="true" /></span>
            <span class="mt-1 line-clamp-2 text-xs leading-5 text-paper/70">“{{ pointer.quote }}”</span>
          </button>
        </div>
      </aside>
    </div>
    <details class="border-t border-paper/20 bg-paper p-3 text-ink sm:p-4" open>
      <summary class="flex min-h-11 cursor-pointer items-center gap-2 text-sm font-medium"><PenLine class="size-4 text-brand" aria-hidden="true" />手写黑板 <span class="font-normal text-ink-faint">与数学解答共用笔记组件</span></summary>
      <div class="mt-3 flex flex-wrap items-center justify-between gap-2"><p class="text-xs leading-6 text-ink-soft">可用压感笔、图形和二维 / 极坐标系继续推导。</p><button type="button" class="btn-ghost min-h-10" @click="exportNotes"><Download class="size-4" aria-hidden="true" />下载手写 PNG</button></div>
      <InkCanvas ref="ink" class="mt-2" :document-width="1100" :document-height="650" label="课件课堂手写黑板" />
      <p v-if="exportMessage" class="mt-2 text-xs text-ink-soft" role="status">{{ exportMessage }}</p>
    </details>
  </section>
</template>
