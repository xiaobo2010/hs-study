<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'

const root = ref<HTMLElement | null>(null)
let prevOverflow = ''

function syncViewport() {
  const el = root.value
  if (!el) return
  const vv = window.visualViewport
  if (!vv || vv.scale !== 1 || window.innerWidth >= 768) {
    el.style.removeProperty('--coach-vh')
    el.style.removeProperty('--coach-top')
    return
  }
  el.style.setProperty('--coach-vh', `${Math.round(vv.height)}px`)
  el.style.setProperty('--coach-top', `${Math.round(vv.offsetTop)}px`)
}

onMounted(() => {
  prevOverflow = document.documentElement.style.overflow
  document.documentElement.style.overflow = 'hidden'
  syncViewport()
  window.visualViewport?.addEventListener('resize', syncViewport)
  window.visualViewport?.addEventListener('scroll', syncViewport)
})

onBeforeUnmount(() => {
  document.documentElement.style.overflow = prevOverflow
  window.visualViewport?.removeEventListener('resize', syncViewport)
  window.visualViewport?.removeEventListener('scroll', syncViewport)
})
</script>

<template>
  <div
    ref="root"
    class="shell-layout fixed inset-x-0 flex h-screen w-full flex-col overflow-hidden overscroll-none bg-paper pl-[env(safe-area-inset-left)] pr-[env(safe-area-inset-right)]"
    style="top: var(--coach-top, 0px); height: var(--coach-vh, 100dvh)"
  >
    <slot />
  </div>
</template>
