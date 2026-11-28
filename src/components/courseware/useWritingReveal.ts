import { computed, onBeforeUnmount, ref, watch, type ComputedRef, type Ref } from 'vue'
import { createWritingTimeline, prefersReducedMotion } from './writingReveal'

export interface WritingReveal {
  cursor: ComputedRef<number>
  playing: Ref<boolean>
  done: ComputedRef<boolean>
  lineProgress: (fragment: number) => number
  visible: (fragment: number) => boolean
  shown: (fragment: number) => boolean
  clipStyle: (fragment: number) => Record<string, string> | null
  skip: () => void
  replay: () => void
}

export function useWritingReveal(
  pieces: () => string[],
  options: { reduced?: () => boolean } = {},
): WritingReveal {
  const reduced = options.reduced ?? prefersReducedMotion
  const timeline = createWritingTimeline(() => pieces().map((text) => text.length))
  const total = computed(() => pieces().length)
  const index = ref(0)
  const progress = ref(0)
  const playing = ref(false)
  const cursor = ref(-1)
  const signature = () => pieces().join('\u0000')
  let frame = 0
  let last = 0

  function sync() {
    const state = timeline.state()
    index.value = state.index
    progress.value = state.progress
    playing.value = state.playing
    cursor.value = timeline.cursor()
  }

  function stopFrame() {
    if (frame) cancelAnimationFrame(frame)
    frame = 0
    last = 0
  }

  function tick(now: number) {
    if (!last) last = now
    const delta = Math.min(120, now - last)
    last = now
    timeline.advance(delta)
    sync()
    if (timeline.state().playing) frame = requestAnimationFrame(tick)
    else frame = 0
  }

  function skip() {
    stopFrame()
    timeline.skip()
    sync()
  }

  function replay() {
    stopFrame()
    timeline.replay()
    sync()
    if (reduced() || !timeline.state().playing) {
      skip()
      return
    }
    frame = requestAnimationFrame(tick)
  }

  watch(signature, () => replay(), { immediate: true })

  onBeforeUnmount(stopFrame)

  function visible(fragment: number) {
    return fragment <= index.value
  }

  function shown(fragment: number) {
    return fragment < index.value || index.value >= total.value
  }

  function clipStyle(fragment: number): Record<string, string> | null {
    if (index.value >= total.value || fragment < index.value) return null
    const hidden = fragment > index.value ? 1 : 1 - progress.value
    const inset = Math.max(0, Math.min(100, hidden * 100))
    return { clipPath: `inset(-15% ${inset.toFixed(2)}% -15% -2%)` }
  }

  function lineProgress(fragment: number) {
    if (index.value >= total.value || fragment < index.value) return 1
    return fragment > index.value ? 0 : progress.value
  }

  return {
    cursor: computed(() => cursor.value),
    playing,
    done: computed(() => index.value >= total.value),
    lineProgress,
    visible,
    shown,
    clipStyle,
    skip,
    replay,
  }
}
