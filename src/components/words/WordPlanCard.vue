<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { BookOpen, Check, ChevronDown, RefreshCw, Save } from '@lucide/vue'
import type { WordBookOption, WordBookProgress } from '@/api/english'
import { DAILY_NEW_WORD_PRESETS, type WordPlanPrefs } from '@/lib/wordStudy'

const props = defineProps<{
  open: boolean
  books: WordBookOption[]
  prefs: WordPlanPrefs
  saving: boolean
  error: string
  savedNote: string
  loadError: string
  progress: WordBookProgress | null
}>()

const emit = defineEmits<{
  'update:open': [value: boolean]
  save: [input: { bookId: string; dailyNewWords: number }]
  'refresh-round': []
}>()

const selectedBookId = ref(props.prefs.bookId)
const selectedDaily = ref(props.prefs.dailyNewWords)

watch(
  () => props.prefs,
  (prefs) => {
    selectedBookId.value = prefs.bookId
    selectedDaily.value = prefs.dailyNewWords
  },
  { deep: true },
)

const dailyOptions = computed(() => {
  const presets = [...DAILY_NEW_WORD_PRESETS]
  if (!presets.includes(selectedDaily.value)) presets.push(selectedDaily.value)
  return presets.sort((a, b) => a - b)
})

const dirty = computed(
  () => selectedBookId.value !== props.prefs.bookId || selectedDaily.value !== props.prefs.dailyNewWords,
)

function dailyLabel(value: number): string {
  return value === 0 ? '0 只复习' : String(value)
}

function submit() {
  emit('save', { bookId: selectedBookId.value, dailyNewWords: selectedDaily.value })
}
</script>

<template>
  <section class="card plan-card" aria-label="学习计划">
    <button
      type="button"
      class="plan-toggle"
      :aria-expanded="open"
      aria-controls="word-plan-body"
      @click="emit('update:open', !open)"
    >
      <span class="plan-toggle-text">
        <span class="plan-title">学习计划</span>
        <span class="plan-summary tabular-nums">每日新词 {{ prefs.dailyNewWords }} 个</span>
      </span>
      <ChevronDown class="plan-chevron" :class="{ 'plan-chevron--open': open }" aria-hidden="true" />
    </button>

    <div v-if="open" id="word-plan-body" class="plan-body">
      <p v-if="loadError" class="plan-note plan-note--warn" role="status">{{ loadError }}</p>

      <fieldset class="plan-field">
        <legend class="label">词书</legend>
        <div class="plan-books">
          <label v-for="book in books" :key="book.id" class="plan-book">
            <input
              v-model="selectedBookId"
              type="radio"
              name="word-book"
              :value="book.id"
              class="plan-radio"
            />
            <span class="plan-book-text">
              <span class="plan-book-name">{{ book.name }}</span>
              <span class="plan-book-meta tabular-nums">共 {{ book.wordCount }} 词</span>
            </span>
            <span v-if="book.current" class="plan-book-now">当前</span>
          </label>
          <p v-if="!books.length" class="plan-note">词书列表暂时没有加载成功，保存仍按当前词书进行。</p>
        </div>
        <p v-if="progress" class="plan-note tabular-nums">
          <BookOpen class="h-3.5 w-3.5" aria-hidden="true" />
          已掌握 {{ progress.mastered }} / {{ progress.target }} 词
        </p>
      </fieldset>

      <fieldset class="plan-field">
        <legend class="label">每日新词目标</legend>
        <div class="plan-daily" role="group" aria-label="每日新词目标">
          <button
            v-for="value in dailyOptions"
            :key="value"
            type="button"
            class="plan-day"
            :class="{ 'plan-day--on': selectedDaily === value }"
            :aria-pressed="selectedDaily === value"
            @click="selectedDaily = value"
          >
            {{ dailyLabel(value) }}
          </button>
        </div>
        <p class="plan-note">
          一轮最多取「目标数」个词：先到期复习，再补新词；新词每天最多引入目标数个，0 表示只复习。学完一轮可刷新再取下一批。
        </p>
      </fieldset>

      <div class="plan-actions">
        <button type="button" class="btn-ink" :disabled="saving || !dirty" @click="submit">
          <Save v-if="!saving" class="h-4 w-4" aria-hidden="true" />
          <Check v-else class="h-4 w-4" aria-hidden="true" />
          {{ saving ? '保存中…' : '保存计划' }}
        </button>
        <button v-if="savedNote" type="button" class="btn-ghost" @click="emit('refresh-round')">
          <RefreshCw class="h-4 w-4" aria-hidden="true" />
          刷新词单，按新计划开始下一轮
        </button>
      </div>
      <p v-if="savedNote" class="plan-note plan-note--ok" role="status">{{ savedNote }}</p>
      <p v-if="error" class="plan-note plan-note--bad" role="alert">{{ error }}</p>
      <p v-if="!savedNote && !error" class="plan-note plan-note--quiet">
        保存后本轮练习不受影响，新计划从下一轮词单生效，不会动你正在写的答案。
      </p>
    </div>
  </section>
