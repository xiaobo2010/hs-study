import { nextTick, onBeforeUnmount, ref, watch, type Ref } from 'vue'

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

export function useOverlay(open: Ref<boolean>, close: () => void) {
  const panel = ref<HTMLElement | null>(null)
  let restoreTo: HTMLElement | null = null
  let prevOverflow = ''

  function focusFirst() {
    void nextTick(() => {
      const el = panel.value
      if (!el) return
      const first = el.querySelector<HTMLElement>(FOCUSABLE)
      ;(first ?? el).focus()
    })
  }

  function onKeydown(e: KeyboardEvent) {
    if (e.key === 'Escape') {
      e.preventDefault()
      close()
      return
    }
    if (e.key !== 'Tab') return
    const el = panel.value
    if (!el) return
    const focusables = Array.from(el.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
      (n) => n.offsetParent !== null,
    )
    if (focusables.length === 0) {
      e.preventDefault()
      el.focus()
      return
    }
    const first = focusables[0]
    const last = focusables[focusables.length - 1]
    const active = document.activeElement
    const inside = active instanceof HTMLElement && el.contains(active)
    if (e.shiftKey) {
      if (!inside || active === first) {
        e.preventDefault()
        last.focus()
      }
    } else if (!inside || active === last) {
      e.preventDefault()
      first.focus()
    }
  }

  function teardown() {
    document.removeEventListener('keydown', onKeydown)
    document.documentElement.style.overflow = prevOverflow
  }

  watch(
    open,
    (v) => {
      if (v) {
        restoreTo = document.activeElement instanceof HTMLElement ? document.activeElement : null
        document.addEventListener('keydown', onKeydown)
        prevOverflow = document.documentElement.style.overflow
        document.documentElement.style.overflow = 'hidden'
        focusFirst()
      } else {
        teardown()
        restoreTo?.focus()
        restoreTo = null
      }
    },
    { immediate: true },
  )

  onBeforeUnmount(teardown)

  return panel
}
