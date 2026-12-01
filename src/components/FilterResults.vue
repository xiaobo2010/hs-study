<script setup lang="ts">
withDefaults(defineProps<{ tag?: 'div' | 'ul' | 'ol' | 'tbody' }>(), { tag: 'div' })
// Keep the result container and keyed items stable between filter changes.
type Box = { top: number; left: number; width: number; height: number }

// `enter` runs once every new item is in the DOM, so the stagger can follow
// reading order (Vue inserts new keyed nodes last-to-first).
function staggerEnter(el: Element): void {
  const node = el as HTMLElement
  const entering = Array.from(node.parentElement?.children ?? []).filter((n) => n.classList.contains('ws-filter-enter-active'))
  node.style.transitionDelay = `${Math.min(Math.max(entering.indexOf(node), 0), 6) * 28}ms`
}

function clearDelay(el: Element): void {
  const node = el as HTMLElement
  node.style.removeProperty('transition-delay')
}

// Snapshot every item once per update, before any of them is pinned:
// pinning one item reflows the grid and would skew the next measurement.
let boxes: Map<Element, Box> | null = null

function snapshot(parent: Element): Map<Element, Box> {
  if (boxes) return boxes
  const map = new Map<Element, Box>()
  for (const child of Array.from(parent.children)) {
    const n = child as HTMLElement
    map.set(n, { top: n.offsetTop, left: n.offsetLeft, width: n.offsetWidth, height: n.offsetHeight })
  }
  boxes = map
  queueMicrotask(() => { boxes = null })
  return map
}

// Pin a leaving item where it was, so the rest of the grid can slide over it.
function pinLeaving(el: Element): void {
  const node = el as HTMLElement
  if (node.tagName === 'TR') return
  const box = node.parentElement ? snapshot(node.parentElement).get(node) : undefined
  const { top, left, width, height } = box ?? { top: node.offsetTop, left: node.offsetLeft, width: node.offsetWidth, height: node.offsetHeight }
  node.style.position = 'absolute'
  node.style.top = `${top}px`
  node.style.left = `${left}px`
  node.style.width = `${width}px`
  node.style.height = `${height}px`
  node.style.margin = '0'
}
</script>

<template>
  <TransitionGroup
    :tag="tag"
    name="ws-filter"
    class="ws-filter-grid"
    appear
    @enter="staggerEnter"
    @after-enter="clearDelay"
    @enter-cancelled="clearDelay"
    @before-leave="pinLeaving"
  >
    <slot />
  </TransitionGroup>
</template>

<style>
/* Not scoped: the items come from the parent's slot. */
.ws-filter-grid {
  position: relative;
}

.ws-filter-move {
  transition: transform 260ms var(--ease-soft);
}

.ws-filter-enter-active {
  transition:
    opacity var(--dur-enter) var(--ease-soft),
    transform 260ms var(--ease-soft);
}

.ws-filter-leave-active {
  z-index: 0;
  transition:
    opacity var(--dur-leave) ease-out,
    transform var(--dur-leave) ease-out;
  pointer-events: none;
}

.ws-filter-enter-from {
  opacity: 0;
  transform: translateY(8px) scale(0.99);
}

.ws-filter-leave-to {
  opacity: 0;
  transform: scale(0.97);
}

@media (prefers-reduced-motion: reduce) {
  .ws-filter-move,
  .ws-filter-enter-active,
  .ws-filter-leave-active {
    transition: opacity var(--dur-fast) linear !important;
    transition-delay: 0s !important;
  }

  .ws-filter-enter-from,
  .ws-filter-leave-to {
    transform: none !important;
  }
}
</style>
