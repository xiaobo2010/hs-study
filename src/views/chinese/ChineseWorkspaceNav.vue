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
const curtainEdgeRef = ref<HTMLElement>()

const levelStack = ref<Array<{ type: 'group' | 'item'; id: string; label: string }>>([])
const visibleGroups = ref<Set<number>>(new Set())
const wipingOut = ref(false)
const showCurtainEdge = ref(false)
const animationTimers = ref<number[]>([])
const particles = new Set<HTMLElement>()
const isAnimating = ref(false)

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

function drillIntoGroup(group: NavGroup) {
  if (isAnimating.value || !group.id) return
  isAnimating.value = true

  wipingOut.value = true
  const groups = document.querySelectorAll('.chinese-nav-group')
  groups.forEach(g => createParticles(g as HTMLElement))

  const timer = window.setTimeout(() => {
    levelStack.value.push({ type: 'group', id: group.id!, label: group.label })
    visibleGroups.value.clear()
    wipingOut.value = false
    isAnimating.value = false
    nextTick(() => {
      startStaggerAnimation()
      trapFocusToFirstItem()
    })
  }, 300)

  animationTimers.value.push(timer)
}

function drillIntoItem(item: NavItem) {
  if (isAnimating.value) return
  isAnimating.value = true

  wipingOut.value = true
  const groups = document.querySelectorAll('.chinese-nav-group')
  groups.forEach(g => createParticles(g as HTMLElement))

  const timer = window.setTimeout(() => {
    levelStack.value.push({ type: 'item', id: item.id, label: item.label })
    visibleGroups.value.clear()
    wipingOut.value = false
    isAnimating.value = false
    nextTick(() => {
      startStaggerAnimation()
      trapFocusToFirstItem()
    })
  }, 300)

  animationTimers.value.push(timer)
}

function navigateToItem(path: string, query?: Record<string, string>) {
  if (isAnimating.value) return
  router.push({ path, query: query ?? {} })
  emit('close')
}

function goBack() {
  if (levelStack.value.length > 0 && !isAnimating.value) {
    isAnimating.value = true
    wipingOut.value = true

    const groups = document.querySelectorAll('.chinese-nav-group')
    groups.forEach(g => createParticles(g as HTMLElement))

    const timer = window.setTimeout(() => {
      levelStack.value.pop()
      visibleGroups.value.clear()
      wipingOut.value = false
      isAnimating.value = false
      nextTick(() => {
        startStaggerAnimation()
        closeButtonRef.value?.focus()
      })
    }, 300)

    animationTimers.value.push(timer)
  }
}

function close() {
  if (!isAnimating.value) {
    emit('close')
  }
}

function startStaggerAnimation() {
  if (!props.open) return

  const count = currentNav.value.data.length

  for (let i = 0; i < count; i++) {
    const timer = window.setTimeout(() => {
      visibleGroups.value.add(i)
    }, i * 60)
    animationTimers.value.push(timer)
  }
}

function trapFocusToFirstItem() {
  nextTick(() => {
    const firstItem = panelRef.value?.querySelector('button.chinese-nav-item') as HTMLElement
    firstItem?.focus()
  })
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
    if (levelStack.value.length > 0) {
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
    visibleGroups.value.clear()
    wipingOut.value = false
    isAnimating.value = false
    showCurtainEdge.value = true

    const edgeTimer = window.setTimeout(() => {
      showCurtainEdge.value = false
    }, 500)
    animationTimers.value.push(edgeTimer)

    const staggerTimer = window.setTimeout(() => {
      startStaggerAnimation()
    }, 250)
    animationTimers.value.push(staggerTimer)

    const focusTimer = window.setTimeout(() => {
      closeButtonRef.value?.focus()
    }, 350)
    animationTimers.value.push(focusTimer)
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

    <aside
      v-if="open"
      ref="panelRef"
      class="chinese-nav-panel chinese-nav-panel-enter"
      role="dialog"
      aria-modal="true"
      aria-labelledby="chinese-nav-title"
    >
      <div class="chinese-nav-bamboo" aria-hidden="true" />

      <div
        v-if="showCurtainEdge"
        ref="curtainEdgeRef"
        class="chinese-curtain-edge chinese-curtain-edge-animate"
        aria-hidden="true"
      />

      <header class="chinese-nav-header">
        <button
          v-if="levelStack.length > 0"
          type="button"
          class="chinese-shell-back"
          aria-label="返回上一级"
          @click="goBack"
        >
          <ChevronLeft :size="20" />
        </button>

        <h2 id="chinese-nav-title" class="chinese-nav-title">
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

      <nav class="chinese-nav-content" aria-label="主导航">
        <TransitionGroup name="fade-slide">
          <template v-if="currentNav.type === 'groups'">
            <div
              v-for="(group, index) in (currentNav.data as NavGroup[])"
              v-show="visibleGroups.has(index)"
              :key="`group-${group.id || index}`"
              class="chinese-nav-group"
              :class="{ 'chinese-nav-wipe-out': wipingOut }"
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
              v-show="visibleGroups.has(index)"
              :key="`item-${item.id}`"
              class="chinese-nav-group"
              :class="{ 'chinese-nav-wipe-out': wipingOut }"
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
        </TransitionGroup>
      </nav>
    </aside>
  </Teleport>
</template>
