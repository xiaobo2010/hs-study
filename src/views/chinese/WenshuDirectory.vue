<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { findWenshuDirItem, wenshuDirectory } from './wenshuNav'

const props = defineProps<{ current: string }>()

const open = ref(false)

const currentTitle = computed(() => findWenshuDirItem(props.current)?.item.title ?? '工作台')

function toOf(item: { path: string; query?: Record<string, string> }) {
  return { path: item.path, query: item.query ?? {} }
}
</script>

<template>
  <nav class="min-w-0 lg:sticky lg:top-6" aria-label="作文工作台目录">
    <button
      type="button"
      class="chip w-full justify-between border border-line text-ink-soft lg:hidden"
      :aria-expanded="open"
      @click="open = !open"
    >
      <span>目录 · {{ currentTitle }}</span>
      <span class="transition-transform" :class="open ? 'rotate-180' : ''">▾</span>
    </button>

    <div class="mt-2 lg:mt-0" :class="open ? 'block' : 'hidden lg:block'">
      <div class="rounded-xl border border-line bg-surface p-3">
        <p class="px-1 pb-2 pt-1 text-xs font-medium tracking-[0.18em] text-ink-faint">作 文 工 作 台</p>
        <details v-for="group in wenshuDirectory" :key="group.label" open class="mb-1 last:mb-0">
          <summary class="cursor-pointer select-none rounded-md px-1 py-1.5 text-xs font-medium tracking-[0.12em] text-ink-soft hover:bg-ink/[0.04]">
            {{ group.label }}
          </summary>
          <ul class="mt-0.5 border-l border-line pl-2">
            <li v-for="item in group.items" :key="item.key">
              <RouterLink
                :to="toOf(item)"
                class="mt-0.5 flex items-baseline gap-2 rounded-md px-2 py-1.5 transition-colors hover:bg-ink/[0.04]"
                :class="current === item.key ? 'bg-chinese/[0.06] text-chinese' : 'text-ink'"
                :aria-current="current === item.key ? 'page' : undefined"
                @click="open = false"
              >
                <component :is="item.icon" class="relative top-0.5 h-3.5 w-3.5 shrink-0 opacity-70" aria-hidden="true" />
                <span class="min-w-0">
                  <b class="block break-words text-sm font-medium leading-5">{{ item.title }}</b>
                  <span class="block break-words text-[11px] leading-4 text-ink-faint">{{ item.desc }}</span>
                </span>
              </RouterLink>
            </li>
          </ul>
        </details>
      </div>
    </div>
  </nav>
</template>
