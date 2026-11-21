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
  <aside class="border-r border-line bg-paper">
    <RouterLink to="/" class="flex items-center gap-3 px-5 pb-2 pt-7" :aria-label="`${brandName}首页`">
      <span class="flex h-8 w-8 items-end justify-center gap-[3px] pb-1.5" aria-hidden="true">
        <span class="h-2 w-1.5 rounded-sm bg-brand" />
        <span class="h-4 w-1.5 rounded-sm bg-brand" />
        <span class="h-6 w-1.5 rounded-sm bg-brand" />
      </span>
      <span class="sr-only">{{ brandMark }}</span>
      <span class="font-display text-[26px] font-medium leading-none text-ink">{{ brandName }}</span>
    </RouterLink>
    <p v-if="tagline" class="mb-7 px-5 text-[13px] leading-5 text-ink-faint">{{ tagline }}</p>
    <nav class="flex-1 space-y-6 overflow-y-auto px-3 pb-6">
      <div v-for="g in groups" :key="g.label">
        <p class="mb-2 px-3 text-[13px] font-medium leading-5 tracking-[0.02em] text-ink-faint">{{ g.label }}</p>
        <div class="space-y-1">
          <RouterLink
            v-for="item in g.items"
            :key="item.to"
            :to="item.to"
            class="group relative flex h-11 items-center gap-3 rounded-lg px-3 text-sm transition-colors"
            :class="
              isActive(item.to)
                ? [subjectSoft[g.key], subjectText[g.key], 'font-medium']
                : 'text-ink-soft hover:bg-surface hover:text-ink'
            "
          >
            <span
              v-if="isActive(item.to)"
              class="absolute -left-3 h-5 w-0.5 rounded-full"
              :class="g.key === 'brand' ? 'bg-brand' : g.key === 'chinese' ? 'bg-chinese' : g.key === 'math' ? 'bg-math' : 'bg-english'"
            />
            <component :is="item.icon" class="h-[18px] w-[18px] shrink-0" :stroke-width="1.7" />
            <span class="truncate">{{ item.title }}</span>
          </RouterLink>
        </div>
      </div>
    </nav>
    <div v-if="user" class="border-t border-line px-5 py-4">
      <div class="flex items-center gap-3">
        <span class="grid h-9 w-9 shrink-0 place-items-center overflow-hidden rounded-full bg-sand text-sm font-medium text-ink-soft">
          <img v-if="user.avatarUrl" :src="user.avatarUrl" alt="" class="h-full w-full object-cover" />
          <template v-else>{{ user.avatar }}</template>
        </span>
        <div class="min-w-0">
          <div class="flex items-center gap-1.5">
            <p class="truncate text-[15px] font-medium text-ink">{{ user.line1 }}</p>
            <span
              v-if="user.badge"
              class="chip h-5 shrink-0 rounded-full px-2 text-[13px]"
              :class="user.badgeClass"
            >{{ user.badge }}</span>
          </div>
          <p class="text-[13px] leading-5 text-ink-faint">{{ user.line2 }}</p>
        </div>
      </div>
    </div>
  </aside>
</template>
