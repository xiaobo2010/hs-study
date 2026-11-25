import { reactive } from 'vue'
import { ApiError, requestJson, requestJsonCached } from '@/api/client'
import type {
  WenshuCognition,
  WenshuDrill,
  WenshuEssay,
  WenshuFrame,
  WenshuLexiconItem,
  WenshuLibrary,
  WenshuMaterial,
  WenshuMe,
  WenshuMother,
  WenshuPassage,
  WenshuQuestion,
  WenshuDailyQuote,
} from './wenshuTypes'

const LIBRARY_PATH = '/api/v1/chinese/wenshu/library'
const CARDS_PATH = '/api/v1/chinese/wenshu/cards'
const ME_PATH = '/api/v1/chinese/wenshu/me'

type Raw = Record<string, unknown>

function asArray(value: unknown): unknown[] {
  return Array.isArray(value) ? value : []
}

function asRecord(value: unknown): Raw {
  return value && typeof value === 'object' ? value as Raw : {}
}

function str(value: unknown, fallback = ''): string {
  return typeof value === 'string' ? value : fallback
}

function num(value: unknown, fallback = 0): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback
}

function strList(value: unknown): string[] {
  return asArray(value).filter((x): x is string => typeof x === 'string')
}

function pickEssay(raw: unknown): WenshuEssay {
  const r = asRecord(raw)
  return {
    ...r,
    id: str(r.id),
    title: str(r.title),
    theme: str(r.theme) || undefined,
    themes: strList(r.themes),
    exam: str(r.exam),
    questionId: str(r.qid ?? r.questionId),
    words: num(r.words),
    paras: strList(r.paras),
    intro: str(r.intro) || undefined,
    src: str(r.src ?? r.source) || undefined,
    score: str(r.score) || undefined,
    level: str(r.level) || undefined,
    blocks: asArray(r.blocks).map((b) => {
      const br = asRecord(b)
      return { ...br, text: str(br.text) || undefined, role: str(br.role), note: str(br.note) }
    }),
    comment: str(r.comment) || undefined,
    mine: r.mine === true || undefined,
  }
}

function pickPassage(raw: unknown): WenshuPassage {
  const r = asRecord(raw)
  return {
    ...r,
    id: str(r.id),
    text: str(r.text),
    themes: strList(r.themes),
    skill: strList(r.skill),
    frame: str(r.frame),
    hint: str(r.hint),
    source: str(r.source),
  }
}

function pickCard(raw: unknown): WenshuMaterial {
  const r = asRecord(raw)
  return {
    ...r,
    id: str(r.id),
    type: str(r.type),
    title: str(r.title),
    themes: strList(r.themes),
    tags: strList(r.tags),
    text: str(r.text),
    quote: str(r.quote) || undefined,
    usage: str(r.usage) || undefined,
    region: str(r.region) || undefined,
    era: str(r.era) || undefined,
    eraKey: str(r.eraKey) || undefined,
    eraOrder: typeof r.eraOrder === 'number' ? r.eraOrder : undefined,
    field: str(r.field) || undefined,
    explain: str(r.explain) || undefined,
    turn: str(r.turn) || undefined,
    case: str(r.case) || undefined,
    source: str(r.source ?? r.src) || undefined,
    mine: r.mine === true || undefined,
  }
}

function pickQuestion(raw: unknown): WenshuQuestion {
  const r = asRecord(raw)
  return {
    ...r,
    id: str(r.id),
    year: str(r.year),
    region: str(r.region),
    type: str(r.type),
    material: str(r.material),
    keywords: strList(r.keywords),
    angles: strList(r.angles),
    tips: str(r.tips),
    mother: str(r.mother),
    source: str(r.source ?? r.src) || undefined,
    edited: r.edited === true || undefined,
    mine: r.mine === true || undefined,
  }
}

function pickFrame(raw: unknown): WenshuFrame {
  const r = asRecord(raw)
  return {
    id: str(r.id),
    cat: str(r.cat),
    name: str(r.name),
    template: str(r.template),
    example: str(r.example),
    use: str(r.use),
  }
}

