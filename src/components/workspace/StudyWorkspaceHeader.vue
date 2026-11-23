<script setup lang="ts">
import { ArrowLeft } from 'lucide-vue-next'
import { RouterLink, type RouteLocationRaw } from 'vue-router'

withDefaults(defineProps<{
  title: string
  eyebrow?: string
  description?: string
  subject?: 'brand' | 'chinese' | 'math' | 'english'
  artwork?: string
  backTo?: RouteLocationRaw
  backLabel?: string
}>(), {
  subject: 'brand',
  backLabel: '返回',
})
</script>

<template>
  <header
    class="workspace-header grid min-w-0 items-center gap-x-6 rounded-2xl border border-line bg-surface px-4 py-3.5 sm:px-6 sm:py-4"
    :class="{ 'workspace-header--illustrated': artwork }"
    :data-subject="subject"
  >
    <div class="min-w-0">
      <RouterLink
        v-if="backTo"
        :to="backTo"
        class="workspace-header__back mb-1 inline-flex min-h-11 items-center gap-1.5 rounded-md text-xs font-medium leading-normal tracking-[0.02em] underline-offset-4 hover:underline"
      >
        <ArrowLeft class="size-3.5 shrink-0" aria-hidden="true" />
        {{ backLabel }}
      </RouterLink>
      <p v-if="eyebrow" class="workspace-header__eyebrow mb-1 flex items-baseline gap-2 break-words text-xs font-medium leading-normal tracking-[0.08em]">
        <span class="relative -top-[0.25em] h-px w-4 shrink-0 bg-current" aria-hidden="true" />
        {{ eyebrow }}
      </p>
      <h1 class="break-words font-display text-[clamp(1.75rem,3.2vw,2.25rem)] font-medium leading-[1.35] text-ink">{{ title }}</h1>
      <p v-if="description" class="mt-1 max-w-[42rem] break-words text-sm leading-[1.7] text-ink-soft">{{ description }}</p>
      <slot />
    </div>

    <div v-if="artwork" class="workspace-header__art-frame hidden sm:block">
      <img
        :src="artwork"
        alt=""
        loading="lazy"
        decoding="async"
        class="workspace-header__art"
      />
    </div>
  </header>
</template>

<style scoped>
.workspace-header {
  --workspace-accent: var(--c-brand);
}

.workspace-header[data-subject='chinese'] {
  --workspace-accent: var(--c-chinese);
}

.workspace-header[data-subject='math'] {
  --workspace-accent: var(--c-math);
}

.workspace-header[data-subject='english'] {
  --workspace-accent: var(--c-english);
}

.workspace-header__back,
.workspace-header__eyebrow {
  color: rgb(var(--workspace-accent));
}

.workspace-header__art-frame {
  position: relative;
  overflow: hidden;
  border: 1px solid var(--c-line);
  border-radius: 0.5rem;
  background: linear-gradient(180deg, rgb(var(--c-paper) / 0.85), rgb(var(--c-surface)));
}

.workspace-header__art {
  display: block;
  width: 100%;
  aspect-ratio: 16 / 9;
  object-fit: cover;
  -webkit-mask-image: radial-gradient(128% 138% at 50% 42%, #000 42%, rgba(0, 0, 0, 0.78) 62%, rgba(0, 0, 0, 0.28) 80%, transparent 100%),
    linear-gradient(to bottom, transparent, black 10%, black 90%, transparent);
  -webkit-mask-composite: source-in;
  mask-image: radial-gradient(128% 138% at 50% 42%, #000 42%, rgba(0, 0, 0, 0.78) 62%, rgba(0, 0, 0, 0.28) 80%, transparent 100%),
    linear-gradient(to bottom, transparent, black 10%, black 90%, transparent);
  mask-composite: intersect;
}

.workspace-header__art:where([data-theme='dark'] *) {
  filter: saturate(0.42) brightness(0.5) contrast(0.92);
  -webkit-mask-image: radial-gradient(118% 128% at 50% 42%, #000 34%, rgba(0, 0, 0, 0.7) 56%, rgba(0, 0, 0, 0.2) 76%, transparent 100%),
    linear-gradient(to bottom, transparent, black 12%, black 88%, transparent);
  mask-image: radial-gradient(118% 128% at 50% 42%, #000 34%, rgba(0, 0, 0, 0.7) 56%, rgba(0, 0, 0, 0.2) 76%, transparent 100%),
    linear-gradient(to bottom, transparent, black 12%, black 88%, transparent);
}

@media (min-width: 640px) {
  .workspace-header--illustrated {
    grid-template-columns: minmax(0, 1fr) clamp(8rem, 19vw, 14rem);
  }
}
</style>
