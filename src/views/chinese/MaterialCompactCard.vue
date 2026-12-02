<script setup lang="ts">
import { Star } from '@lucide/vue'
import { nextTick, ref } from 'vue'

withDefaults(defineProps<{
  badge?: string
  title: string
  quote?: string
  expanded?: boolean
  domId?: string
  starred?: boolean
  starLabel?: string
  starPending?: boolean
  starDisabled?: boolean
}>(), {
  badge: '',
  quote: '',
  expanded: false,
  domId: '',
  starred: false,
  starLabel: '',
  starPending: false,
  starDisabled: false,
})

const emit = defineEmits<{
  toggle: []
  star: []
  collapse: []
}>()

const toggleButton = ref<HTMLButtonElement>()

async function collapse() {
  emit('collapse')
  await nextTick()
  if (toggleButton.value?.getAttribute('aria-expanded') === 'false') toggleButton.value.focus()
}
</script>

<template>
  <article
    :id="domId || undefined"
    class="material-compact-card"
    :class="{ 'is-open': expanded }"
    @keydown.escape="expanded && collapse()"
  >
    <div class="material-card-head">
      <button
        type="button"
        ref="toggleButton"
        class="material-card-toggle"
        :aria-expanded="expanded"
        :aria-controls="domId ? `${domId}-body` : undefined"
        @click="$emit('toggle')"
      >
        <span v-if="badge" class="material-card-badge">{{ badge }}</span>
        <span class="min-w-0">
          <span class="material-card-title">{{ title }}</span>
          <span v-if="quote" class="material-card-quote">「{{ quote }}」</span>
        </span>
        <span class="material-card-chevron" :class="{ 'is-open': expanded }" aria-hidden="true">
          <svg width="14" height="14" viewBox="0 0 14 14" fill="none"><path d="M3 5l4 4 4-4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" /></svg>
        </span>
      </button>
      <button
        v-if="starLabel"
        type="button"
        class="material-card-star"
        :aria-label="starLabel"
        :aria-pressed="starred"
        :disabled="starPending || starDisabled"
        @click.stop="$emit('star')"
      >
        <Star
          class="h-4 w-4"
          :class="starred ? 'fill-warn text-warn' : 'text-ink-faint'"
          aria-hidden="true"
        />
      </button>
    </div>

    <Transition name="material-expand">
      <div
        v-if="expanded"
        :id="domId ? `${domId}-body` : undefined"
        class="material-card-body"
      >
        <slot />
        <div class="material-card-foot">
          <button type="button" class="material-card-collapse" @click="collapse">
            <svg width="12" height="12" viewBox="0 0 14 14" fill="none" aria-hidden="true"><path d="M11 9l-4-4-4 4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" /></svg>
            收起
          </button>
        </div>
      </div>
    </Transition>
  </article>
</template>

<style scoped>
.material-compact-card {
  --mc-accent: rgb(var(--c-chinese));
  --mc-accent-soft: rgb(var(--c-chinese) / 0.07);
  --mc-line: var(--c-line);
  --mc-surface: var(--c-surface);
  overflow: hidden;
  border: 1px solid var(--mc-line);
  border-radius: 0.85rem;
  background:
    linear-gradient(90deg, var(--mc-accent-soft), transparent 20%),
    var(--mc-surface);
  box-shadow: 0 1px 0 rgb(255 255 255 / 0.32);
  transition: border-color var(--dur-base) var(--ease-soft), box-shadow var(--dur-base) var(--ease-soft);
}

.material-compact-card:hover,
.material-compact-card.is-open {
  border-color: rgb(var(--c-chinese) / 0.24);
  box-shadow: 0 3px 12px rgb(var(--c-ink) / 0.04);
}

.material-card-head {
  display: flex;
  align-items: flex-start;
  gap: 0.35rem;
  padding: 0.72rem 0.8rem 0.72rem 1rem;
}

.material-card-toggle {
  display: grid;
  min-width: 0;
  flex: 1;
  grid-template-columns: minmax(0, 1fr) 1.3rem;
  align-items: baseline;
  gap: 0.7rem;
  padding: 0.1rem 0;
  text-align: left;
}

.material-card-toggle:has(.material-card-badge) {
  grid-template-columns: auto minmax(0, 1fr) 1.3rem;
}

