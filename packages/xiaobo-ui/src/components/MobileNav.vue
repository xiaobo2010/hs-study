<script setup lang="ts">
import { RouterLink, useRoute } from 'vue-router'
import { subjectText } from '../lib/subject'
import type { MobileNavItem } from '../lib/nav'

defineProps<{ items: MobileNavItem[] }>()

const route = useRoute()

function isActive(to: string) {
  if (to === '/') return route.path === '/'
  return route.path.startsWith(to)
}
</script>

<template>
  <nav class="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-surface md:hidden">
    <div class="grid grid-cols-5 pb-[env(safe-area-inset-bottom)]">
      <RouterLink
        v-for="item in items"
        :key="item.to"
        :to="item.to"
        class="flex flex-col items-center gap-1 py-3 text-2xs transition-colors"
        :class="isActive(item.to) ? [subjectText[item.key], 'font-medium'] : 'text-ink-faint'"
      >
        <component :is="item.icon" class="h-5 w-5" />
        <span>{{ item.title }}</span>
      </RouterLink>
    </div>
  </nav>
</template>
