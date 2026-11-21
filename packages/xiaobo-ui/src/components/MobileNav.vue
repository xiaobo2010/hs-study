<script setup lang="ts">
import { RouterLink, useRoute } from 'vue-router'
import { subjectText } from '../lib/subject'
import type { MobileNavItem } from '../lib/nav'

defineProps<{ items: MobileNavItem[] }>()

const route = useRoute()

function isActive(to: string) {
  return route.path === to || (to !== '/' && route.path.startsWith(`${to}/`))
}
</script>

<template>
  <nav class="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-surface md:hidden" aria-label="主导航">
    <div class="grid grid-cols-5 pb-[env(safe-area-inset-bottom)]">
      <RouterLink
        v-for="item in items"
        :key="item.to"
        :to="item.to"
        :aria-current="isActive(item.to) ? 'page' : undefined"
        class="relative flex min-h-[64px] flex-col items-center justify-center gap-1 text-[13px] transition-colors"
        :class="isActive(item.to) ? [subjectText[item.key], 'font-medium'] : 'text-ink-faint'"
      >
        <span
          v-if="isActive(item.to)"
          class="absolute top-0 h-0.5 w-7 rounded-full"
          :class="item.key === 'brand' ? 'bg-brand' : item.key === 'chinese' ? 'bg-chinese' : item.key === 'math' ? 'bg-math' : 'bg-english'"
        />
        <component :is="item.icon" class="h-5 w-5" :stroke-width="1.7" aria-hidden="true" />
        <span>{{ item.title }}</span>
      </RouterLink>
    </div>
  </nav>
</template>