.material-card-toggle:focus-visible,
.material-card-star:focus-visible,
.material-card-collapse:focus-visible {
  outline: 2px solid var(--mc-accent);
  outline-offset: 2px;
}

.material-card-badge {
  border: 1px solid rgb(var(--c-chinese) / 0.25);
  border-radius: 999px;
  background: rgb(var(--c-chinese) / 0.05);
  padding: 0.08rem 0.55rem;
  color: var(--mc-accent);
  font-size: 0.72rem;
  line-height: 1.55;
  white-space: nowrap;
}

.material-card-title {
  display: block;
  overflow: hidden;
  color: rgb(var(--c-ink));
  font-family: var(--font-display);
  font-size: 1rem;
  font-weight: 500;
  line-height: 1.5;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.material-card-chevron {
  color: rgb(var(--c-ink-faint));
  transition: transform var(--dur-base) var(--ease-soft), color var(--dur-base) var(--ease-soft);
}

.material-card-toggle:hover .material-card-chevron {
  color: rgb(var(--c-ink-soft));
}

.material-card-chevron.is-open {
  color: var(--mc-accent);
  transform: rotate(180deg);
}

.material-card-star {
  display: grid;
  width: 2.15rem;
  height: 2.15rem;
  flex: none;
  place-items: center;
  border-radius: 999px;
  transition: background var(--dur-base) var(--ease-soft), opacity var(--dur-base) var(--ease-soft);
}

.material-card-star:hover:not(:disabled) {
  background: rgb(var(--c-ink) / 0.06);
}

.material-card-star:disabled {
  cursor: wait;
  opacity: 0.55;
}

.material-card-quote {
  display: block;
  overflow-wrap: anywhere;
  color: rgb(var(--c-chinese));
  font-size: 0.85rem;
  line-height: 1.75;
}

.material-card-body {
  overflow: hidden;
  border-top: 1px dashed rgb(var(--c-chinese) / 0.2);
  margin: 0 1rem;
  padding: 0.8rem 0 0.8rem;
}

.material-card-foot {
  display: flex;
  justify-content: flex-end;
  margin-top: 0.85rem;
}

.material-card-collapse {
  display: inline-flex;
  min-height: 2rem;
  align-items: center;
  gap: 0.3rem;
  border: 1px solid var(--mc-line);
  border-radius: 999px;
  padding: 0 0.65rem;
  color: rgb(var(--c-ink-soft));
  font-size: 0.76rem;
  transition: background var(--dur-base) var(--ease-soft), border-color var(--dur-base) var(--ease-soft), color var(--dur-base) var(--ease-soft);
}

.material-card-collapse:hover {
  border-color: rgb(var(--c-ink) / 0.18);
  background: rgb(var(--c-ink) / 0.05);
  color: rgb(var(--c-ink));
}

.material-expand-enter-active {
  overflow: hidden;
  transition: opacity var(--dur-enter) var(--ease-soft), transform var(--dur-enter) var(--ease-soft), max-height 260ms var(--ease-soft);
}

.material-expand-leave-active {
  overflow: hidden;
  pointer-events: none;
  transition: opacity var(--dur-leave) var(--ease-soft), transform var(--dur-leave) var(--ease-soft), max-height 160ms var(--ease-soft);
}

.material-expand-enter-from {
  max-height: 0;
  opacity: 0;
  transform: translateY(-6px);
}

.material-expand-enter-to {
  max-height: 1200px;
}

.material-expand-leave-from {
  max-height: 1200px;
}

.material-expand-leave-to {
  max-height: 0;
  opacity: 0;
  transform: translateY(-4px);
}

@media (max-width: 639px) {
  .material-card-head {
    padding: 0.65rem 0.65rem 0.65rem 0.8rem;
  }

  .material-card-toggle {
    gap: 0.5rem;
  }

  .material-card-body {
    margin-right: 0.8rem;
    margin-left: 0.8rem;
    padding-right: 0;
    padding-left: 0;
  }
}

@media (prefers-reduced-motion: reduce) {
  .material-compact-card,
  .material-card-chevron,
  .material-card-star,
  .material-card-collapse,
  .material-expand-enter-active,
  .material-expand-leave-active {
    transition: none !important;
  }

  .material-expand-enter-from,
  .material-expand-leave-to {
    max-height: none !important;
    transform: none !important;
  }

  .material-expand-enter-to,
  .material-expand-leave-from {
    max-height: none !important;
  }
}
</style>
