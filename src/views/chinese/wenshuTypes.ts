import type { FeedbackState, MindmapDoc } from './outlineMindmap'

export type WenshuMaterialType = 'person' | 'theory' | 'event' | 'quote' | 'poem'

export type WenshuParaMode = 'text' | 'slots' | 'transition'

export interface WenshuFlowPara {
  id: string
  mode: WenshuParaMode
  text: string
  slots: Record<string, string>
}

export interface WenshuFlowDoc {
  questionId: string
  topicText: string
  title: string
  claim: string
  outlineDraft: string
  outline: MindmapDoc
  outlineFeedback: FeedbackState | null
  intro: string
  paras: WenshuFlowPara[]
  outro: string
}

export interface WenshuFlowReviewSession<R = unknown> {
  review: R | null
  workId: number | null
  versionId: number | null
  savedId: string
  savedSnapshot: string
  savedCount: number
  stale: boolean
}

export interface WenshuMaterial {
  id: string
  type: WenshuMaterialType | string
  title: string
  themes: string[]
  tags?: string[]
  text: string
  quote?: string
  usage?: string
  region?: string
  era?: string
  eraKey?: string
  eraOrder?: number
  field?: string
  explain?: string
  turn?: string
  case?: string
  source?: string
  mine?: boolean
}

export interface WenshuPassage {
  id: string
  text: string
  themes: string[]
  skill: string[]
  frame: string
  hint: string
  source: string
}

export interface WenshuPassRevision {
  t: string
  at: number
  kind: string
  notes?: string[]
}

export interface WenshuMyPassage extends WenshuPassage {
  at: number
  rev?: WenshuPassRevision | null
  prev?: string
}

export interface WenshuQuestion {
  id: string
  year: string
  region: string
  type: string
  material: string
  keywords: string[]
  angles: string[]
  tips: string
  mother: string
  source?: string
  edited?: boolean
  mine?: boolean
}

export interface WenshuFrame {
  id: string
  cat: string
  name: string
  template: string
  example: string
  use: string
}

export interface WenshuMother {
  id: string
  name: string
  short: string
  desc: string
}

export interface WenshuLexiconItem {
  w: string
  cat: string
  gloss: string
  bad: string
  good: string
  note: string
}

export interface WenshuDrill {
  id: string
  plain: string
  words: string[]
  skill: string
  cardIds: string[]
  demo: string
  why: string
  miss: string
  genre?: string
}

export interface WenshuDailyQuote {
  k: string
  t: string
  a: string
  s: string
  n: string
}

export interface WenshuEssayBlock {
  text?: string
  role: string
  note: string
}

export interface WenshuEssay {
  id: string
  title: string
  theme?: string
  themes: string[]
  exam: string
  questionId: string
  words: number
  paras: string[]
  intro?: string
  src?: string
  score?: string
  level?: string
  blocks?: WenshuEssayBlock[]
  comment?: string
  mine?: boolean
}

export interface WenshuLibrary {
  revision: string
  material: string
  units: string[]
  essays: WenshuEssay[]
  passages: WenshuPassage[]
  cards: WenshuMaterial[]
  questions: WenshuQuestion[]
  frames: WenshuFrame[]
  mothers: WenshuMother[]
  lexicon: WenshuLexiconItem[]
  lexcats: string[]
  drills: WenshuDrill[]
  quotes: WenshuDailyQuote[]
}

export interface WenshuLangupHistoryEntry {
  t: string
  at: number
  genre?: string
  practiceId?: string
}

export interface WenshuLangupStar {
  id: string
  i: number
  t: string
  at: number
  genre?: string
  practiceId?: string
}

export interface WenshuLangupState {
  idx: number
  touched?: number
  draft: Record<string, string>
  seen: string[]
  hist: Record<string, WenshuLangupHistoryEntry[]>
  marks: Record<string, Record<string, { u?: number; h?: number; note?: string }>>
  star: WenshuLangupStar[]
  tab: 'drill' | 'lex'
}

export interface WenshuMe {
  fav: string[]
  myCards: WenshuMaterial[]
  myEssays: WenshuEssay[]
  myPassages: WenshuMyPassage[]
  notes: Record<string, string>
  drafts: {
    rewrite: string
    parse: string
    practiceClaims: Record<string, string>
    practiceBlocks: Record<string, Record<string, string>>
    questionDrafts: Record<string, string>
    langupDrafts: Record<string, string>
    passNotes: Record<string, string>
    flowDocs: Record<string, WenshuFlowDoc>
  }
  practice: {
    mother: string
    questionId: string
    claim: string
    cardId: string
  }
  questionEdits: Record<string, WenshuQuestion>
  langup: WenshuLangupState
  read: string[]
  updatedAt?: string
}

export interface WenshuHandoff {
  title?: string
  text: string
  topicText?: string
  target: 'essay' | 'recap' | 'practice' | 'rewrite' | 'parse'
}

export interface WenshuThemeHit {
  key: string
  score: number
}

export interface WenshuMaterialHit {
  id: string
  name: string
  word: string
  type: string
  known: boolean
  count: number
}

export interface WenshuSentenceRow {
  t: string
  role: string
}

export interface WenshuLiteResult {
  text: string
  rows: WenshuSentenceRow[]
  notes: string[]
  stat: { before: number; after: number; split: number; oral: number; cliche: number }
  gaps: string[]
}

export interface WenshuSkeletonRow {
  slot: string
  t: string
  filled: boolean
}

export interface WenshuSkeletonResult {
  rows: WenshuSkeletonRow[]
  rest: string[]
  gaps: string[]
}

export interface WenshuComposePart {
  role: string
  t: string
  filled: boolean
  source: 'claim' | 'material' | null
}

export interface WenshuComposeResult {
  claim: string
  mat: WenshuMaterial
  core: string
  parts: WenshuComposePart[]
  text: string
  words: number
  gaps: string[]
}

export interface WenshuIssue {
  lv: 'h' | 'm' | 'l'
  title: string
  detail: string
  advice: string
}

export interface WenshuDiagnoseResult {
  words: number
  sents: number
  avgLen: number
  sd: number
  rhythm: string
  issues: WenshuIssue[]
  hits: { long: string[]; oral: string[]; cliche: string[] }
  quotes: number
  patterns: string[]
  lenDist: number[]
  theme: WenshuThemeHit[]
}

export interface WenshuFormMetric {
  k: string
  v: number
  w: number
}

export interface WenshuParseResult {
  title: string
  words: number
  paras: string[]
  marks: string[]
  themes: WenshuThemeHit[]
  materials: WenshuMaterialHit[]
  quotes: string[]
  patterns: string[]
  stats: {
    paras: number
    marked: number
    dialectic: number
    upgrade: number
    quotes: number
    rhetoric: number
    matCount: number
    matKinds: number
    sents: number
  }
  parts: WenshuFormMetric[]
  longest: number
}
