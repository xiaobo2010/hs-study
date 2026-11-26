<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { ArrowLeft } from 'lucide-vue-next'
import { compositionActiveKey, compositionRailGroups } from './compositionRail'

withDefaults(defineProps<{ collapsed?: boolean }>(), { collapsed: true })

const route = useRoute()
const activeKey = computed(() => compositionActiveKey(route))

defineEmits<{ toggle: [] }>()
</script>

<template>
  <aside class="border-r border-line bg-paper">
    <RouterLink
      to="/"
      class="flex shrink-0 items-center gap-3 px-5 pb-2 pt-7"
      :class="collapsed ? 'justify-center' : ''"
      aria-label="拾级首页"
      :title="collapsed ? '拾级首页' : undefined"
    >
      <span class="flex h-8 w-8 shrink-0 items-end justify-center gap-[3px] pb-1.5" aria-hidden="true">
        <span class="h-2 w-1.5 rounded-sm bg-brand" />
        <span class="h-4 w-1.5 rounded-sm bg-brand" />
        <span class="h-6 w-1.5 rounded-sm bg-brand" />
      </span>
      <span class="sr-only">拾</span>
      <span v-if="!collapsed" class="truncate font-display text-[26px] font-medium leading-none text-ink">拾级</span>
    </RouterLink>
    <p v-if="!collapsed" class="mb-5 truncate px-5 text-[13px] leading-5 text-ink-faint">高中生 AI 学习助手</p>
    <nav class="sidebar-nav flex-1 overflow-y-auto overflow-x-hidden px-3 pb-4 pt-1" :class="collapsed ? 'space-y-3' : 'space-y-5'" aria-label="作文工作台目录">
      <RouterLink
        v-if="!collapsed"
        to="/"
        class="btn-ghost h-10 w-full justify-start gap-3 px-3"
        aria-label="离开作文工作台"
      >
        <ArrowLeft class="h-[18px] w-[18px] shrink-0" :stroke-width="1.7" aria-hidden="true" />
        <span class="truncate">离开作文工作台</span>
      </RouterLink>
      <p v-if="collapsed" class="mb-2 pt-1 text-center text-[11px] font-medium leading-4 tracking-[0.2em] text-ink-faint">作文</p>
      <div v-for="(group, index) in compositionRailGroups" :key="group.label">
        <p :class="collapsed ? 'sr-only' : 'mb-2 truncate px-3 text-2xs font-medium tracking-[0.02em] text-ink-faint'">{{ group.label }}</p>
        <div v-if="collapsed && index > 0" class="mx-auto mb-3 w-5 border-t border-line" aria-hidden="true" />
        <div class="space-y-1">
          <RouterLink
            v-for="item in group.items"
            :key="item.key"
            :to="item.to"
            class="relative flex h-11 items-center rounded-lg px-3 text-sm transition-colors"
            :class="[
              collapsed ? 'justify-center' : 'gap-3',
              activeKey === item.key ? 'bg-chinese/[0.06] text-chinese font-medium' : 'text-ink-soft hover:bg-surface hover:text-ink',
            ]"
            :aria-current="activeKey === item.key ? 'page' : undefined"
            :aria-label="collapsed ? item.title : undefined"
            :title="collapsed ? item.title : undefined"
          >
            <span v-if="activeKey === item.key" class="absolute -left-3 h-5 w-0.5 rounded-full bg-chinese" aria-hidden="true" />
            <component :is="item.icon" class="h-[18px] w-[18px] shrink-0" :stroke-width="1.7" aria-hidden="true" />
            <span v-if="!collapsed" class="truncate">{{ item.title }}</span>
          </RouterLink>
        </div>
      </div>
    </nav>
    <div class="shrink-0 space-y-1 border-t border-line px-3 py-3">
      <button
        type="button"
        class="flex h-10 w-full items-center gap-3 rounded-lg px-3 text-sm text-ink-soft transition-colors hover:bg-surface hover:text-ink"
        :class="collapsed ? 'justify-center' : ''"
        :aria-expanded="!collapsed"
        :aria-label="collapsed ? '展开侧栏' : '收起侧栏'"
        :title="collapsed ? '展开侧栏' : '收起侧栏'"
        @click="$emit('toggle')"
      >
        <svg class="h-[18px] w-[18px] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <rect x="3" y="4" width="18" height="16" rx="2" />
          <path d="M9 4v16" />
          <path :d="collapsed ? 'm13 9 3 3-3 3' : 'm16 9-3 3 3 3'" />
        </svg>
        <span v-if="!collapsed" class="truncate">收起侧栏</span>
      </button>
    </div>
  </aside>
</template>

<style scoped>
.sidebar-nav {
  scrollbar-width: thin;
  scrollbar-color: rgb(var(--c-ink-faint) / 0.35) transparent;
}
</style>
