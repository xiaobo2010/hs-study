<script setup lang="ts">
import { ref, watch } from 'vue'
import { Check, FileText, FolderOpen, LoaderCircle, Plus, RefreshCw, X } from 'lucide-vue-next'
import { SegmentedTabs } from 'xiaobo-ui'
import type { TabItem } from 'xiaobo-ui'
import { useCoachStore } from '@/stores/coach'
import { micSupported } from '@/lib/voice'
import {
  COACH_MAX_REFS,
  coachControls,
  coachFileAccept,
  isRefSelected,
  refCount,
  searchCoachFiles,
  searchCoachMemories,
  toggleRef,
  uploadCoachFile,
  type CoachSourceRef,
} from './coachControls'

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{ 'update:open': [open: boolean] }>()

const store = useCoachStore()
const tabs: TabItem[] = [
  { key: 'files', title: '资料库文件', icon: FolderOpen },
  { key: 'memories', title: '我的记忆', icon: FileText },
]
const tab = ref('files')
const fileInput = ref<HTMLInputElement | null>(null)
const fileQuery = ref('')
const memoryQuery = ref('')

function close() {
  emit('update:open', false)
}

watch(
  () => props.open,
  (open) => {
    if (!open) return
    if (tab.value === 'files') void searchCoachFiles(fileQuery.value)
    else void searchCoachMemories(memoryQuery.value)
  },
)

watch(tab, (value) => {
  if (value === 'files') void searchCoachFiles(fileQuery.value)
  else void searchCoachMemories(memoryQuery.value)
})

function pick(ref: CoachSourceRef) {
  if (!isRefSelected(ref.id) && refCount.value >= COACH_MAX_REFS) return
  toggleRef(ref)
}

function onUploadChange(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (file) void uploadCoachFile(file)
}

function kindLabel(kind: string): string {
  if (kind === 'courseware') return '课件'
  if (kind === 'asset') return '图片'
  if (kind === 'memory') return '记忆'
  return kind
}
</script>

