<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { Eraser, History, Plus, Trash2, X } from 'lucide-vue-next'
import { useCoachStore } from '@/stores/coach'
import CoachPanel from '@/components/coach/CoachPanel.vue'
import { convPreview, convTime, convTitle, demoMode } from '@/components/coach/context'
import type { ConversationLike } from '@/components/coach/context'

const store = useCoachStore()
const panelRef = ref<{ newConversation: () => Promise<void> } | null>(null)

const historyOpen = ref(false)
const armedDelete = ref<string | null>(null)
let armTimer: ReturnType<typeof setTimeout> | undefined
const confirmClear = ref(false)
let clearTimer: ReturnType<typeof setTimeout> | undefined

const conversations = computed(() => store.conversations as ConversationLike[])

let desktopQuery: MediaQueryList | null = null
function onDesktopChange() {
  if (desktopQuery?.matches) historyOpen.value = false
}

onMounted(() => {
  if (typeof window.matchMedia === 'function') {
    desktopQuery = window.matchMedia('(min-width: 768px)')
    desktopQuery.addEventListener('change', onDesktopChange)
    if (desktopQuery.matches) historyOpen.value = false
  }
})

onBeforeUnmount(() => {
  desktopQuery?.removeEventListener('change', onDesktopChange)
  if (armTimer) clearTimeout(armTimer)
  if (clearTimer) clearTimeout(clearTimer)
})

function newConversation() {
  historyOpen.value = false
  void panelRef.value?.newConversation()
}

function selectConversation(id: string) {
  if (store.activeId !== id) store.selectConversation(id)
  historyOpen.value = false
  disarmDelete()
}

function armDelete(id: string) {
  if (armedDelete.value === id) {
    void store.removeConversation(id)
    disarmDelete()
    return
  }
  armedDelete.value = id
  if (armTimer) clearTimeout(armTimer)
  armTimer = setTimeout(() => {
    armedDelete.value = null
  }, 2500)
}

function disarmDelete() {
  armedDelete.value = null
  if (armTimer) clearTimeout(armTimer)
}

function clearActive() {
  if (!store.activeId) return
  if (confirmClear.value) {
    void store.clearConversation(store.activeId)
    confirmClear.value = false
    if (clearTimer) clearTimeout(clearTimer)
    return
  }
  confirmClear.value = true
  if (clearTimer) clearTimeout(clearTimer)
  clearTimer = setTimeout(() => {
    confirmClear.value = false
  }, 2500)
}
</script>

