<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ArrowLeft, Eraser, History, Plus, Trash2, X } from 'lucide-vue-next'
import { useCoachStore } from '@/stores/coach'
import { useStudyStore } from '@/stores/study'
import AccountMenu from '@/components/AccountMenu.vue'
import DemoBanner from '@/components/DemoBanner.vue'
import CoachPanel from '@/components/coach/CoachPanel.vue'
import { convPreview, convTime, convTitle, demoMode } from '@/components/coach/context'
import type { ConversationLike } from '@/components/coach/context'

const store = useCoachStore()
const study = useStudyStore()
const panelRef = ref<{ newConversation: () => Promise<void> } | null>(null)

defineProps<{ badge?: string; badgeClass?: string }>()

const HISTORY_COLLAPSED_KEY = 'coach-history-collapsed'

function readHistoryCollapsed() {
  try {
    return localStorage.getItem(HISTORY_COLLAPSED_KEY) === '1'
  } catch {
    return false
  }
}

const historyCollapsed = ref(readHistoryCollapsed())

function toggleHistory() {
  historyCollapsed.value = !historyCollapsed.value
  try {
    localStorage.setItem(HISTORY_COLLAPSED_KEY, historyCollapsed.value ? '1' : '0')
  } catch {
  }
}

const historyOpen = ref(false)
const historyToggleRef = ref<HTMLElement | null>(null)
const historyPanelRef = ref<HTMLElement | null>(null)
const historyCloseRef = ref<HTMLElement | null>(null)
const armedDelete = ref<string | null>(null)
let armTimer: ReturnType<typeof setTimeout> | undefined
const confirmClear = ref(false)
let clearTimer: ReturnType<typeof setTimeout> | undefined

const conversations = computed(() => store.conversations as ConversationLike[])

const FOCUSABLE =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), summary, [tabindex]:not([tabindex="-1"])'

function onHistoryKeydown(e: KeyboardEvent) {
  if (e.defaultPrevented) return
  if (e.key === 'Escape') {
    e.preventDefault()
    historyOpen.value = false
    return
  }
  if (e.key !== 'Tab') return
  const panel = historyPanelRef.value
  if (!panel) return
  const focusables = Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
    (el) => el.getClientRects().length > 0,
  )
  if (!focusables.length) return
  const first = focusables[0]
  const last = focusables[focusables.length - 1]
  const activeEl = document.activeElement
  if (e.shiftKey) {
    if (activeEl === first || !(activeEl instanceof Node) || !panel.contains(activeEl)) {
      e.preventDefault()
      last.focus()
    }
  } else if (activeEl === last || !(activeEl instanceof Node) || !panel.contains(activeEl)) {
    e.preventDefault()
    first.focus()
  }
}

