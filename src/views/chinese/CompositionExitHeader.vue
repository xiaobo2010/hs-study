<script setup lang="ts">
import { useRouter } from 'vue-router'
import { ArrowLeft } from '@lucide/vue'

const props = withDefaults(
  defineProps<{
    title: string
    to?: string
    busy?: boolean
    exit?: () => void | Promise<void>
  }>(),
  {
    to: '/chinese/composition',
    busy: false,
    exit: undefined,
  },
)
const router = useRouter()

async function onExit(): Promise<void> {
  if (props.exit) {
    await props.exit()
    return
  }
  void router.push(props.to)
}
</script>

<template>
  <header class="sticky top-0 z-10 border-b border-line bg-paper/95 backdrop-blur">
    <div class="mx-auto flex max-w-6xl flex-wrap items-center gap-2 px-4 py-2.5 sm:px-6">
      <button type="button" class="btn-ghost h-8 px-2" :disabled="busy" aria-label="返回作文工作台" @click="onExit">
        <ArrowLeft class="h-4 w-4" aria-hidden="true" />返回
      </button>
      <h1 class="font-display text-lg font-medium text-ink">{{ title }}</h1>
      <slot />
      <div class="ml-auto flex items-center gap-2">
        <slot name="actions" />
      </div>
    </div>
  </header>
</template>
