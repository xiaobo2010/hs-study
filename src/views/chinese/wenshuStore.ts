import { reactive } from 'vue'
import { useAuthStore } from '@/stores/auth'
import { emptyWenshuMe, fetchWenshuMe, resetWenshuLibrary, saveWenshuMe, WenshuMeConflictError } from './wenshuApi'
import { mergeFlowDocs, normalizeFlowDocs } from './compositionFlow'
import type { WenshuHandoff, WenshuLangupStar, WenshuMe } from './wenshuTypes'

export const wenshuToast = reactive({ message: '', on: false })

let toastTimer: ReturnType<typeof setTimeout> | null = null

export function showToast(message: string): void {
  wenshuToast.message = message
  wenshuToast.on = true
  if (toastTimer) clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { wenshuToast.on = false }, 2200)
}

export async function copyText(text: string, tip = '已复制'): Promise<void> {
  const value = String(text || '')
  if (!value) {
    showToast('还没有内容')
    return
  }
  try {
    await navigator.clipboard.writeText(value)
    showToast(tip)
  } catch {
    const ta = document.createElement('textarea')
    ta.value = value
    ta.style.position = 'fixed'
    ta.style.opacity = '0'
    document.body.appendChild(ta)
    ta.select()
    try {
      document.execCommand('copy')
      showToast(tip)
    } catch {
      showToast('复制失败，请手动选择')
    }
    document.body.removeChild(ta)
  }
}

export const meState = reactive({
  me: emptyWenshuMe() as WenshuMe,
  version: 0,
  loading: false,
  loaded: false,
  saving: false,
  error: '',
  conflict: false,
  dirty: false,
})

let identityKey: string | null = null
let generation = 0
let fetchedOnce = false
let earlyEdits = false
let dirtySeq = 0
let saveTimer: ReturnType<typeof setTimeout> | null = null
let inflight: Promise<void> | null = null
let savePromise: Promise<void> | null = null

function currentIdentity(): { key: string; settled: boolean } {
  try {
    const auth = useAuthStore() as { user: { id: string } | null; loaded?: boolean }
    const user = auth.user
    return { key: user ? `user:${user.id}` : 'anonymous', settled: auth.loaded !== false }
  } catch {
    return { key: 'unknown', settled: true }
  }
}

function cloneMe(me: WenshuMe): WenshuMe {
  return JSON.parse(JSON.stringify(me)) as WenshuMe
}

function replaceMe(next: WenshuMe): void {
  const cur = meState.me as unknown as Record<string, unknown>
  Object.keys(cur).forEach((k) => { delete cur[k] })
  Object.assign(cur, next)
}

function resetMe(nextKey: string): void {
  generation++
  identityKey = nextKey
  fetchedOnce = false
  earlyEdits = false
  dirtySeq = 0
  if (saveTimer) {
    clearTimeout(saveTimer)
    saveTimer = null
  }
  inflight = null
  savePromise = null
  replaceMe(emptyWenshuMe())
  meState.version = 0
  meState.loaded = false
  meState.loading = false
  meState.saving = false
  meState.error = ''
  meState.conflict = false
  meState.dirty = false
  resetWenshuLibrary()
}

function checkIdentity(): void {
  const { key, settled } = currentIdentity()
  if (!settled) return
  if (identityKey === null) {
    identityKey = key
    return
  }
  if (key === identityKey) return
  if (!fetchedOnce) {
    identityKey = key
    return
  }
  resetMe(key)
}

function canPush(): boolean {
  return fetchedOnce && !meState.conflict
}

function mergeById<T extends { id: string }>(base: T[], extra: T[]): T[] {
  const out = base.slice()
  extra.forEach((item) => {
    if (!item || typeof item.id !== 'string') return
    const idx = out.findIndex((x) => x.id === item.id)
    if (idx >= 0) out[idx] = { ...out[idx], ...item }
    else out.push(item)
  })
  return out
}

function dedupeStars(items: WenshuLangupStar[]): WenshuLangupStar[] {
  const seen = new Set<string>()
  return items.filter((item) => {
    const key = `${item.id}:${item.i}`
    if (seen.has(key)) return false
    seen.add(key)
    return true
  })
}

