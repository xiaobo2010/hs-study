<script setup lang="ts">
import { toRef } from 'vue'
import { X } from 'lucide-vue-next'
import { useOverlay } from './overlay'

const props = defineProps<{
  open: boolean
  title: string
  desc?: string
}>()

const emit = defineEmits<{ close: [] }>()

const open = toRef(props, 'open')
const panel = useOverlay(open, () => emit('close'))
</script>

<template>
  <Teleport to="body">
    <Transition name="adm-drawer">
      <div v-if="open" class="fixed inset-0 z-50">
        <div class="absolute inset-0 bg-ink/25" @click="emit('close')" />
        <section
          ref="panel"
          tabindex="-1"
          role="dialog"
          aria-modal="true"
          :aria-label="title"
          class="adm-drawer-panel absolute inset-y-0 right-0 flex w-full max-w-md flex-col border-l border-line bg-surface shadow-pop outline-none"
        >
          <header class="flex items-start justify-between gap-3 border-b border-line px-5 py-4">
            <div class="min-w-0">
              <h2 class="font-display text-lg font-semibold text-ink">{{ title }}</h2>
              <p v-if="desc" class="mt-0.5 truncate text-2xs text-ink-faint">{{ desc }}</p>
            </div>
            <button
              class="btn-ghost h-11 w-11 shrink-0 !px-0"
              aria-label="关闭"
              @click="emit('close')"
            >
              <X class="h-4 w-4" aria-hidden="true" />
            </button>
          </header>
          <div class="flex-1 overflow-y-auto px-5 py-5">
            <slot />
          </div>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>

<style>
.adm-drawer-enter-active,
.adm-drawer-leave-active {
  transition: opacity var(--dur-base) var(--ease-out);
}

.adm-drawer-enter-active .adm-drawer-panel,
.adm-drawer-leave-active .adm-drawer-panel {
  transition: transform var(--dur-slow) var(--ease-out);
}

.adm-drawer-enter-from,
.adm-drawer-leave-to {
  opacity: 0;
}

.adm-drawer-enter-from .adm-drawer-panel,
.adm-drawer-leave-to .adm-drawer-panel {
  transform: translateX(100%);
}
</style>
