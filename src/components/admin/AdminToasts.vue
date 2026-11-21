<script setup lang="ts">
import type { Component } from 'vue'
import { Check, Info, TriangleAlert, X } from 'lucide-vue-next'
import { dismissToast, useToasts, type ToastTone } from './toast'

const toasts = useToasts()

const icons: Record<ToastTone, Component> = {
  success: Check,
  error: TriangleAlert,
  neutral: Info,
}

const iconCls: Record<ToastTone, string> = {
  success: 'text-success',
  error: 'text-danger',
  neutral: 'text-ink-soft',
}
</script>

<template>
  <Teleport to="body">
    <div
      class="pointer-events-none fixed inset-x-0 bottom-24 z-[60] flex flex-col items-center gap-2 px-4 md:bottom-6"
      aria-live="polite"
    >
      <TransitionGroup name="adm-toast">
        <div
          v-for="t in toasts.items"
          :key="t.id"
          class="card pointer-events-auto flex min-h-11 items-center gap-2.5 px-4 py-2.5 shadow-pop"
          role="status"
        >
          <component :is="icons[t.tone]" class="h-4 w-4 shrink-0" :class="iconCls[t.tone]" aria-hidden="true" />
          <p class="text-sm text-ink">{{ t.message }}</p>
          <button
            class="ml-1 grid h-11 w-11 shrink-0 place-items-center rounded-lg text-ink-faint transition-colors hover:bg-ink/[0.06] hover:text-ink"
            aria-label="关闭提示"
            @click="dismissToast(t.id)"
          >
            <X class="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>
      </TransitionGroup>
    </div>
  </Teleport>
</template>

<style>
.adm-toast-enter-active,
.adm-toast-leave-active {
  transition: opacity var(--dur-base) var(--ease-out), transform var(--dur-base) var(--ease-out);
}

.adm-toast-enter-from {
  opacity: 0;
  transform: translateY(8px);
}

.adm-toast-leave-to {
  opacity: 0;
}
</style>
