import { computed, ref, type Ref } from 'vue'

export interface CursorPage<T> {
  items: T[]
  nextCursor: string | null
}

export interface CursorList<T> {
  rows: Ref<T[]>
  loading: Ref<boolean>
  loadingMore: Ref<boolean>
  loadError: Ref<boolean>
  moreError: Ref<boolean>
  hasMore: Ref<boolean>
  reload: () => Promise<void>
  loadMore: () => Promise<void>
}

export function useCursorList<T>(
  fetchPage: (params: { cursor?: string; limit?: number }) => Promise<CursorPage<T>>,
  limit = 20,
): CursorList<T> {
  const rows = ref<T[]>([]) as Ref<T[]>
  const loading = ref(true)
  const loadingMore = ref(false)
  const loadError = ref(false)
  const moreError = ref(false)
  const nextCursor = ref<string | null>(null)
  const hasMore = computed(() => nextCursor.value !== null)
  let seq = 0

  async function load(reset: boolean): Promise<void> {
    const token = ++seq
    if (reset) {
      loading.value = true
      loadError.value = false
    } else {
      loadingMore.value = true
      moreError.value = false
    }
    try {
      const page = await fetchPage(reset ? { limit } : { cursor: nextCursor.value ?? undefined, limit })
      if (token !== seq) return
      rows.value = reset ? page.items : [...rows.value, ...page.items]
      nextCursor.value = page.nextCursor
    } catch {
      if (token !== seq) return
      if (reset) {
        rows.value = []
        loadError.value = true
      } else {
        moreError.value = true
      }
    } finally {
      if (token === seq) {
        loading.value = false
        loadingMore.value = false
      }
    }
  }

  return {
    rows,
    loading,
    loadingMore,
    loadError,
    moreError,
    hasMore,
    reload: () => load(true),
    loadMore: () => load(false),
  }
}