</template>

<style scoped>
@reference "../../style.css";
.plan-card {
  padding: 6px 16px 14px;
}

.plan-toggle {
  display: flex;
  width: 100%;
  min-height: 48px;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.plan-toggle-text {
  display: flex;
  min-width: 0;
  align-items: baseline;
  gap: 10px;
}

.plan-title {
  font-family: var(--font-display);
  font-size: 16px;
  color: rgb(var(--c-ink));
}

.plan-summary {
  font-size: 12px;
  color: rgb(var(--c-ink-faint));
}

.plan-chevron {
  width: 18px;
  height: 18px;
  flex-shrink: 0;
  color: rgb(var(--c-ink-faint));
  transition: transform 200ms var(--ease-out, ease);
}

.plan-chevron--open {
  transform: rotate(180deg);
}

.plan-body {
  display: grid;
  gap: 14px;
  padding: 4px 0 6px;
}

.plan-field {
  min-width: 0;
  border: 0;
  padding: 0;
  margin: 0;
}

.plan-books {
  display: grid;
  gap: 8px;
}

.plan-book {
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 44px;
  border-radius: 12px;
  padding: 0 12px;
  box-shadow: inset 0 0 0 1px var(--c-line);
  cursor: pointer;
  transition: background-color 160ms ease;
}

.plan-book:hover {
  background: rgb(var(--c-sand) / 0.4);
}

.plan-radio {
  width: 16px;
  height: 16px;
  accent-color: rgb(var(--c-english));
}

.plan-book-text {
  display: flex;
  min-width: 0;
  flex: 1;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.plan-book-name {
  font-size: 14px;
  color: rgb(var(--c-ink));
}

.plan-book-meta {
  font-size: 12px;
  color: rgb(var(--c-ink-faint));
}

.plan-book-now {
  border-radius: 999px;
  padding: 1px 8px;
  font-size: 11px;
  color: rgb(var(--c-english));
  background: rgb(var(--c-english) / 0.1);
}

.plan-daily {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.plan-day {
  min-width: 56px;
  min-height: 38px;
  border-radius: 10px;
  padding: 0 12px;
  font-size: 13px;
  font-weight: 500;
  color: rgb(var(--c-ink-soft));
  box-shadow: inset 0 0 0 1px var(--c-line);
  transition: color 160ms ease, background-color 160ms ease, box-shadow 160ms ease;
}

.plan-day:hover {
  color: rgb(var(--c-ink));
  background: rgb(var(--c-sand) / 0.5);
}

.plan-day--on {
  color: rgb(var(--c-on-accent));
  background: rgb(var(--c-english));
  box-shadow: none;
}

.plan-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.plan-note {
  display: flex;
  align-items: baseline;
  gap: 6px;
  font-size: 12.5px;
  line-height: 20px;
  color: rgb(var(--c-ink-soft));
}

.plan-note--quiet {
  color: rgb(var(--c-ink-faint));
}

.plan-note--ok {
  color: rgb(var(--c-success));
}

.plan-note--bad {
  color: rgb(var(--c-danger));
}

.plan-note--warn {
  color: rgb(var(--c-warn));
}
</style>
