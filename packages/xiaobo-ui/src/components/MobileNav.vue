<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, shallowRef, useId, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { subjectBg, subjectSoft, subjectText } from '../lib/subject'
import type { MobileNavItem, NavGroup } from '../lib/nav'

const props = defineProps<{ items: MobileNavItem[]; groups?: NavGroup[]; suspended?: boolean }>()
const emit = defineEmits<{ 'expanded-change': [expanded: boolean] }>()

const route = useRoute()
const navId = useId()
const openedTo = ref<string | null>(null)
const pending = shallowRef<{ path: string } | null>(null)
let trigger: HTMLButtonElement | null = null

const entries = computed(() => props.items.map((item) => {
  const group = props.groups?.find((group) => group.key === item.key && group.items.length > 1
    && group.items.some((link) => link.to === item.to))

  const path = pending.value?.path ?? route.path
  const active = group ? group.items.some((link) => isActive(link.to, path)) : isActive(item.to, path)
  return { item, group, active }
}))

function isActive(to: string, path = route.path) {
  return path === to || (to !== '/' && path.startsWith(`${to}/`))
}

function close(restoreFocus = false) {
  if (!openedTo.value) return
  openedTo.value = null
  if (restoreFocus) trigger?.focus({ preventScroll: true })
  trigger = null
  emit('expanded-change', false)
}

function toggle(to: string, event: MouseEvent) {
  if (openedTo.value === to) {
    close(true)
    return
  }
  trigger = event.currentTarget as HTMLButtonElement
  trigger.focus({ preventScroll: true })
  openedTo.value = to
  emit('expanded-change', true)
}

function onFocusOut(to: string, event: FocusEvent) {
  const entry = event.currentTarget as HTMLElement
  if (openedTo.value === to && event.relatedTarget instanceof Node && !entry.contains(event.relatedTarget)) close()
}

function onOutsideClick(event: MouseEvent) {
  if (trigger?.parentElement && !event.composedPath().includes(trigger.parentElement)) close()
}

function onEscape(to: string, event: KeyboardEvent) {
  if (openedTo.value !== to) return
  event.preventDefault()
  event.stopPropagation()
  close(true)
}

async function onLinkClick(event: MouseEvent, path: string, navigate: (event: MouseEvent) => Promise<unknown>) {
  if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
  close(true)
  const selection = { path }
  pending.value = selection
  try {
    await navigate(event)
  } finally {
    if (pending.value === selection) pending.value = null
  }
}

let desktop: MediaQueryList | undefined
function onBreakpointChange(event: MediaQueryListEvent) {
  if (event.matches) close()
}

watch(() => route.fullPath, () => close(trigger?.parentElement?.contains(document.activeElement)))
watch(() => props.suspended, (suspended) => { if (suspended) close() })

onMounted(() => {
  document.addEventListener('click', onOutsideClick, true)
  desktop = window.matchMedia('(min-width: 768px)')
  desktop.addEventListener('change', onBreakpointChange)
})

onUnmounted(() => {
  document.removeEventListener('click', onOutsideClick, true)
  desktop?.removeEventListener('change', onBreakpointChange)
})
</script>

<template>
  <nav class="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-surface md:hidden" aria-label="主导航" :inert="suspended || undefined">
    <div class="grid grid-cols-5 pb-[env(safe-area-inset-bottom)]">
      <div
        v-for="({ item, group, active }, index) in entries"
        :key="item.to"
        class="min-w-0"
        @focusout="onFocusOut(item.to, $event)"
        @keydown.esc="onEscape(item.to, $event)"
      >
        <RouterLink v-slot="{ href, route: target, navigate }" :to="item.to" custom>
          <component
            :is="group ? 'button' : 'a'"
            v-bind="group
              ? { type: 'button', 'aria-expanded': openedTo === item.to, 'aria-controls': `${navId}-${index}` }
              : { href, 'aria-current': isActive(item.to) ? 'page' : undefined }"
            class="relative flex min-h-[64px] w-full flex-col items-center justify-center gap-1 text-[13px] focus-visible:outline-offset-[-3px]"
            :class="openedTo === item.to ? [subjectSoft[item.key], subjectText[item.key], 'font-medium']
              : active ? [subjectText[item.key], 'font-medium'] : 'text-ink-faint'"
            @click="group ? toggle(item.to, $event) : onLinkClick($event, target.path, navigate)"
          >
            <span v-if="active" class="absolute top-0 h-0.5 w-7 rounded-full" :class="subjectBg[item.key]" aria-hidden="true" />
            <component :is="item.icon" class="h-5 w-5" :stroke-width="1.7" aria-hidden="true" />
            <span class="flex items-center gap-0.5">
              {{ item.title }}
              <svg v-if="group" class="h-3 w-3 motion-safe:transition-transform" :class="openedTo === item.to ? 'rotate-180' : ''" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="m4.5 9.5 3.5-3.5 3.5 3.5" />
              </svg>
            </span>
          </component>
        </RouterLink>

        <Transition name="fade-slide">
          <section
            v-if="group"
            v-show="openedTo === item.to"
            :id="`${navId}-${index}`"
            :aria-labelledby="`${navId}-${index}-title`"
            class="absolute inset-x-3 bottom-full mb-2 flex max-h-[min(50dvh,18rem)] flex-col rounded-2xl border border-line bg-surface p-2 shadow-pop"
          >
            <div class="flex shrink-0 items-center justify-between px-2">
              <h2 :id="`${navId}-${index}-title`" class="font-display text-base font-medium text-ink">{{ group.label }}功能</h2>
              <button type="button" class="grid h-11 w-11 place-items-center rounded-lg text-ink-soft hover:bg-sand/60" :aria-label="`收起${group.label}功能`" @click="close(true)">
                <svg class="h-4 w-4" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true">
                  <path d="m4 4 8 8m0-8-8 8" />
                </svg>
              </button>
            </div>
            <ul class="grid min-h-0 grid-cols-2 gap-1 overflow-y-auto overscroll-contain p-1">
              <li v-for="link in group.items" :key="link.to" class="min-w-0">
                <RouterLink v-slot="{ href, route: target, navigate }" :to="link.to" custom>
                  <a
                    :href="href"
                    :aria-current="isActive(link.to) ? 'page' : undefined"
                    class="flex h-full min-h-12 items-center gap-2 rounded-lg px-2 py-2 text-sm leading-snug transition-colors focus-visible:outline-offset-[-2px]"
                    :class="isActive(link.to, pending?.path) ? [subjectSoft[item.key], subjectText[item.key], 'font-medium'] : 'bg-paper text-ink-soft hover:bg-sand/60 hover:text-ink'"
                    @click="onLinkClick($event, target.path, navigate)"
                  >
                    <component :is="link.icon" class="h-[18px] w-[18px] shrink-0" :class="subjectText[item.key]" :stroke-width="1.7" aria-hidden="true" />
                    <span>{{ link.title }}</span>
                  </a>
                </RouterLink>
              </li>
            </ul>
          </section>
        </Transition>
      </div>
    </div>
  </nav>
</template>