function pickMother(raw: unknown): WenshuMother {
  const r = asRecord(raw)
  return { id: str(r.id), name: str(r.name), short: str(r.short), desc: str(r.desc) }
}

function pickLexicon(raw: unknown): WenshuLexiconItem {
  const r = asRecord(raw)
  return {
    w: str(r.w),
    cat: str(r.cat),
    gloss: str(r.gloss),
    bad: str(r.bad),
    good: str(r.good),
    note: str(r.note),
  }
}

function pickDrill(raw: unknown): WenshuDrill {
  const r = asRecord(raw)
  return {
    id: str(r.id),
    plain: str(r.plain),
    words: strList(r.words),
    skill: str(r.skill),
    cardIds: strList(r.cards ?? r.cardIds),
    demo: str(r.demo),
    why: str(r.why),
    miss: str(r.miss),
  }
}

function pickQuote(raw: unknown): WenshuDailyQuote {
  const r = asRecord(raw)
  return { k: str(r.k), t: str(r.t), a: str(r.a), s: str(r.s), n: str(r.n) }
}

function pickCognition(raw: unknown): WenshuCognition | null {
  const r = asRecord(raw)
  if (!Object.keys(r).length) return null
  return {
    intro: str(r.intro),
    score_model: asArray(r.score_model).map((x) => {
      const sr = asRecord(x)
      return { name: str(sr.name), score: str(sr.score), items: strList(sr.items) }
    }),
    dimensions: asArray(r.dimensions).map((x) => {
      const dr = asRecord(x)
      return {
        name: str(dr.name),
        claim: str(dr.claim),
        evidence: str(dr.evidence),
        howto: strList(dr.howto),
        trap: str(dr.trap),
      }
    }),
    material_craft: strList(r.material_craft),
    deductions: asArray(r.deductions).map((x) => {
      const dr = asRecord(x)
      return { name: str(dr.name), case: str(dr.case), fix: str(dr.fix) }
    }),
    upgrade_path: asArray(r.upgrade_path).map((x) => {
      const ur = asRecord(x)
      return { stage: str(ur.stage), action: str(ur.action) }
    }),
  }
}

export async function fetchWenshuLibrary(): Promise<WenshuLibrary> {
  const raw = asRecord(await requestJsonCached<Raw>(LIBRARY_PATH, { ttlMs: 30 * 60_000, key: 'wenshu-library' }))
  return {
    revision: str(raw.revision),
    material: str(raw.material),
    units: strList(raw.units),
    essays: asArray(raw.essays).map(pickEssay),
    passages: asArray(raw.passages).map(pickPassage),
    cards: asArray(raw.cards ?? raw.materials).map(pickCard),
    questions: asArray(raw.questions).map(pickQuestion),
    frames: asArray(raw.frames).map(pickFrame),
    mothers: asArray(raw.mothers).map(pickMother),
    lexicon: asArray(raw.lexicon).map(pickLexicon),
    lexcats: strList(raw.lexcats),
    drills: asArray(raw.drills ?? raw.langup).map(pickDrill),
    quotes: asArray(raw.quotes ?? raw.daily).map(pickQuote),
    cognition: pickCognition(raw.cognition),
  }
}

export interface WenshuCardsQuery {
  q?: string
  type?: string
  theme?: string
  cursor?: string
  limit?: number
}

export interface WenshuCardsPage {
  items: WenshuMaterial[]
  nextCursor: string | null
}

export async function fetchWenshuCards(query: WenshuCardsQuery = {}): Promise<WenshuCardsPage> {
  const params = new URLSearchParams()
  if (query.q) params.set('q', query.q)
  if (query.type) params.set('type', query.type)
  if (query.theme) params.set('theme', query.theme)
  if (query.cursor) params.set('cursor', query.cursor)
  params.set('limit', String(query.limit ?? 20))
  const raw = asRecord(await requestJson<Raw>(`${CARDS_PATH}?${params.toString()}`))
  return {
    items: asArray(raw.items).map(pickCard),
    nextCursor: typeof raw.nextCursor === 'string' && raw.nextCursor ? raw.nextCursor : null,
  }
}

export interface WenshuMeResult {
  me: WenshuMe
  version: number
}

