<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { Plus, X } from '@lucide/vue'
import { useCoachStore } from '@/stores/coach'
import CoachPanel from './CoachPanel.vue'
import { demoMode } from './context'

withDefaults(
  defineProps<{
    chinese?: boolean
  }>(),
  { chinese: false },
)

const store = useCoachStore()
const route = useRoute()
const panelRef = ref<HTMLElement | null>(null)
const closeBtnRef = ref<HTMLButtonElement | null>(null)
const panelInstance = ref<{ newConversation: () => Promise<void> } | null>(null)

let restoreEl: HTMLElement | null = null
let viewportHandler: (() => void) | null = null
let docKeydownBound = false
let bodyLocked = false
let prevBodyOverflow = ''

const FOCUSABLE =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), summary, [tabindex]:not([tabindex="-1"])'

function close() {
  store.closeDrawer()
}

function lockBody() {
  if (bodyLocked) return
  bodyLocked = true
  prevBodyOverflow = document.body.style.overflow
  document.body.style.overflow = 'hidden'
}

function unlockBody() {
  if (!bodyLocked) return
  document.body.style.overflow = prevBodyOverflow
  prevBodyOverflow = ''
  bodyLocked = false
}

function bindDocKeydown() {
  if (docKeydownBound) return
  docKeydownBound = true
  document.addEventListener('keydown', onDocKeydown)
}

function unbindDocKeydown() {
  if (!docKeydownBound) return
  docKeydownBound = false
  document.removeEventListener('keydown', onDocKeydown)
}

function applyViewport() {
  const el = panelRef.value
  if (!el) return
  const vp = window.visualViewport
  if (!vp || window.innerWidth >= 768) {
    el.style.top = ''
    el.style.height = ''
    return
  }
  el.style.top = `${vp.offsetTop}px`
  el.style.height = `${vp.height}px`
}

function bindViewport() {
  const vp = window.visualViewport
  if (!vp) return
  viewportHandler = applyViewport
  vp.addEventListener('resize', viewportHandler)
  vp.addEventListener('scroll', viewportHandler)
  applyViewport()
}

function unbindViewport() {
  const vp = window.visualViewport
  if (vp && viewportHandler) {
    vp.removeEventListener('resize', viewportHandler)
    vp.removeEventListener('scroll', viewportHandler)
  }
  viewportHandler = null
  if (panelRef.value) {
    panelRef.value.style.top = ''
    panelRef.value.style.height = ''
  }
}

function onDocKeydown(e: KeyboardEvent) {
  if (e.defaultPrevented) return
  if (e.key === 'Escape') {
    e.preventDefault()
    close()
    return
  }
  if (e.key !== 'Tab') return
  const panel = panelRef.value
  if (!panel) return
  const focusables = Array.from(panel.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((el) => el.getClientRects().length > 0)
  if (!focusables.length) return
  const first = focusables[0]
  const last = focusables[focusables.length - 1]
  const current = document.activeElement
  if (!panel.contains(current)) {
    e.preventDefault()
    first.focus()
  } else if (e.shiftKey && current === first) {
    e.preventDefault()
    last.focus()
  } else if (!e.shiftKey && current === last) {
    e.preventDefault()
    first.focus()
  }
}

watch(
  () => store.drawerOpen,
  async (open) => {
    if (open) {
      restoreEl = (document.activeElement as HTMLElement | null) ?? null
      bindDocKeydown()
      lockBody()
      await nextTick()
      if (store.drawerOpen) {
        bindViewport()
        if (!panelRef.value?.contains(document.activeElement)) closeBtnRef.value?.focus()
      }
    } else {
      unbindDocKeydown()
      unbindViewport()
      unlockBody()
      restoreEl?.focus?.()
      restoreEl = null
    }
  },
  { immediate: true },
)

watch(
  () => route.fullPath,
  () => {
    if (store.drawerOpen) close()
  },
)

onBeforeUnmount(() => {
  unbindDocKeydown()
  unbindViewport()
  unlockBody()
})
</script>

<template>
  <Teleport to="body">
    <Transition name="coach-drawer">
      <div v-if="store.drawerOpen" class="fixed inset-0 z-50">
        <section
          id="coach-drawer-dialog"
          ref="panelRef"
          role="dialog"
          aria-modal="true"
          :aria-label="chinese ? '中文 AI 辅导' : 'AI 学习教练'"
          class="absolute inset-0 flex flex-col overflow-hidden bg-paper"
        >
          <header class="flex items-center gap-2.5 border-b border-line px-4 py-2 md:px-8">
            <div class="min-w-0 flex-1">
              <h2 class="font-display text-lg font-medium leading-[1.4] text-ink">{{ chinese ? '中文 AI 辅导' : 'AI 学习教练' }}</h2>
              <p v-if="demoMode" class="text-2xs text-ink-faint">演示模式 · 回复为本地模拟</p>
            </div>
            <button
              class="grid h-11 w-11 place-items-center rounded-lg text-ink-soft transition-colors hover:bg-ink/[0.04] hover:text-ink"
              aria-label="新建会话"
              @click="panelInstance?.newConversation()"
            >
              <Plus class="h-5 w-5" />
            </button>
            <button
              ref="closeBtnRef"
              class="grid h-11 w-11 place-items-center rounded-lg text-ink-soft transition-colors hover:bg-ink/[0.04] hover:text-ink"
              aria-label="关闭教练面板"
              @click="close"
            >
              <X class="h-5 w-5" />
            </button>
          </header>

          <div class="min-h-0 flex-1 px-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-3 md:px-8">
            <CoachPanel v-if="store.drawerOpen" ref="panelInstance" variant="drawer" wide :chinese="chinese" />
          </div>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.coach-drawer-enter-active,
.coach-drawer-leave-active {
  transition: opacity var(--dur-base) var(--ease-soft);
}
.coach-drawer-enter-active section,
.coach-drawer-leave-active section {
  transition: transform var(--dur-base) var(--ease-soft), opacity var(--dur-base) var(--ease-soft);
}
.coach-drawer-enter-from,
.coach-drawer-leave-to {
  opacity: 0;
}
.coach-drawer-enter-from section,
.coach-drawer-leave-to section {
  opacity: 0;
  transform: scale(0.99);
}
</style>