<template>
  <section
    v-if="open"
    class="absolute bottom-full right-0 z-20 mb-2 flex max-h-[min(26rem,60dvh)] w-[min(28rem,calc(100vw-2rem))] flex-col overflow-hidden rounded-2xl border border-line bg-surface shadow-pop"
    aria-label="资料与记忆"
  >
    <header class="flex shrink-0 items-center justify-between gap-3 border-b border-line px-4 py-3">
      <div class="min-w-0">
        <h2 class="font-display text-base font-medium text-ink">资料与记忆</h2>
        <p class="mt-0.5 text-2xs leading-5 text-ink-faint">已选 {{ refCount }} / {{ COACH_MAX_REFS }} 项，随下一条消息一起给教练</p>
      </div>
      <button type="button" class="btn-ghost h-9 w-9 shrink-0 p-0" aria-label="关闭资料与记忆" @click="close">
        <X class="h-4 w-4" aria-hidden="true" />
      </button>
    </header>

    <div class="shrink-0 border-b border-line px-4 py-3">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <button
          type="button"
          role="switch"
          class="flex min-h-10 items-center gap-2 text-xs font-medium text-ink"
          :aria-checked="store.memoryEnabled"
          @click="store.setMemoryEnabled(!store.memoryEnabled)"
        >
          <span
            class="grid h-5 w-9 shrink-0 items-center rounded-full px-0.5 transition-colors"
            :class="store.memoryEnabled ? 'bg-brand' : 'bg-ink/[0.12]'"
            aria-hidden="true"
          >
            <span
              class="h-4 w-4 rounded-full bg-surface shadow-sm transition-transform"
              :class="store.memoryEnabled ? 'translate-x-4' : 'translate-x-0'"
            />
          </span>
          回复时检索我的记忆库
        </button>
        <button type="button" class="btn-soft h-8 shrink-0 px-3 text-xs" :disabled="coachControls.uploading" @click="fileInput?.click()">
          <LoaderCircle v-if="coachControls.uploading" class="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
          <Plus v-else class="h-3.5 w-3.5" aria-hidden="true" />
          {{ coachControls.uploading ? '上传中…' : '上传文件' }}
        </button>
        <input ref="fileInput" type="file" class="hidden" :accept="coachFileAccept" @change="onUploadChange">
      </div>
      <p class="mt-1.5 text-2xs leading-5 text-ink-faint">上传后存入资料库并自动引用。</p>
      <p v-if="coachControls.uploadError" class="mt-1 text-2xs leading-5 text-danger" role="alert">{{ coachControls.uploadError }}</p>
    </div>

    <div class="shrink-0 px-4 pt-3">
      <SegmentedTabs v-model="tab" :tabs="tabs" aria-label="资料来源" />
    </div>

    <div class="min-h-0 flex-1 overflow-y-auto px-4 py-3">
      <div v-if="tab === 'files'">
        <label class="sr-only" for="coach-file-search">搜索资料库文件</label>
        <div class="flex items-center gap-2">
          <input
            id="coach-file-search"
            v-model="fileQuery"
            class="input"
            type="search"
            maxlength="60"
            placeholder="搜索资料库文件名"
            @keyup.enter="searchCoachFiles(fileQuery)"
          >
          <button type="button" class="btn-ghost h-11 w-11 shrink-0 p-0" aria-label="刷新资料库列表" @click="searchCoachFiles(fileQuery)">
            <RefreshCw class="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
        <p v-if="coachControls.fileLoading" class="py-5 text-center text-xs text-ink-faint">正在读取资料库…</p>
        <div v-else-if="coachControls.fileError" class="space-y-2 py-5 text-center">
          <p class="text-xs text-danger">资料库读取失败。</p>
          <button type="button" class="btn-soft h-8 px-3 text-xs" @click="searchCoachFiles(fileQuery)">重试</button>
        </div>
        <p v-else-if="coachControls.fileResults.length === 0" class="py-5 text-center text-xs text-ink-faint">
          资料库里还没有可引用的文件，先上传一个吧。
        </p>
        <ul v-else class="mt-2 space-y-1">
          <li v-for="file in coachControls.fileResults" :key="file.id">
            <button
              type="button"
              class="flex w-full min-w-0 items-center gap-3 rounded-lg px-2.5 py-2.5 text-left transition-colors"
              :class="isRefSelected(file.id) ? 'bg-brand/[0.07]' : 'hover:bg-ink/[0.03]'"
              :aria-pressed="isRefSelected(file.id)"
              :disabled="!isRefSelected(file.id) && refCount >= COACH_MAX_REFS"
              @click="pick(file)"
            >
              <span class="min-w-0 flex-1">
                <span class="flex flex-wrap items-center gap-2">
                  <span class="min-w-0 break-words text-sm font-medium text-ink">{{ file.title }}</span>
                  <span class="chip h-7 shrink-0 bg-ink/[0.05] text-2xs text-ink-soft">{{ kindLabel(file.kind) }}</span>
                </span>
                <span class="mt-0.5 block break-words text-2xs text-ink-faint">{{ file.summary }}</span>
              </span>
              <span
                class="grid h-6 w-6 shrink-0 place-items-center rounded-full border"
                :class="isRefSelected(file.id) ? 'border-brand bg-brand text-on-accent' : 'border-line text-transparent'"
                aria-hidden="true"
              >
                <Check class="h-3.5 w-3.5" />
              </span>
            </button>
          </li>
        </ul>
      </div>

      <div v-else>
        <label class="sr-only" for="coach-memory-search">搜索我的记忆</label>
        <div class="flex items-center gap-2">
          <input
            id="coach-memory-search"
            v-model="memoryQuery"
            class="input"
            type="search"
            maxlength="60"
            placeholder="搜索记忆标题或摘要"
            @keyup.enter="searchCoachMemories(memoryQuery)"
          >
          <button type="button" class="btn-ghost h-11 w-11 shrink-0 p-0" aria-label="刷新记忆列表" @click="searchCoachMemories(memoryQuery)">
            <RefreshCw class="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
        <p v-if="coachControls.memoryLoading" class="py-5 text-center text-xs text-ink-faint">正在读取记忆…</p>
        <div v-else-if="coachControls.memoryError" class="space-y-2 py-5 text-center">
          <p class="text-xs text-danger">记忆读取失败。</p>
          <button type="button" class="btn-soft h-8 px-3 text-xs" @click="searchCoachMemories(memoryQuery)">重试</button>
        </div>
        <p v-else-if="coachControls.memoryResults.length === 0" class="py-5 text-center text-xs text-ink-faint">
          还没有可引用的记忆，教练会自动把稳定的学习事实存进记忆库。
        </p>
        <ul v-else class="mt-2 space-y-1">
          <li v-for="memory in coachControls.memoryResults" :key="memory.id">
            <button
              type="button"
              class="flex w-full min-w-0 items-center gap-3 rounded-lg px-2.5 py-2.5 text-left transition-colors"
              :class="isRefSelected(memory.id) ? 'bg-brand/[0.07]' : 'hover:bg-ink/[0.03]'"
              :aria-pressed="isRefSelected(memory.id)"
              :disabled="!isRefSelected(memory.id) && refCount >= COACH_MAX_REFS"
              @click="pick(memory)"
            >
              <span class="min-w-0 flex-1">
                <span class="flex flex-wrap items-center gap-2">
                  <span class="min-w-0 break-words text-sm font-medium text-ink">{{ memory.title }}</span>
                  <span class="chip h-7 shrink-0 bg-brand/[0.06] text-2xs text-brand">记忆</span>
                </span>
                <span class="mt-0.5 block break-words text-2xs text-ink-faint">{{ memory.summary }}</span>
              </span>
              <span
                class="grid h-6 w-6 shrink-0 place-items-center rounded-full border"
                :class="isRefSelected(memory.id) ? 'border-brand bg-brand text-on-accent' : 'border-line text-transparent'"
                aria-hidden="true"
              >
                <Check class="h-3.5 w-3.5" />
              </span>
            </button>
          </li>
        </ul>
      </div>
    </div>

    <footer class="shrink-0 border-t border-line px-4 py-2.5">
      <p class="text-2xs leading-5 text-ink-soft">课件按摘要和节选给 AI 看；图片和记忆文件有大小上限，太大的引用不了，换小一点的再试。</p>
      <p v-if="store.memoryEnabled" class="text-2xs leading-5 text-ink-soft">开启记忆检索后，相关记忆会发送给 AI 服务。</p>
      <p v-if="micSupported" class="text-2xs leading-5 text-ink-soft">录音会上传到语音转写服务，结果先填入草稿。</p>
    </footer>
  </section>
</template>