function pickMe(raw: unknown): WenshuMe {
  const outer = asRecord(raw)
  const src = { ...asRecord(outer.me ?? outer) }
  delete src.version
  delete src.me
  const r = src
  const drafts = asRecord(r.drafts)
  const practice = asRecord(r.practice)
  const langup = asRecord(r.langup)
  return {
    ...r,
    fav: strList(r.fav),
    myCards: asArray(r.myCards).map(pickCard),
    myEssays: asArray(r.myEssays).map(pickEssay),
    myPassages: asArray(r.myPassages).map((x) => {
      const p = asRecord(x)
      const rev = asRecord(p.rev)
      return {
        ...pickPassage(x),
        at: num(p.at),
        rev: Object.keys(rev).length
          ? { ...rev, t: str(rev.t), at: num(rev.at), kind: str(rev.kind), notes: strList(rev.notes) }
          : null,
        prev: str(p.prev) || undefined,
      }
    }),
    notes: asRecord(r.notes) as Record<string, string>,
    drafts: {
      ...drafts,
      rewrite: str(drafts.rewrite),
      parse: str(drafts.parse),
      practiceClaims: asRecord(drafts.practiceClaims) as Record<string, string>,
      practiceBlocks: asRecord(drafts.practiceBlocks) as Record<string, Record<string, string>>,
      questionDrafts: asRecord(drafts.questionDrafts) as Record<string, string>,
      langupDrafts: asRecord(drafts.langupDrafts) as Record<string, string>,
      passNotes: asRecord(drafts.passNotes) as Record<string, string>,
    },
    practice: {
      ...practice,
      mother: str(practice.mother),
      questionId: str(practice.questionId ?? practice.qid),
      claim: str(practice.claim),
      cardId: str(practice.cardId ?? practice.matId),
    },
    questionEdits: Object.fromEntries(
      Object.entries(asRecord(r.questionEdits)).map(([k, v]) => [k, pickQuestion(v)]),
    ),
    langup: {
      ...langup,
      idx: num(langup.idx),
      touched: typeof langup.touched === 'number' ? langup.touched : undefined,
      draft: asRecord(langup.draft) as Record<string, string>,
      seen: strList(langup.seen),
      hist: asRecord(langup.hist) as Record<string, { t: string; at: number }[]>,
      marks: asRecord(langup.marks) as WenshuMe['langup']['marks'],
      star: asArray(langup.star).map((x) => {
        const sr = asRecord(x)
        return { ...sr, id: str(sr.id), i: num(sr.i), t: str(sr.t), at: num(sr.at) }
      }),
      tab: str(langup.tab) === 'lex' ? 'lex' : 'drill',
    },
    read: strList(r.read),
    updatedAt: str(r.updatedAt) || undefined,
  }
}

export function emptyWenshuMe(): WenshuMe {
  return {
    fav: [],
    myCards: [],
    myEssays: [],
    myPassages: [],
    notes: {},
    drafts: {
      rewrite: '',
      parse: '',
      practiceClaims: {},
      practiceBlocks: {},
      questionDrafts: {},
      langupDrafts: {},
      passNotes: {},
    },
    practice: { mother: '', questionId: '', claim: '', cardId: '' },
    questionEdits: {},
    langup: { idx: 0, draft: {}, seen: [], hist: {}, marks: {}, star: [], tab: 'drill' },
    read: [],
  }
}

export async function fetchWenshuMe(): Promise<WenshuMeResult> {
  const raw = asRecord(await requestJson<Raw>(ME_PATH))
  return { me: pickMe(raw.me ?? raw), version: num(raw.version) }
}

export class WenshuMeConflictError extends Error {
  constructor() {
    super('我的数据已被其他页面更新')
    this.name = 'WenshuMeConflictError'
  }
}

export async function saveWenshuMe(version: number, me: WenshuMe): Promise<WenshuMeResult> {
  try {
    const raw = asRecord(await requestJson<Raw>(ME_PATH, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ version, ...me }),
    }))
    return { me: pickMe(raw.me ?? raw), version: num(raw.version, version + 1) }
  } catch (err) {
    if (err instanceof ApiError && err.status === 409) throw new WenshuMeConflictError()
    throw err
  }
}

