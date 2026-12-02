<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import { X, ChevronLeft } from '@lucide/vue'
import { chineseWorkspaceNav, type NavGroup, type NavItem } from './chineseWorkspaceNav'

const props = defineProps<{
  open: boolean
}>()

const emit = defineEmits<{
  close: []
}>()

const router = useRouter()

const overlayRef = ref<HTMLElement>()
const panelRef = ref<HTMLElement>()
const closeButtonRef = ref<HTMLButtonElement>()
const returnFocusTarget = ref<HTMLElement | null>(null)

const levelStack = ref<Array<{ type: 'group' | 'item'; id: string; label: string }>>([])
const wipingOut = ref(false)
const changedLevel = ref(false)
const animationTimers = ref<number[]>([])
const particles = new Set<HTMLElement>()
const isAnimating = ref(false)
const levelKey = computed(() => levelStack.value.map(({ type, id }) => `${type}:${id}`).join('/'))

const currentNav = computed<{ type: 'groups' | 'items'; data: NavGroup[] | NavItem[] }>(() => {
  if (levelStack.value.length === 0) {
    return { type: 'groups', data: chineseWorkspaceNav }
  }

  const current = levelStack.value[levelStack.value.length - 1]

  if (current.type === 'group') {
    const group = chineseWorkspaceNav.find(g => g.id === current.id)
    if (group) {
      return { type: 'items', data: group.items }
    }
  }

  if (current.type === 'item') {
    for (const group of chineseWorkspaceNav) {
      for (const item of group.items) {
        if (item.id === current.id && item.children) {
          return { type: 'items', data: item.children }
        }
      }
    }
  }

  return { type: 'groups', data: chineseWorkspaceNav }
})

const currentTitle = computed(() => {
  if (levelStack.value.length === 0) return '导航菜单'
  const current = levelStack.value[levelStack.value.length - 1]
  return current.label
})

function createParticles(element: HTMLElement) {
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches || !element.getClientRects().length) return
  const rect = element.getBoundingClientRect()
  const particleCount = 8

  for (let i = 0; i < particleCount; i++) {
    const particle = document.createElement('div')
    particle.className = 'chinese-particle'
    particle.style.left = `${rect.left + Math.random() * rect.width}px`
    particle.style.top = `${rect.top + Math.random() * rect.height}px`
    particle.style.setProperty('--tx', `${(Math.random() - 0.5) * 60}px`)
    particle.style.setProperty('--ty', `${-20 - Math.random() * 40}px`)
    document.body.appendChild(particle)
    particles.add(particle)

    const timer = window.setTimeout(() => {
      particle.remove()
      particles.delete(particle)
    }, 800)
    animationTimers.value.push(timer)
  }
}

function changeLevel(update: () => void, focusBack = false) {
  if (isAnimating.value) return
  isAnimating.value = true
  wipingOut.value = true
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  const finish = () => {
    update()
    changedLevel.value = true
    wipingOut.value = false
    isAnimating.value = false
    void nextTick(() => {
      if (!props.open) return
      panelRef.value?.scrollTo({ top: 0 })
      const target = panelRef.value?.querySelector<HTMLButtonElement>(focusBack ? '.chinese-nav-level-back' : '.chinese-nav-item')
      const focusTarget = target ?? closeButtonRef.value
      focusTarget?.focus({ preventScroll: true })
    })
  }
  if (reduced) {
    finish()
    return
  }
  panelRef.value?.querySelectorAll<HTMLElement>('.chinese-nav-group').forEach(createParticles)
  animationTimers.value.push(window.setTimeout(finish, 250))
}

function drillIntoGroup(group: NavGroup) {
  const { id, label } = group
  if (id) changeLevel(() => levelStack.value.push({ type: 'group', id, label }))
}

function drillIntoItem(item: NavItem) {
  changeLevel(() => levelStack.value.push({ type: 'item', id: item.id, label: item.label }))
}

function navigateToItem(path: string, query?: Record<string, string>) {
  if (isAnimating.value) return
  router.push({ path, query: query ?? {} })
  emit('close')
}

function goBack() {
  if (levelStack.value.length) changeLevel(() => levelStack.value.pop(), true)
}

function close() {
  emit('close')
}

function clearTimers() {
  animationTimers.value.forEach(timer => clearTimeout(timer))
  animationTimers.value = []
  particles.forEach(particle => particle.remove())
  particles.clear()
}

function handleKeydown(event: KeyboardEvent) {
  if (!props.open) return

  if (event.key === 'Escape') {
    event.preventDefault()
      if (levelStack.value.length > 0 && !isAnimating.value) {
      goBack()
    } else {
      close()
    }
  }

  if (event.key === 'Tab') {
    const focusableElements = Array.from(panelRef.value?.querySelectorAll<HTMLElement>('button:not([disabled])') ?? [])
      .filter(element => element.getClientRects().length > 0)

    if (!focusableElements || focusableElements.length === 0) return

    const firstElement = focusableElements[0]
    const lastElement = focusableElements[focusableElements.length - 1]

    if (!panelRef.value?.contains(document.activeElement)) {
      event.preventDefault()
      firstElement.focus()
      return
    }

    if (event.shiftKey) {
      if (document.activeElement === firstElement) {
        event.preventDefault()
        lastElement.focus()
      }
    } else {
      if (document.activeElement === lastElement) {
        event.preventDefault()
        firstElement.focus()
      }
    }
  }
}