function mergeDocs(server: WenshuMe, local: WenshuMe): WenshuMe {
  const pickStr = (a: string, b: string) => (b.trim() ? b : a)
  return {
    ...server,
    ...local,
    fav: Array.from(new Set([...server.fav, ...local.fav])),
    myCards: mergeById(server.myCards, local.myCards),
    myEssays: mergeById(server.myEssays, local.myEssays),
    myPassages: mergeById(server.myPassages, local.myPassages),
    notes: { ...server.notes, ...local.notes },
    drafts: {
      ...server.drafts,
      ...local.drafts,
      rewrite: pickStr(server.drafts.rewrite, local.drafts.rewrite),
      parse: pickStr(server.drafts.parse, local.drafts.parse),
      practiceClaims: { ...server.drafts.practiceClaims, ...local.drafts.practiceClaims },
      practiceBlocks: { ...server.drafts.practiceBlocks, ...local.drafts.practiceBlocks },
      questionDrafts: { ...server.drafts.questionDrafts, ...local.drafts.questionDrafts },
      langupDrafts: { ...server.drafts.langupDrafts, ...local.drafts.langupDrafts },
      passNotes: { ...server.drafts.passNotes, ...local.drafts.passNotes },
      flowDocs: mergeFlowDocs(server.drafts.flowDocs ?? {}, local.drafts.flowDocs ?? {}),
    },
    practice: {
      ...server.practice,
      ...local.practice,
      mother: pickStr(server.practice.mother, local.practice.mother),
      questionId: pickStr(server.practice.questionId, local.practice.questionId),
      claim: pickStr(server.practice.claim, local.practice.claim),
      cardId: pickStr(server.practice.cardId, local.practice.cardId),
    },
    questionEdits: { ...server.questionEdits, ...local.questionEdits },
    langup: {
      ...server.langup,
      ...local.langup,
      idx: local.langup.touched ? local.langup.idx : server.langup.idx,
      draft: { ...server.langup.draft, ...local.langup.draft },
      seen: Array.from(new Set([...server.langup.seen, ...local.langup.seen])),
      hist: { ...server.langup.hist, ...local.langup.hist },
      marks: { ...server.langup.marks, ...local.langup.marks },
      star: dedupeStars([...local.langup.star, ...server.langup.star]),
    },
    read: Array.from(new Set([...server.read, ...local.read])),
  }
}

async function pushSnapshot(gen: number, seq: number, snapshot: WenshuMe, version: number): Promise<void> {
  meState.saving = true
  try {
    const result = await saveWenshuMe(version, snapshot)
    if (gen !== generation) return
    meState.version = result.version
    meState.conflict = false
    if (dirtySeq === seq) {
      replaceMe(result.me)
      meState.dirty = false
      meState.error = ''
    }
  } catch (err) {
    if (gen !== generation) return
    if (err instanceof WenshuMeConflictError) {
      meState.conflict = true
    } else {
      meState.error = err instanceof Error ? err.message : String(err)
    }
  } finally {
    if (gen === generation) {
      meState.saving = false
      if (dirtySeq !== seq && canPush() && !meState.saving) void enqueueSave()
    }
  }
}

function enqueueSave(): Promise<void> {
  if (meState.saving || !canPush()) return savePromise ?? Promise.resolve()
  const gen = generation
  const seq = dirtySeq
  const promise = pushSnapshot(gen, seq, cloneMe(meState.me), meState.version)
  savePromise = promise
  void promise.finally(() => {
    if (savePromise === promise) savePromise = null
  })
  return promise
}

function scheduleSave(): void {
  checkIdentity()
  dirtySeq++
  meState.dirty = true
  if (!canPush()) {
    if (!fetchedOnce) earlyEdits = true
    return
  }
  if (saveTimer) clearTimeout(saveTimer)
  saveTimer = setTimeout(() => {
    saveTimer = null
    void enqueueSave()
  }, 800)
}

export function mutateMe(fn: (me: WenshuMe) => void): void {
  checkIdentity()
  fn(meState.me)
  scheduleSave()
}