const libraryState = reactive({
  data: null as WenshuLibrary | null,
  loading: false,
  error: '',
  loaded: false,
})

let inflight: Promise<void> | null = null

export function resetWenshuLibrary(): void {
  libraryState.data = null
  libraryState.loading = false
  libraryState.error = ''
  libraryState.loaded = false
  inflight = null
}

export function useWenshuLibrary() {
  function reload(): Promise<void> {
    libraryState.loading = true
    libraryState.error = ''
    inflight = fetchWenshuLibrary()
      .then((lib) => {
        libraryState.data = lib
        libraryState.loaded = true
      })
      .catch((err: unknown) => {
        libraryState.error = err instanceof ApiError ? `${err.message}（${err.code}）` : err instanceof Error ? err.message : String(err)
      })
      .finally(() => {
        libraryState.loading = false
        inflight = null
      })
    return inflight
  }

  function ensure(): Promise<void> {
    if (libraryState.loaded || inflight) return inflight ?? Promise.resolve()
    return reload()
  }

  return { state: libraryState, reload, ensure }
}

export async function searchWenshuCards(q: string, limit = 8): Promise<WenshuMaterial[]> {
  try {
    const page = await fetchWenshuCards({ q, limit })
    return page.items
  } catch {
    return []
  }
}

const MATERIAL_MATCHES_PATH = '/api/v1/chinese/wenshu/material-matches'

export const MATERIAL_MATCH_TEXT_LIMIT = 500

export type MaterialMatchScope = 'all' | 'personal' | 'public'

export type MaterialScopeStatus =
  | 'ok'
  | 'unconfigured'
  | 'model_mismatch'
  | 'index_empty'
  | 'pending'
  | 'unavailable'
  | 'not_requested'

export interface WenshuMaterialMatch {
  materialId: string
  scope: string
  matchedBy: string
  title: string
  type: string
  snippet: string
  source: string
  verification: string
  denseScore: number | null
  rerankScore: number | null
}

export interface WenshuMaterialMatchMeta {
  degraded: boolean
  degradedReason: string | null
  personalStatus: string
  publicStatus: string
}

export interface WenshuMaterialMatchResult {
  matches: WenshuMaterialMatch[]
  meta: WenshuMaterialMatchMeta
}

export interface WenshuMaterialMatchQuery {
  text: string
  scope?: MaterialMatchScope
  limit?: number
}

function idStr(value: unknown): string {
  if (typeof value === 'string') return value
  if (typeof value === 'number' && Number.isFinite(value)) return String(value)
  return ''
}

function scoreOr(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

function pickMatch(raw: unknown): WenshuMaterialMatch {
  const r = asRecord(raw)
  return {
    materialId: idStr(r.materialId ?? r.id),
    scope: str(r.scope),
    matchedBy: str(r.matchedBy),
    title: str(r.title),
    type: str(r.type),
    snippet: str(r.snippet),
    source: str(r.source ?? r.src),
    verification: str(r.verification),
    denseScore: scoreOr(r.denseScore),
    rerankScore: scoreOr(r.rerankScore),
  }
}

function pickMatchMeta(raw: unknown): WenshuMaterialMatchMeta {
  const r = asRecord(raw)
  return {
    degraded: r.degraded === true,
    degradedReason: str(r.degradedReason) || null,
    personalStatus: str(r.personalStatus, 'not_requested'),
    publicStatus: str(r.publicStatus, 'not_requested'),
  }
}

export async function fetchWenshuMaterialMatches(query: WenshuMaterialMatchQuery): Promise<WenshuMaterialMatchResult> {
  const text = String(query.text || '').slice(0, MATERIAL_MATCH_TEXT_LIMIT)
  const scope: MaterialMatchScope = query.scope === 'personal' || query.scope === 'public' ? query.scope : 'all'
  const limit = Math.min(10, Math.max(1, Math.floor(query.limit ?? 8)))
  const raw = asRecord(await requestJson<Raw>(MATERIAL_MATCHES_PATH, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, scope, limit }),
  }))
  return {
    matches: asArray(raw.matches).map(pickMatch),
    meta: pickMatchMeta(raw.meta),
  }
}