function handleOverlayClick(event: MouseEvent) {
  if (event.target === overlayRef.value) {
    close()
  }
}

watch(() => props.open, (isOpen) => {
  if (isOpen) {
    returnFocusTarget.value = document.activeElement as HTMLElement

    clearTimers()
    levelStack.value = []
    wipingOut.value = false
    changedLevel.value = false
    isAnimating.value = false
    void nextTick(() => {
      if (props.open) closeButtonRef.value?.focus({ preventScroll: true })
    })
  } else {
    clearTimers()
    isAnimating.value = false
    if (returnFocusTarget.value) {
      returnFocusTarget.value.focus()
      returnFocusTarget.value = null
    }
  }
})

onMounted(() => {
  document.addEventListener('keydown', handleKeydown)
})

onUnmounted(() => {
  document.removeEventListener('keydown', handleKeydown)
  clearTimers()
})
</script>

<template>
  <Teleport to="body">
    <Transition name="fade">
      <div
        v-if="open"
        ref="overlayRef"
        class="chinese-nav-overlay"
        @click="handleOverlayClick"
      />
    </Transition>

    <Transition name="chinese-nav-curtain">
    <aside
      v-if="open"
      ref="panelRef"
      class="chinese-nav-panel"
      role="dialog"
      aria-modal="true"
      aria-labelledby="chinese-nav-title"
    >
      <div class="chinese-nav-bamboo" aria-hidden="true" />

      <div class="chinese-curtain-edge" aria-hidden="true" />

      <header class="chinese-nav-header">
        <button
          v-if="levelStack.length > 0"
          type="button"
          class="chinese-shell-back chinese-nav-level-back"
          aria-label="返回上一级"
          @click="goBack"
        >
          <ChevronLeft :size="20" />
        </button>

        <h2 id="chinese-nav-title" :key="levelKey" class="chinese-nav-title">
          {{ currentTitle }}
        </h2>

        <button
          ref="closeButtonRef"
          type="button"
          class="chinese-shell-back ml-auto"
          aria-label="关闭导航"
          @click="close"
        >
          <X :size="20" />
        </button>
      </header>

      <nav :key="levelKey" class="chinese-nav-content" aria-label="主导航" :inert="wipingOut">
        <div class="chinese-nav-level" :class="{ 'chinese-nav-level--reveal': changedLevel, 'chinese-nav-wipe-out': wipingOut }">
          <div class="chinese-curtain-edge" aria-hidden="true" />
          <template v-if="currentNav.type === 'groups'">
            <div
              v-for="(group, index) in (currentNav.data as NavGroup[])"
              :key="`group-${group.id || index}`"
              :style="{ '--nav-index': index }"
              class="chinese-nav-group"
            >
              <button
                type="button"
                class="chinese-nav-item w-full text-left"
                @click="drillIntoGroup(group)"
              >
                <div class="chinese-nav-item-content">
                  <div class="chinese-nav-item-label font-semibold">{{ group.label }}</div>
                </div>
                <ChevronLeft :size="16" class="chinese-nav-item-icon -rotate-180" />
              </button>
            </div>
          </template>

          <template v-else>
            <div
              v-for="(item, index) in (currentNav.data as NavItem[])"
              :key="`item-${item.id}`"
              :style="{ '--nav-index': index }"
              class="chinese-nav-group"
            >
              <button
                v-if="item.children && item.children.length > 0"
                type="button"
                class="chinese-nav-item w-full text-left"
                @click="drillIntoItem(item)"
              >
                <component :is="item.icon" class="chinese-nav-item-icon" :size="20" />
                <div class="chinese-nav-item-content">
                  <div class="chinese-nav-item-label">{{ item.label }}</div>
                  <div class="chinese-nav-item-desc">{{ item.desc }}</div>
                </div>
                <ChevronLeft :size="16" class="chinese-nav-item-icon -rotate-180" />
              </button>

              <button
                v-else
                type="button"
                class="chinese-nav-item w-full text-left"
                @click="navigateToItem(item.path, item.query)"
              >
                <component :is="item.icon" class="chinese-nav-item-icon" :size="20" />
                <div class="chinese-nav-item-content">
                  <div class="chinese-nav-item-label">{{ item.label }}</div>
                  <div class="chinese-nav-item-desc">{{ item.desc }}</div>
                </div>
              </button>
            </div>
          </template>
        </div>
      </nav>
    </aside>
    </Transition>
  </Teleport>
</template>
