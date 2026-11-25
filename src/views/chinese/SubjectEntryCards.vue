<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { navGroups } from '@/lib/nav'

const route = useRoute()

const groups = computed(() =>
  navGroups
    .map((g) => ({ label: g.label, items: g.items.filter((it) => it.to !== route.path) }))
    .filter((g) => g.items.length > 0),
)
</script>

<template>
  <section class="min-w-0 border-t border-line pt-6" aria-label="主菜单">
    <p class="text-xs font-medium tracking-[0.18em] text-ink-faint">主 菜 单</p>
    <p class="mt-1 text-xs leading-5 text-ink-faint">一级入口都收在这里，点一张卡去别的板块。</p>
    <div class="mt-3 space-y-2.5">
      <div v-for="group in groups" :key="group.label" class="flex flex-wrap items-center gap-1.5">
        <span class="w-20 shrink-0 whitespace-nowrap text-xs leading-5 text-ink-faint">{{ group.label }}</span>
        <RouterLink
          v-for="item in group.items"
          :key="item.to"
          :to="item.to"
          class="inline-flex min-h-10 items-center gap-1.5 rounded-xl border border-line bg-surface px-3 text-sm text-ink-soft transition-colors hover:border-chinese/30 hover:text-chinese"
        >
          <component :is="item.icon" class="h-3.5 w-3.5 shrink-0 opacity-70" aria-hidden="true" />
          <span class="break-words">{{ item.title }}</span>
        </RouterLink>
      </div>
    </div>
  </section>
</template>
