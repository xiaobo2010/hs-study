<script setup lang="ts">
import type { WenshuMaterial } from './wenshuTypes'
import { typeName } from './wenshuEngine'

defineProps<{ card: WenshuMaterial }>()
</script>

<template>
  <div class="min-w-0 space-y-3">
    <div class="flex flex-wrap items-center gap-1.5">
      <span class="chip border border-chinese/25 bg-chinese/[0.05] text-chinese">{{ typeName(card.type) }}</span>
      <span v-if="card.field" class="chip border border-line text-ink-soft">{{ card.field }}</span>
      <span v-if="card.era" class="chip border border-line text-ink-soft">{{ card.era }}</span>
      <span v-if="card.mine" class="chip border border-warn/30 bg-warn/[0.06] text-warn">个人素材卡</span>
    </div>
    <p class="break-words font-display text-xl font-medium text-ink">{{ card.title }}</p>
    <p v-if="card.quote" class="break-words rounded-xl bg-chinese/[0.04] px-3.5 py-2.5 text-[15px] leading-7 text-chinese">「{{ card.quote }}」</p>
    <p class="break-words whitespace-pre-wrap text-[15px] leading-7 text-ink-soft">{{ card.text }}</p>
    <div v-if="card.explain" class="rounded-xl bg-ink/[0.03] p-3.5">
      <p class="text-xs font-medium text-ink-soft">它为什么好用</p>
      <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">{{ card.explain }}</p>
    </div>
    <div v-if="card.turn" class="rounded-xl bg-ink/[0.03] p-3.5">
      <p class="text-xs font-medium text-ink-soft">可以这样用</p>
      <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">{{ card.turn }}</p>
    </div>
    <p v-if="card.case" class="break-words text-sm leading-7 text-ink-soft">事例：{{ card.case }}</p>
    <p v-if="card.usage" class="break-words border-t border-dashed border-line pt-2.5 text-xs leading-6 text-ink-faint">适用：{{ card.usage }}</p>
    <div class="flex flex-wrap gap-1.5">
      <span v-for="t in card.themes || []" :key="t" class="rounded-full border border-line px-2.5 py-0.5 text-xs leading-5 text-ink-soft">{{ t }}</span>
    </div>
    <p v-if="card.source" class="text-xs text-ink-faint">来源：{{ card.source }}</p>
    <div class="flex flex-wrap gap-2">
      <slot name="actions" />
    </div>
  </div>
</template>
