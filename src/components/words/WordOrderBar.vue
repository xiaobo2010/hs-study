<script setup lang="ts">
import { Shuffle } from 'lucide-vue-next'
import type { KindCounts, WordKindFilter, WordOrderMode } from '@/lib/wordStudy'

defineProps<{
  counts: KindCounts
  filter: WordKindFilter
  mode: WordOrderMode
}>()

const emit = defineEmits<{
  'update:filter': [value: WordKindFilter]
  'update:mode': [value: WordOrderMode]
  shuffle: []
}>()

const filters: { key: WordKindFilter; label: string }[] = [
  { key: 'all', label: '全部' },
  { key: 'word', label: '单词' },
  { key: 'phrase', label: '词组' },
]

const modes: { key: WordOrderMode; label: string }[] = [
  { key: 'queue', label: '词单' },
  { key: 'alpha', label: '字典序' },
  { key: 'random', label: '随机' },
]

function countOf(key: WordKindFilter, counts: KindCounts): number {
  return key === 'all' ? counts.all : key === 'word' ? counts.word : counts.phrase
}
</script>

<template>
  <div class="order-bar">
    <div class="order-row" role="group" aria-label="按词目类型筛选">
      <button
        v-for="item in filters"
        :key="item.key"
        type="button"
        class="order-chip"
        :class="{ 'order-chip--on': filter === item.key }"
        :aria-pressed="filter === item.key"
        @click="emit('update:filter', item.key)"
      >
        {{ item.label }} <span class="tabular-nums">{{ countOf(item.key, counts) }}</span>
      </button>
      <span class="order-kind-note">词组 = 词表里的多词词目，拼写要写完整短语</span>
    </div>
    <div class="order-row order-row--end">
      <span class="order-side-label">背诵顺序</span>
      <div class="order-segment" role="group" aria-label="背诵顺序">
        <button
          v-for="item in modes"
          :key="item.key"
          type="button"
          class="order-seg"
          :class="{ 'order-seg--on': mode === item.key }"
          :aria-pressed="mode === item.key"
          @click="emit('update:mode', item.key)"
        >
          {{ item.label }}
        </button>
      </div>
      <button v-if="mode === 'random'" type="button" class="order-shuffle" @click="emit('shuffle')">
        <Shuffle class="h-4 w-4" aria-hidden="true" />
        打乱一次
      </button>
      <span class="order-kind-note">顺序在本轮内保持稳定，切换不会清掉进度或正在输入的答案</span>
    </div>
  </div>
</template>

<style scoped>
.order-bar {
  display: grid;
  gap: 10px;
}

.order-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.order-row--end {
  justify-content: flex-start;
}

@media (min-width: 640px) {
  .order-row--end {
    justify-content: flex-end;
  }
}

.order-chip {
  display: inline-flex;
  min-height: 36px;
  align-items: center;
  gap: 4px;
  border-radius: 999px;
  padding: 0 14px;
  font-size: 13px;
  font-weight: 500;
  color: rgb(var(--c-ink-soft));
  box-shadow: inset 0 0 0 1px var(--c-line);
  transition: color 160ms ease, background-color 160ms ease, box-shadow 160ms ease;
}

.order-chip:hover {
  color: rgb(var(--c-ink));
  background: rgb(var(--c-sand) / 0.5);
}

.order-chip--on {
  color: rgb(var(--c-english));
  background: rgb(var(--c-english) / 0.08);
  box-shadow: inset 0 0 0 1px rgb(var(--c-english) / 0.35);
}

.order-side-label {
  font-size: 12px;
  letter-spacing: 0.06em;
  color: rgb(var(--c-ink-faint));
}

.order-segment {
  display: inline-flex;
  overflow: hidden;
  border-radius: 10px;
  box-shadow: inset 0 0 0 1px var(--c-line);
}

.order-seg {
  min-height: 36px;
  padding: 0 14px;
  font-size: 13px;
  font-weight: 500;
  color: rgb(var(--c-ink-soft));
  transition: color 160ms ease, background-color 160ms ease;
}

.order-seg + .order-seg {
  box-shadow: inset 1px 0 0 var(--c-line);
}

.order-seg:hover {
  color: rgb(var(--c-ink));
  background: rgb(var(--c-sand) / 0.5);
}

.order-seg--on {
  color: var(--c-surface);
  background: rgb(var(--c-ink));
}

.order-shuffle {
  display: inline-flex;
  min-height: 36px;
  align-items: center;
  gap: 6px;
  border-radius: 10px;
  padding: 0 12px;
  font-size: 13px;
  font-weight: 500;
  color: rgb(var(--c-english));
  box-shadow: inset 0 0 0 1px rgb(var(--c-english) / 0.35);
  transition: background-color 160ms ease;
}

.order-shuffle:hover {
  background: rgb(var(--c-english) / 0.08);
}

.order-kind-note {
  flex-basis: 100%;
  font-size: 12px;
  line-height: 18px;
  color: rgb(var(--c-ink-faint));
}

@media (min-width: 640px) {
  .order-row--end .order-kind-note {
    flex-basis: auto;
    text-align: right;
  }
}
</style>
