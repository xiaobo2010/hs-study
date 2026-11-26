export interface EditorDraft {
  title: string
  content: string
  sourceNote: string
  at: number
}

export const EDITOR_DRAFTS_KEY = 'hs-study-library-editor-drafts'
const MAX_ENTRIES = 40
const MAX_CONTENT = 100000
const MAX_TITLE = 200

type DraftMap = Record<string, EditorDraft>

function clampText(value: unknown, max: number): string {
  return typeof value === 'string' ? value.slice(0, max) : ''
}

function readMap(): DraftMap {
  try {
    const raw = typeof localStorage === 'undefined' ? null : localStorage.getItem(EDITOR_DRAFTS_KEY)
    if (raw === null) return {}
    const parsed: unknown = JSON.parse(raw)
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) return {}
    const entries = Object.entries(parsed as Record<string, unknown>)
      .map(([key, value]): [string, EditorDraft] | null => {
        if (typeof value !== 'object' || value === null) return null
        const rec = value as Record<string, unknown>
        if (typeof rec.content !== 'string') return null
        return [key, {
          title: clampText(rec.title, MAX_TITLE),
          content: clampText(rec.content, MAX_CONTENT),
          sourceNote: clampText(rec.sourceNote, 500),
          at: typeof rec.at === 'number' && Number.isFinite(rec.at) ? rec.at : 0,
        }]
      })
      .filter((entry): entry is [string, EditorDraft] => entry !== null)
      .sort((a, b) => b[1].at - a[1].at)
      .slice(0, MAX_ENTRIES)
    return Object.fromEntries(entries)
  } catch {
    return {}
  }
}

function writeMap(map: DraftMap): boolean {
  try {
    const entries = Object.entries(map)
      .map(([key, draft]): [string, EditorDraft] => [key, {
        title: clampText(draft.title, MAX_TITLE),
        content: clampText(draft.content, MAX_CONTENT),
        sourceNote: clampText(draft.sourceNote, 500),
        at: draft.at,
      }])
      .sort((a, b) => b[1].at - a[1].at)
      .slice(0, MAX_ENTRIES)
    localStorage.setItem(EDITOR_DRAFTS_KEY, JSON.stringify(Object.fromEntries(entries)))
    return true
  } catch {
    return false
  }
}

export function draftKey(owner: string, id: string): string {
  return `${owner}::${id}`
}

export function loadDraft(owner: string, id: string): EditorDraft | null {
  return readMap()[draftKey(owner, id)] ?? null
}

export function storeDraft(owner: string, id: string, draft: { title: string; content: string; sourceNote: string }): boolean {
  const map = readMap()
  map[draftKey(owner, id)] = { ...draft, at: Date.now() }
  return writeMap(map)
}

export function clearDraft(owner: string, id: string): boolean {
  const map = readMap()
  delete map[draftKey(owner, id)]
  return writeMap(map)
}

export function clearEditorDraftStore(): boolean {
  try {
    localStorage.removeItem(EDITOR_DRAFTS_KEY)
    return true
  } catch {
    return false
  }
}