function asRec(value: unknown): Record<string, unknown> {
  return value && typeof value === 'object' ? value as Record<string, unknown> : {}
}

function asArr(value: unknown): unknown[] {
  return Array.isArray(value) ? value : []
}

function asStr(v: unknown): string {
  return typeof v === 'string' ? v : ''
}

function asStrList(value: unknown): string[] {
  return asArr(value).filter((x): x is string => typeof x === 'string')
}

export function mergeBackup(raw: unknown): boolean {
  const obj = asRec(raw)
  const drafts = asRec(obj.drafts)
  const practice = asRec(obj.practice)
  const langup = asRec(obj.langup)
  const cards = asArr(obj.myCards).map((x) => asRec(x)) as unknown as WenshuMe['myCards']
  const essays = asArr(obj.myEssays).map((x) => {
    const r = asRec(x)
    return {
      ...r,
      themes: asStrList(r.themes),
      paras: asStrList(r.paras),
    }
  }) as unknown as WenshuMe['myEssays']
  const passages = asArr(obj.myPassages).map((x) => {
    const r = asRec(x)
    return {
      ...r,
      themes: asStrList(r.themes),
      skill: asStrList(r.skill),
    }
  }) as unknown as WenshuMe['myPassages']
  const notes = asRec(obj.notes) as Record<string, string>
  const passNotes = asRec(drafts.passNotes) as Record<string, string>
  const questionDrafts = asRec(drafts.questionDrafts) as Record<string, string>
  const rewrite = asStr(drafts.rewrite)
  const parse = asStr(drafts.parse)
  const questionEdits = asRec(obj.questionEdits)
  const fav = asStrList(obj.fav)
  const read = asStrList(obj.read)
  const flowDocs = normalizeFlowDocs(drafts.flowDocs)

  const anyContent = cards.length || essays.length || passages.length
    || Object.keys(notes).length || Object.keys(passNotes).length
    || Object.keys(questionDrafts).length || Object.keys(questionEdits).length
    || rewrite || parse || Object.keys(langup).length || Object.keys(practice).length
    || Object.keys(flowDocs).length
  if (!anyContent) return false

  mutateMe((me) => {
    me.myCards = mergeById(me.myCards, cards)
    me.myEssays = mergeById(me.myEssays, essays)
    me.myPassages = mergeById(me.myPassages, passages)
    Object.assign(me.notes, notes)
    Object.assign(me.drafts.passNotes, passNotes)
    Object.assign(me.drafts.questionDrafts, questionDrafts)
    if (rewrite) me.drafts.rewrite = rewrite
    if (parse) me.drafts.parse = parse
    me.fav = Array.from(new Set([...me.fav, ...fav]))
    me.read = Array.from(new Set([...me.read, ...read]))
    Object.entries(questionEdits).forEach(([id, value]) => {
      if (id) me.questionEdits[id] = { ...asRec(value), id } as WenshuMe['questionEdits'][string]
    })
    me.drafts.flowDocs = mergeFlowDocs(me.drafts.flowDocs ?? {}, flowDocs)
    if (Object.keys(practice).length) {
      me.practice.mother = asStr(practice.mother) || me.practice.mother
      me.practice.questionId = asStr(practice.questionId) || me.practice.questionId
      me.practice.claim = asStr(practice.claim) || me.practice.claim
      me.practice.cardId = asStr(practice.cardId) || me.practice.cardId
    }
    if (Object.keys(langup).length) {
      me.langup.draft = { ...me.langup.draft, ...asRec(langup.draft) as Record<string, string> }
      me.langup.seen = Array.from(new Set([...me.langup.seen, ...asStrList(langup.seen)]))
      const hist = asRec(langup.hist)
      Object.entries(hist).forEach(([id, list]) => {
        const entries = asArr(list)
          .map((entry) => asRec(entry))
          .filter((entry) => typeof entry.t === 'string')
          .map((entry) => ({
            t: asStr(entry.t),
            at: typeof entry.at === 'number' ? entry.at : Date.now(),
            genre: asStr(entry.genre) || undefined,
            practiceId: asStr(entry.practiceId) || undefined,
          }))
        if (entries.length) me.langup.hist[id] = [entries[entries.length - 1]!]
      })
      me.langup.marks = { ...me.langup.marks, ...asRec(langup.marks) as WenshuMe['langup']['marks'] }
      const stars = asArr(langup.star).map((entry) => {
        const r = asRec(entry)
        return {
          id: asStr(r.id),
          i: typeof r.i === 'number' ? r.i : 0,
          t: asStr(r.t),
          at: typeof r.at === 'number' ? r.at : Date.now(),
          genre: asStr(r.genre) || undefined,
          practiceId: asStr(r.practiceId) || undefined,
        }
      }).filter((entry) => entry.id)
      if (stars.length) me.langup.star = dedupeStars([...stars, ...me.langup.star])
    }
  })
  return true
}

