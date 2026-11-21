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
  <header :class="compact ? 'mb-4 md:mb-7 [@media(max-width:767px)_and_(max-height:640px)]:mb-2' : 'mb-8 md:mb-10'">
    <div
      v-if="eyebrow"
      class="flex items-center gap-2 text-[13px] leading-5 tracking-[0.02em] text-ink-soft [@media(max-width:767px)_and_(max-height:640px)]:hidden"
    >
      <span class="h-1.5 w-1.5 rounded-full" :class="subjectBg[accentKey]" />
      <span>{{ eyebrow }}</span>
    </div>
    <h1
      class="max-w-[22em] font-display font-medium text-ink"
      :class="compact ? 'mt-2 text-[26px] leading-[1.35] md:text-[32px]' : 'mt-3 text-[30px] leading-[1.35] md:mt-4 md:text-[38px]'"
    >{{ title }}</h1>
    <p
      v-if="desc"
      class="mt-3 max-w-2xl text-[15px] leading-7 text-ink-soft md:text-sm md:leading-7"
      :class="compact ? 'hidden md:block' : ''"
    >{{ desc }}</p>
  </header>
</template>