watch(historyOpen, (open) => {
  if (open) {
    document.addEventListener('keydown', onHistoryKeydown)
    void nextTick(() => historyCloseRef.value?.focus())
  } else {
    document.removeEventListener('keydown', onHistoryKeydown)
    const toggle = historyToggleRef.value
    if (toggle && toggle.getClientRects().length > 0) toggle.focus()
  }
})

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
  document.removeEventListener('keydown', onHistoryKeydown)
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
  <div class="flex min-h-0 flex-1 flex-col">
    <header
      class="flex shrink-0 items-center gap-2 border-b border-line bg-paper px-3 pb-2.5 pt-[calc(env(safe-area-inset-top)_+_0.625rem)] md:px-6 md:pb-3 md:pt-[calc(env(safe-area-inset-top)_+_0.75rem)]"
    >
      <RouterLink to="/" class="btn-ghost -ml-2 h-10 shrink-0 gap-1.5 px-2" aria-label="返回学习空间">
        <ArrowLeft class="h-4 w-4" aria-hidden="true" />
        <span class="hidden text-sm md:inline">学习空间</span>
      </RouterLink>
      <h1 class="min-w-0 truncate font-display text-lg font-medium leading-[1.4] text-ink md:text-xl">
        AI 学习教练
      </h1>
      <span
        v-if="demoMode"
        class="chip hidden h-7 shrink-0 bg-ink/[0.05] text-2xs text-ink-soft sm:inline-flex"
        title="演示模式 · 本地模拟回复"
      >演示模式</span>
      <div class="ml-auto flex shrink-0 items-center gap-1.5">
        <button
          ref="historyToggleRef"
          class="btn-ghost h-10 w-10 shrink-0 p-0 md:hidden"
          aria-label="历史会话"
          :aria-expanded="historyOpen"
          aria-controls="coach-history"
          @click="historyOpen = !historyOpen"
        >
          <History class="h-4 w-4" aria-hidden="true" />
        </button>
        <button
          class="btn-ghost hidden h-10 w-10 shrink-0 p-0 md:inline-flex"
          :aria-label="historyCollapsed ? '展开历史会话侧栏' : '折叠历史会话侧栏'"
          :aria-expanded="!historyCollapsed"
          aria-controls="coach-history-desktop"
          @click="toggleHistory"
        >
          <History class="h-4 w-4" aria-hidden="true" />
        </button>
        <button class="btn-ghost h-11 w-11 shrink-0 p-0 md:h-10 md:w-10" aria-label="新建会话" @click="newConversation">
          <Plus class="h-4 w-4" aria-hidden="true" />
        </button>
        <AccountMenu :subtitle="`连续学习 ${study.streak} 天`" :badge="badge" :badge-class="badgeClass" />
      </div>
    </header>

    <div class="flex min-h-0 flex-1 px-3 pt-2 md:px-6">
      <aside
        v-if="!historyCollapsed"
        id="coach-history-desktop"
        class="hidden w-[264px] shrink-0 flex-col md:flex md:border-r md:border-line md:pr-4"
      >
        <div class="shrink-0 pb-3">
          <p class="flex items-center gap-2 text-sm font-medium text-ink">
            <History class="h-4 w-4 text-ink-faint" aria-hidden="true" />历史会话
          </p>
        </div>

        <div class="min-h-0 flex-1 space-y-1 overflow-y-auto overscroll-contain pr-1">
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
        :class="historyOpen
          ? 'fixed inset-0 z-30 flex flex-col bg-paper px-3 pb-[calc(env(safe-area-inset-bottom)_+_0.75rem)] pt-[calc(env(safe-area-inset-top)_+_0.75rem)]'
          : 'hidden'"
      >
        <div
          v-if="historyOpen"
          ref="historyPanelRef"
          role="dialog"
          aria-modal="true"
          aria-label="历史会话"
          class="flex min-h-0 flex-1 flex-col overflow-hidden rounded-2xl border border-line bg-surface"
        >
          <div class="flex items-center justify-between border-b border-line px-4 py-3">
            <p class="flex items-center gap-2 text-sm font-medium text-ink">
              <History class="h-4 w-4 text-ink-faint" aria-hidden="true" />历史会话
            </p>
            <div class="flex items-center gap-1">
              <button class="btn-soft h-9 px-2.5" aria-label="新建会话" @click="newConversation">
                <Plus class="h-4 w-4" />
              </button>
              <button
                ref="historyCloseRef"
                class="btn-ghost h-9 px-2.5"
                aria-label="关闭历史会话"
                @click="historyOpen = false"
              >
                <X class="h-4 w-4" />
              </button>
            </div>
          </div>

          <div class="min-h-0 flex-1 space-y-1 overflow-y-auto overscroll-contain p-2">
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

      <main class="flex min-h-0 min-w-0 flex-1 flex-col md:pl-4">
        <div v-if="!demoMode" class="shrink-0">
          <DemoBanner />
        </div>
        <CoachPanel ref="panelRef" class="min-h-0 flex-1" variant="page" />
      </main>
    </div>
  </div>
</template>
