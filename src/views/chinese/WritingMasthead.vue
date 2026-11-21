<script setup lang="ts">
import { ArrowLeft } from 'lucide-vue-next'

defineProps<{
  backTo: string
  backLabel: string
  title: string
  description: string
  artwork: 'essay' | 'outline' | 'material'
}>()
</script>

<template>
  <header class="writing-masthead relative isolate mb-5 min-w-0 overflow-hidden rounded-2xl border border-chinese/20 px-4 py-4 sm:px-6 sm:py-5">
    <div class="writing-art pointer-events-none absolute inset-y-0 right-0 -z-10 w-[42%]" aria-hidden="true">
      <img :src="`/workspace-art/${artwork}.webp`" alt="" class="h-full w-full object-cover object-center" />
    </div>
    <RouterLink :to="backTo" class="inline-flex min-h-8 items-center gap-1.5 rounded text-xs font-medium text-chinese hover:underline">
      <ArrowLeft class="h-3.5 w-3.5" aria-hidden="true" />{{ backLabel }}
    </RouterLink>
    <h1 class="mt-1.5 font-display text-3xl font-medium leading-tight tracking-tight text-ink sm:text-[2.4rem]">{{ title }}</h1>
    <p class="mt-1.5 max-w-[22rem] text-[13px] leading-6 text-ink-soft sm:max-w-[50%] sm:text-sm">{{ description }}</p>
  </header>
</template>

<style scoped>
.writing-masthead {
  background: linear-gradient(106deg, rgb(var(--c-chinese) / 0.065), rgb(var(--c-sand) / 0.32)), var(--c-surface);
}
.writing-art {
  mask-image: linear-gradient(to right, transparent, black 42%);
}
@media (max-width: 639px) {
  .writing-art {
    opacity: 0.23;
    mask-image: linear-gradient(to right, transparent, black 58%);
  }
}
</style>
