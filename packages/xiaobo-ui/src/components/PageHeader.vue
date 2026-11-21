<script setup lang="ts">
import { computed } from 'vue'
import { subjectBg } from '../lib/subject'
import type { SubjectKey } from '../lib/subject'

const props = withDefaults(
  defineProps<{
    eyebrow?: string
    title: string
    desc?: string
    accent?: SubjectKey
    /** 移动端紧凑模式：缩小间距与标题、隐藏 desc；md 及以上与常规完全一致 */
    compact?: boolean
  }>(),
  { accent: 'brand', compact: false },
)

const accentKey = computed(() => props.accent)
</script>

<template>
  <header :class="compact ? 'mb-3 md:mb-6 [@media(max-width:767px)_and_(max-height:640px)]:mb-2' : 'mb-6'">
    <div class="flex items-center gap-3">
      <span
        v-if="eyebrow"
        class="chip border border-line bg-surface text-ink-faint [@media(max-width:767px)_and_(max-height:640px)]:hidden"
      >{{ eyebrow }}</span>
      <span class="h-px flex-1 bg-line" />
    </div>
    <div class="flex items-baseline gap-3" :class="compact ? 'mt-2 md:mt-3' : 'mt-3'">
      <h1
        class="font-display font-semibold leading-tight text-ink"
        :class="compact ? 'text-[22px] md:text-[30px]' : 'text-[26px] md:text-[30px]'"
      >{{ title }}</h1>
      <span class="hidden h-2 w-2 rounded-full md:block" :class="subjectBg[accentKey]" />
    </div>
    <p
      v-if="desc"
      class="mt-2 text-[15px] leading-7 text-ink-faint md:text-sm"
      :class="compact ? 'hidden md:block' : ''"
    >{{ desc }}</p>
  </header>
</template>