function ensureLoaded(): Promise<void> {
  checkIdentity()
  if (fetchedOnce || inflight) return inflight ?? Promise.resolve()
  const gen = generation
  meState.loading = true
  inflight = fetchWenshuMe()
    .then((result) => {
      if (gen !== generation) return
      fetchedOnce = true
      meState.version = result.version
      if (earlyEdits) {
        replaceMe(mergeDocs(result.me, meState.me))
        meState.dirty = true
        void enqueueSave()
      } else {
        replaceMe(result.me)
        meState.dirty = false
      }
      meState.loaded = true
      meState.error = ''
    })
    .catch((err: unknown) => {
      if (gen !== generation) return
      meState.error = err instanceof Error ? err.message : String(err)
    })
    .finally(() => {
      if (gen !== generation) return
      meState.loading = false
      inflight = null
    })
  return inflight
}

export async function flushWenshuMe(): Promise<boolean> {
  checkIdentity()
  const gen = generation
  if (saveTimer) {
    clearTimeout(saveTimer)
    saveTimer = null
  }
  if (!fetchedOnce) await ensureLoaded()
  for (let i = 0; i < 5 && gen === generation; i++) {
    checkIdentity()
    if (gen !== generation) break
    if (meState.conflict) break
    if (meState.saving) {
      await (savePromise ?? Promise.resolve())
      continue
    }
    if (!meState.dirty || !canPush()) break
    await enqueueSave()
    if (meState.error) break
  }
  if (gen !== generation) return false
  return !meState.dirty && !meState.error && !meState.conflict
}

export function useWenshuMe() {
  function mutate(fn: (me: WenshuMe) => void): void {
    mutateMe(fn)
  }

  async function overwriteWithLocal(): Promise<void> {
    checkIdentity()
    const gen = generation
    meState.error = ''
    try {
      const latest = await fetchWenshuMe()
      if (gen !== generation) return
      meState.version = latest.version
      meState.conflict = false
      const seq = dirtySeq
      await pushSnapshot(gen, seq, cloneMe(meState.me), meState.version)
    } catch (err) {
      if (gen !== generation) return
      meState.error = err instanceof Error ? err.message : String(err)
    }
  }

  async function useRemoteDiscardLocal(): Promise<void> {
    if (meState.dirty && !window.confirm('放弃本地未保存的修改，改用远端版本？建议先导出备份。')) return
    checkIdentity()
    resetMe(identityKey ?? currentIdentity().key)
    meState.error = ''
    await ensureLoaded()
  }

  return { state: meState, me: meState.me, ensure: ensureLoaded, mutate, overwriteWithLocal, useRemoteDiscardLocal }
}

let handoff: WenshuHandoff | null = null

export function setHandoff(next: WenshuHandoff): void {
  handoff = next
}

export function takeHandoff(target?: WenshuHandoff['target']): WenshuHandoff | null {
  if (!handoff) return null
  if (target && handoff.target !== target) return null
  const value = handoff
  handoff = null
  return value
}

export function fmtDay(ts: number): string {
  const d = new Date(ts || Date.now())
  const z = (n: number) => (n < 10 ? '0' + n : String(n))
  return d.getMonth() + 1 + '-' + z(d.getDate()) + ' ' + z(d.getHours()) + ':' + z(d.getMinutes())
}
