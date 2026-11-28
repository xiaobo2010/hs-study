<script setup lang="ts">
import { computed } from 'vue'
import { SlidersHorizontal } from '@lucide/vue'

const props = defineProps<{
  roundDone: number
  roundTotal: number
  dailyNewWords: number
  doneToday: number | null
  newCount: number
  reviewCount: number
}>()

defineEmits<{ 'adjust-plan': [] }>()

const roundPercent = computed(() =>
  props.roundTotal > 0 ? Math.min(100, (props.roundDone / props.roundTotal) * 100) : 0,
)
const roundNote = computed(() => {
  if (props.roundTotal === 0) return '本轮暂无单词'
  const left = Math.max(0, props.roundTotal - props.roundDone)
  return left > 0 ? `本轮还剩 ${left} 个词` : '本轮词单已全部完成'
})
const doneTodayText = computed(() => (props.doneToday === null ? '—' : String(props.doneToday)))
</script>

<template>
  <section class="goal-panel" aria-label="今日单词目标">
    <div class="goal-block">
      <p class="goal-label">本轮词单</p>
      <p class="goal-value">
        <span class="tabular-nums">{{ roundDone }}</span>
        <span class="goal-sep">/</span>
        <span class="tabular-nums">{{ roundTotal }}</span>
      </p>
      <div
        class="goal-track"
        role="progressbar"
        aria-label="本轮词单进度"
        aria-valuemin="0"
        :aria-valuemax="roundTotal"
        :aria-valuenow="roundDone"
        :aria-valuetext="`已完成 ${roundDone} / ${roundTotal}`"
      >
        <div class="goal-fill" :style="{ width: `${roundPercent}%` }" />
      </div>
      <p class="goal-note">{{ roundNote }}<span class="goal-dot">·</span>新词 {{ newCount }} · 复习 {{ reviewCount }}</p>
      <p class="goal-hint">本轮 = 这次取到的词单，做完就算完成</p>
    </div>
    <div class="goal-block">
      <p class="goal-label">每日计划</p>
      <p class="goal-value">
        <span class="tabular-nums">{{ dailyNewWords }}</span>
        <span class="goal-unit">个新词 / 天</span>
      </p>
      <p class="goal-note">今天练过 <span class="tabular-nums">{{ doneTodayText }}</span> 个词（含复习，去重）</p>
      <p class="goal-hint">每日计划 = 今天的目标，跟本轮分开算</p>
      <button type="button" class="goal-btn" @click="$emit('adjust-plan')">
        <SlidersHorizontal class="h-4 w-4" aria-hidden="true" />
        调整学习计划
      </button>
    </div>
  </section>
</template>

<style scoped>
@reference "../../style.css";
.goal-panel {
  display: grid;
  gap: 18px;
  padding: 18px 18px 20px;
  border-radius: 16px;
  background: #1b1917;
  box-shadow: inset 0 0 0 1px rgb(255 255 255 / 0.06);
}

@media (min-width: 640px) {
  .goal-panel {
    grid-template-columns: 1fr 1fr;
    gap: 24px;
    padding: 22px 24px 24px;
  }
}

.goal-block {
  min-width: 0;
}

.goal-label {
  font-size: 13px;
  line-height: 20px;
  letter-spacing: 0.08em;
  color: #b8b2a6;
}

.goal-value {
  margin-top: 2px;
  display: flex;
  align-items: baseline;
  gap: 2px;
  font-family: var(--font-display);
  font-size: clamp(1.9rem, 6vw, 2.5rem);
  line-height: 1.15;
  font-weight: 700;
  color: rgb(var(--c-ivory));
  word-break: keep-all;
}

.goal-sep {
  margin: 0 4px;
  font-weight: 500;
  color: #b8b2a6;
}

.goal-unit {
  margin-left: 8px;
  font-family: var(--font-body);
  font-size: 14px;
  font-weight: 500;
  color: #b8b2a6;
}

.goal-track {
  margin-top: 12px;
  height: 10px;
  overflow: hidden;
  border-radius: 999px;
  background: rgb(255 255 255 / 0.09);
}

.goal-fill {
  height: 100%;
  border-radius: 999px;
  background: rgb(var(--c-english));
  transition: width 500ms var(--ease-out, ease);
  transform-origin: left;
  animation: goal-grow 720ms var(--ease-out, ease) both;
}

.goal-note {
  margin-top: 10px;
  font-size: 13px;
  line-height: 20px;
  color: #ddd8cc;
}

.goal-dot {
  margin: 0 6px;
  color: #8d867a;
}

.goal-hint {
  margin-top: 2px;
  font-size: 12px;
  line-height: 18px;
  color: #8d867a;
}

.goal-btn {
  margin-top: 12px;
  display: inline-flex;
  min-height: 40px;
  align-items: center;
  gap: 6px;
  border-radius: 10px;
  padding: 0 14px;
  font-size: 13px;
  font-weight: 600;
  color: rgb(var(--c-ivory));
  box-shadow: inset 0 0 0 1px rgb(255 255 255 / 0.18);
  transition: background-color 160ms ease, box-shadow 160ms ease;
}

.goal-btn:hover {
  background: rgb(255 255 255 / 0.08);
  box-shadow: inset 0 0 0 1px rgb(255 255 255 / 0.3);
}

@keyframes goal-grow {
  from {
    transform: scaleX(0.4);
    opacity: 0.4;
  }
  to {
    transform: scaleX(1);
    opacity: 1;
  }
}

@media (prefers-reduced-motion: reduce) {
  .goal-fill {
    animation: none;
    transition: none;
  }
}
</style>
