<script setup lang="ts" generic="T">
import FilterResults from '@/components/FilterResults.vue'
import { ChevronDown } from '@lucide/vue'
import type { AdminTableColumn } from './table'

const props = withDefaults(
  defineProps<{
    columns: AdminTableColumn[]
    rows: T[]
    rowKey: (row: T) => string
    label: string
    hasMore?: boolean
    loadingMore?: boolean
    loadMoreText?: string
  }>(),
  { hasMore: false, loadingMore: false, loadMoreText: '加载更多' },
)

const emit = defineEmits<{ 'load-more': [] }>()

function cellText(row: T, key: string): string {
  const v = (row as Record<string, unknown>)[key]
  if (v === null || v === undefined) return ''
  return String(v)
}
</script>

<template>
  <div>
    <div class="hidden overflow-x-auto md:block">
      <table class="w-full border-collapse text-left" :aria-label="label">
        <thead>
          <tr class="border-b border-line">
            <th
              v-for="c in columns"
              :key="c.key"
              scope="col"
              class="whitespace-nowrap px-3 py-2.5 text-2xs font-medium uppercase tracking-wider text-ink-faint"
              :class="c.class"
            >
              {{ c.label }}
            </th>
          </tr>
        </thead>
        <FilterResults tag="tbody">
          <tr v-for="row in rows" :key="rowKey(row)" class="border-b border-line transition-colors last:border-0 hover:bg-ink/[0.02]">
            <td v-for="c in columns" :key="c.key" class="px-3 py-3 align-middle text-sm" :class="c.class">
              <slot :name="`cell-${c.key}`" :row="row">{{ cellText(row, c.key) }}</slot>
            </td>
          </tr>
        </FilterResults>
      </table>
    </div>

    <FilterResults class="space-y-3 md:hidden">
      <article v-for="row in rows" :key="rowKey(row)" class="rounded-xl border border-line bg-surface p-3.5">
        <div class="text-sm font-medium text-ink">
          <slot :name="`cell-${columns[0].key}`" :row="row">{{ cellText(row, columns[0].key) }}</slot>
        </div>
        <dl class="mt-2.5 space-y-2">
          <template v-for="c in columns.slice(1)" :key="c.key">
            <div v-if="!c.hideOnMobile" class="flex items-start justify-between gap-3">
              <dt class="shrink-0 pt-0.5 text-2xs text-ink-faint">{{ c.label }}</dt>
              <dd class="min-w-0 flex-1 text-right text-sm text-ink-soft">
                <slot :name="`cell-${c.key}`" :row="row">{{ cellText(row, c.key) }}</slot>
              </dd>
            </div>
          </template>
        </dl>
      </article>
    </FilterResults>

    <div v-if="hasMore || loadingMore" class="mt-4 flex justify-center">
      <button class="btn-ghost min-h-11" :disabled="loadingMore" @click="emit('load-more')">
        <ChevronDown class="h-4 w-4" aria-hidden="true" />
        {{ loadingMore ? '加载中…' : loadMoreText }}
      </button>
    </div>
  </div>
</template>
