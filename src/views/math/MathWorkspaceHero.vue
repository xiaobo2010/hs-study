<script setup lang="ts">
defineProps<{
  kind: 'diagnose' | 'daily'
  eyebrow: string
  title: string
  description: string
}>()
</script>

<template>
  <header class="math-hero relative isolate overflow-hidden rounded-[1.5rem] px-[clamp(1.125rem,4vw,2.5rem)] py-5 sm:py-9" :data-kind="kind">
    <div class="math-hero__art pointer-events-none absolute inset-0 -z-10" aria-hidden="true" />
    <div class="relative max-w-[36rem]">
      <p class="mb-2 flex items-center gap-2.5 text-xs font-semibold tracking-[0.15em] text-[#c7dafa]">
        <span class="h-px w-5 bg-current" aria-hidden="true" />{{ eyebrow }}
      </p>
      <h1 class="text-[clamp(2rem,4.3vw,3.375rem)] leading-[1.12] text-white">{{ title }}</h1>
      <p class="mt-2.5 max-w-[24em] text-[15px] leading-6 text-[#e2eafa] sm:mt-3 sm:leading-7">{{ description }}</p>
      <slot />
    </div>
  </header>
</template>

<style scoped>
.math-hero {
  --hero-base: #132846;
  --hero-edge: #27416b;
  --hero-shade: rgb(19 40 70 / 94%);
  --hero-fade: rgb(19 40 70 / 5%);
  --hero-image: url('/workspace-art/diagnose.webp');
  min-height: 9rem;
  background: linear-gradient(122deg, var(--hero-base) 28%, var(--hero-edge));
}

.math-hero[data-kind='daily'] {
  --hero-base: #1a234b;
  --hero-edge: #50437a;
  --hero-shade: rgb(26 35 75 / 94%);
  --hero-fade: rgb(26 35 75 / 8%);
  --hero-image: url('/workspace-art/daily.webp');
}

.math-hero__art {
  inset-inline-start: 12%;
  background-image: linear-gradient(90deg, var(--hero-shade) 26%, var(--hero-fade) 80%), var(--hero-image);
  background-position: center, right 48%;
  background-size: cover;
  mask-image: linear-gradient(90deg, transparent, black 52%);
}

@media (max-width: 639px) {
  .math-hero__art {
    inset-inline-start: 0;
    background-image: linear-gradient(90deg, var(--hero-shade) 23%, var(--hero-shade) 40%, transparent 145%), var(--hero-image);
    mask-image: none;
  }
}
</style>
