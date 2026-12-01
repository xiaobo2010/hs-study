<script lang="ts">
export interface QueueItemView {
  id: string
  word: string
  kind: 'word' | 'phrase'
  done: boolean
}
</script>

<script setup lang="ts">
import { Check } from '@lucide/vue'
import FilterResults from '@/components/FilterResults.vue'

defineProps<{
  items: QueueItemView[]
  currentId: string
}>()

const emit = defineEmits<{ jump: [id: string] }>()
</script>

<template>
  <section class="card queue-card" aria-label="本轮词表">
    <div class="queue-head">
      <h2 class="queue-title">本轮词表</h2>
      <p class="queue-sub">当前顺序 · 点击可跳过去，已作答的进度都会保留</p>
    </div>
    <FilterResults tag="ol" class="queue-list">
      <li v-for="(item, i) in items" :key="item.id">
        <button
          type="button"
          class="queue-item"
          :class="{ 'queue-item--current': item.id === currentId, 'queue-item--done': item.done }"
          :aria-current="item.id === currentId ? 'true' : undefined"
          :aria-label="`第 ${i + 1} 个：${item.word}${item.done ? '（已完成）' : ''}`"
          @click="emit('jump', item.id)"
        >
          <span class="queue-no tabular-nums">{{ i + 1 }}</span>
          <span class="queue-word" lang="en">{{ item.word }}</span>
          <span v-if="item.kind === 'phrase'" class="queue-tag">组</span>
          <Check v-if="item.done" class="queue-check" aria-hidden="true" />
        </button>
      </li>
    </FilterResults>
  </section>
</template>

<style scoped>
@reference "../../style.css";
.queue-card {
  padding: 16px 16px 14px;
}

.queue-head {
  margin-bottom: 10px;
}

.queue-title {
  font-family: var(--font-display);
  font-size: 16px;
  color: rgb(var(--c-ink));
}

.queue-sub {
  margin-top: 2px;
  font-size: 12px;
  line-height: 18px;
  color: rgb(var(--c-ink-faint));
}

.queue-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.queue-item {
  display: inline-flex;
  max-width: 100%;
  min-height: 34px;
  align-items: center;
  gap: 6px;
  border-radius: 10px;
  padding: 0 10px;
  font-size: 13px;
  color: rgb(var(--c-ink-soft));
  box-shadow: inset 0 0 0 1px var(--c-line);
  transition: color 160ms ease, background-color 160ms ease, box-shadow 160ms ease;
}

.queue-item:hover {
  color: rgb(var(--c-ink));
  background: rgb(var(--c-sand) / 0.5);
}

.queue-item--current {
  color: rgb(var(--c-on-accent));
  background: rgb(var(--c-english));
  box-shadow: none;
}

.queue-item--done:not(.queue-item--current) {
  color: rgb(var(--c-ink-faint));
}

.queue-no {
  font-size: 11px;
  color: rgb(var(--c-ink-faint));
}

.queue-item--current .queue-no {
  color: rgb(var(--c-on-accent) / 0.75);
}

.queue-word {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.queue-tag {
  flex-shrink: 0;
  border-radius: 4px;
  padding: 0 4px;
  font-size: 11px;
  line-height: 16px;
  color: rgb(var(--c-english));
  background: rgb(var(--c-english) / 0.1);
}

.queue-item--current .queue-tag {
  color: rgb(var(--c-on-accent));
  background: rgb(255 255 255 / 0.18);
}

.queue-check {
  flex-shrink: 0;
  width: 14px;
  height: 14px;
  color: rgb(var(--c-success));
}

.queue-item--current .queue-check {
  color: rgb(var(--c-on-accent));
}
</style>