<template>
  <div class="flex min-h-0 flex-1">
    <aside class="hidden w-[264px] shrink-0 flex-col md:flex md:border-r md:border-line md:pr-4">
      <div class="flex shrink-0 items-center justify-between gap-2 pb-3">
        <p class="flex items-center gap-2 text-sm font-medium text-ink">
          <History class="h-4 w-4 text-ink-faint" aria-hidden="true" />历史会话
        </p>
        <button class="btn-soft h-9 w-9 shrink-0 p-0" aria-label="新建会话" @click="newConversation">
          <Plus class="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      <div class="min-h-0 flex-1 space-y-1 overflow-y-auto pr-1">
        <p v-if="!conversations.length" class="px-2 py-6 text-center text-xs text-ink-faint">
          暂无历史会话
        </p>
        <div v-for="c in conversations" :key="c.id" class="group relative min-w-0">
          <button
            class="w-full min-w-0 rounded-lg px-3 py-2.5 pr-11 text-left transition-colors"
            :class="store.activeId === c.id ? 'bg-ink/[0.05]' : 'hover:bg-ink/[0.03]'"
            @click="selectConversation(c.id)"
          >
            <p class="truncate text-sm font-medium text-ink">{{ convTitle(c) }}</p>
            <p class="mt-0.5 truncate text-2xs text-ink-faint">{{ convPreview(c) }}</p>
            <p v-if="convTime(c)" class="mt-0.5 text-2xs text-ink-faint/80">{{ convTime(c) }}</p>
          </button>
          <button
            class="absolute right-2 top-1/2 grid h-10 w-10 -translate-y-1/2 place-items-center rounded-lg transition-colors"
            :class="
              armedDelete === c.id
                ? 'bg-danger/10 text-danger'
                : 'text-ink-faint/70 hover:text-danger lg:opacity-0 lg:group-hover:opacity-100 lg:focus-visible:opacity-100'
            "
            :aria-label="armedDelete === c.id ? '再次点击确认删除该会话' : '删除该会话'"
            @click.stop="armDelete(c.id)"
          >
            <Trash2 class="h-4 w-4" />
          </button>
        </div>
      </div>

      <div class="shrink-0 border-t border-line pt-3">
        <button
          class="btn-ghost h-10 w-full text-xs"
          :class="confirmClear ? 'border-danger/40 text-danger' : ''"
          :disabled="!store.activeId"
          @click="clearActive"
        >
          <Eraser class="h-3.5 w-3.5" />{{
            confirmClear ? '再点一次，确认清空当前会话' : '清空当前会话'
          }}
        </button>
      </div>
    </aside>

    <aside
      id="coach-history"
      class="min-w-0 md:hidden"
      :class="historyOpen ? 'fixed inset-0 z-30 flex flex-col bg-paper p-3' : 'hidden'"
    >
      <div class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-2xl border border-line bg-surface">
        <div class="flex items-center justify-between border-b border-line px-4 py-3">
          <p class="flex items-center gap-2 text-sm font-medium text-ink">
            <History class="h-4 w-4 text-ink-faint" aria-hidden="true" />历史会话
          </p>
          <div class="flex items-center gap-1">
            <button class="btn-soft h-9 px-2.5" aria-label="新建会话" @click="newConversation">
              <Plus class="h-4 w-4" />
            </button>
            <button class="btn-ghost h-9 px-2.5" aria-label="关闭历史会话" @click="historyOpen = false">
              <X class="h-4 w-4" />
            </button>
          </div>
        </div>

        <div class="min-h-0 flex-1 space-y-1 overflow-y-auto p-2">
          <p v-if="!conversations.length" class="px-2 py-4 text-center text-xs text-ink-faint">
            暂无历史会话
          </p>
          <div v-for="c in conversations" :key="c.id" class="group relative min-w-0">
            <button
              class="w-full min-w-0 rounded-lg px-2.5 py-2.5 pr-11 text-left transition-colors"
              :class="store.activeId === c.id ? 'bg-ink/[0.04]' : 'hover:bg-ink/[0.03]'"
              @click="selectConversation(c.id)"
            >
              <p class="truncate text-sm font-medium text-ink">{{ convTitle(c) }}</p>
              <p class="mt-0.5 truncate text-2xs text-ink-faint">{{ convPreview(c) }}</p>
              <p v-if="convTime(c)" class="mt-0.5 text-2xs text-ink-faint/80">{{ convTime(c) }}</p>
            </button>
            <button
              class="absolute right-2 top-1/2 grid h-10 w-10 -translate-y-1/2 place-items-center rounded-lg transition-colors"
              :class="
                armedDelete === c.id
                  ? 'bg-danger/10 text-danger'
                  : 'text-ink-faint/70 hover:text-danger'
              "
              :aria-label="armedDelete === c.id ? '再次点击确认删除该会话' : '删除该会话'"
              @click.stop="armDelete(c.id)"
            >
              <Trash2 class="h-4 w-4" />
            </button>
          </div>
        </div>

        <div class="border-t border-line p-2">
          <button
            class="btn-ghost h-10 w-full text-xs"
            :class="confirmClear ? 'border-danger/40 text-danger' : ''"
            :disabled="!store.activeId"
            @click="clearActive"
          >
            <Eraser class="h-3.5 w-3.5" />{{
              confirmClear ? '再点一次，确认清空当前会话' : '清空当前会话'
            }}
          </button>
        </div>
      </div>
    </aside>

    <section class="flex min-h-0 min-w-0 flex-1 flex-col md:pl-4">
      <header class="flex shrink-0 items-center justify-between gap-2 pb-2 md:pb-3">
        <div class="flex min-w-0 flex-wrap items-center gap-2">
          <h1 class="whitespace-nowrap font-display text-xl font-medium leading-[1.4] text-ink md:text-2xl">AI 学习教练</h1>
          <span v-if="demoMode" class="chip h-7 shrink-0 bg-ink/[0.05] text-2xs text-ink-soft" title="演示模式 · 本地模拟回复">演示模式</span>
        </div>
        <div class="flex items-center gap-1.5">
          <button
            class="btn-ghost h-11 w-11 shrink-0 p-0 md:hidden"
            aria-label="历史会话"
            :aria-expanded="historyOpen"
            aria-controls="coach-history"
            @click="historyOpen = !historyOpen"
          >
            <History class="h-4 w-4" aria-hidden="true" />
          </button>
          <button class="btn-ghost h-11 w-11 shrink-0 p-0 md:hidden" aria-label="新建会话" @click="newConversation">
            <Plus class="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      </header>

      <CoachPanel ref="panelRef" class="min-h-0 flex-1" variant="page" />
    </section>
  </div>
</template>
