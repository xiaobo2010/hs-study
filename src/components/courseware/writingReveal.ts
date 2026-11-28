export function prefersReducedMotion(): boolean {
  return typeof window !== 'undefined' && typeof window.matchMedia === 'function'
    && window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

export interface WritingTimelineState {
  index: number
  progress: number
  playing: boolean
}

export interface WritingTimeline {
  state: () => WritingTimelineState
  count: () => number
  start: () => void
  advance: (ms: number) => WritingTimelineState
  skip: () => void
  replay: () => void
  visible: (index: number) => boolean
  shown: (index: number) => boolean
  cursor: () => number
  clipStyle: (index: number) => Record<string, string> | null
  lineProgress: (index: number) => number
}

export interface WritingTimelineOptions {
  gapMs?: number
  minFragmentMs?: number
  maxFragmentMs?: number
  maxTotalMs?: number
}

export function createWritingTimeline(
  weights: () => number[],
  options: WritingTimelineOptions = {},
): WritingTimeline {
  const gapMs = options.gapMs ?? 140
  const minFragmentMs = options.minFragmentMs ?? 360
  const maxFragmentMs = options.maxFragmentMs ?? 1000
  const maxTotalMs = options.maxTotalMs ?? 6500
  let index = 0
  let progress = 0
  let playing = false
  let pauseLeft = 0

  function count() {
    return weights().length
  }

  function natural(indexIn: number) {
    const weight = Math.max(0, weights()[indexIn] ?? 0)
    return Math.min(maxFragmentMs, minFragmentMs + weight * 10)
  }

  function scale() {
    const total = weights().reduce((sum, _weight, i) => sum + natural(i), 0)
      + gapMs * Math.max(0, count() - 1)
    return total > maxTotalMs ? maxTotalMs / total : 1
  }

  function duration(indexIn: number) {
    return Math.max(1, natural(indexIn) * scale())
  }

  function finish() {
    index = count()
    progress = 0
    pauseLeft = 0
    playing = false
  }

  function state(): WritingTimelineState {
    return { index, progress, playing }
  }

  function start() {
    if (index >= count()) return
    playing = true
  }

  function advance(ms: number): WritingTimelineState {
    if (!playing) return state()
    let rest = Math.max(0, ms)
    while (rest > 0) {
      if (index >= count()) {
        finish()
        break
      }
      if (pauseLeft > 0) {
        const use = Math.min(pauseLeft, rest)
        pauseLeft -= use
        rest -= use
        if (pauseLeft <= 0) {
          index += 1
          progress = 0
        }
        continue
      }
      const segment = duration(index)
      const remain = (1 - progress) * segment
      if (rest < remain) {
        progress = Math.min(1, progress + rest / segment)
        rest = 0
      } else {
        rest -= remain
        progress = 1
        pauseLeft = gapMs * scale()
      }
    }
    if (index >= count()) finish()
    return state()
  }

  function skip() {
    finish()
  }

  function replay() {
    index = 0
    progress = 0
    pauseLeft = 0
    playing = count() > 0
  }

  function visible(fragment: number) {
    return fragment <= index
  }

  function shown(fragment: number) {
    return fragment < index || index >= count()
  }

  function cursor() {
    return playing && index < count() ? index : -1
  }

  function clipStyle(fragment: number): Record<string, string> | null {
    if (index >= count() || fragment < index) return null
    const hidden = fragment > index ? 1 : 1 - progress
    const inset = Math.max(0, Math.min(100, hidden * 100))
    return { clipPath: `inset(-15% ${inset.toFixed(2)}% -15% -2%)` }
  }

  function lineProgress(fragment: number) {
    if (index >= count() || fragment < index) return 1
    return fragment > index ? 0 : progress
  }

  return { state, count, start, advance, skip, replay, visible, shown, cursor, clipStyle, lineProgress }
}
