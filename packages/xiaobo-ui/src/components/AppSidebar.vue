<script setup lang="ts">
import { RouterLink, useRoute } from 'vue-router'
import { subjectSoft, subjectText } from '../lib/subject'
import type { NavGroup, SidebarUser } from '../lib/nav'

withDefaults(
  defineProps<{
    brandMark?: string
    brandName?: string
    tagline?: string
    groups: NavGroup[]
    user?: SidebarUser | null
  }>(),
  { brandMark: '拾', brandName: '拾级', tagline: '', user: null },
)

const route = useRoute()

function isActive(to: string) {
  if (to === '/') return route.path === '/'
  return route.path.startsWith(to)
}
</script>

<template>
  <aside class="border-r border-line bg-surface">
    <RouterLink to="/" class="flex items-center gap-2.5 px-5 pb-3 pt-6">
      <span class="grid h-9 w-9 place-items-center rounded-xl bg-ink font-display text-lg text-white">{{ brandMark }}</span>
      <span class="font-display text-lg tracking-wide text-ink">{{ brandName }}</span>
    </RouterLink>
    <p v-if="tagline" class="mb-4 px-5 text-xs text-ink-faint">{{ tagline }}</p>
    <nav class="flex-1 space-y-5 overflow-y-auto px-3 pb-6">
      <div v-for="g in groups" :key="g.label">
        <p class="mb-1.5 px-2 text-2xs font-medium uppercase tracking-widest text-ink-faint">{{ g.label }}</p>
        <div class="space-y-0.5">
          <RouterLink
            v-for="item in g.items"
            :key="item.to"
            :to="item.to"
            class="flex h-10 items-center gap-2.5 rounded-lg px-2.5 text-sm transition-colors"
            :class="
              isActive(item.to)
                ? [subjectSoft[g.key], subjectText[g.key], 'font-medium']
                : 'text-ink-soft hover:bg-ink/[0.04] hover:text-ink'
            "
          >
            <component :is="item.icon" class="h-4 w-4 shrink-0" />
            <span class="truncate">{{ item.title }}</span>
          </RouterLink>
        </div>
      </div>
    </nav>
    <div v-if="user" class="border-t border-line px-5 py-3.5">
      <div class="flex items-center gap-2.5">
        <span class="grid h-8 w-8 place-items-center rounded-full bg-brand/10 text-xs font-medium text-brand">{{ user.avatar }}</span>
        <div class="min-w-0">
          <div class="flex items-center gap-1.5">
            <p class="truncate text-[15px] font-medium text-ink">{{ user.line1 }}</p>
            <span
              v-if="user.badge"
              class="chip h-5 shrink-0 rounded-full px-2 text-2xs"
              :class="user.badgeClass"
            >{{ user.badge }}</span>
          </div>
          <p class="text-2xs text-ink-faint">{{ user.line2 }}</p>
        </div>
      </div>
    </div>
  </aside>
</template>
