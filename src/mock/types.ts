import type { SubjectKey } from 'xiaobo-ui'

export type { SubjectKey }

export interface LearningActivityCounts {
  attempts: number
  words: number
  writingVersions: number
}

export interface LearningActivity {
  today: LearningActivityCounts
  total: LearningActivityCounts
}

export interface TodayTask {
  id: string
  subject: SubjectKey
  title: string
  detail: string
  count: number
  doneCount: number
  route: string
}

export interface DictationItem {
  id: string
  source: string
  hint: string
  answer: string
  commonErrors: string[]
}

// 词义 / 翻译题型的题卡：在 DictationItem 基础上追加 phenomenon（文言现象）类目，
// 供 mock 演示的 phenomenon 过滤使用；真实模式 queue 响应不含该字段
export interface DictationPhenomenonItem extends DictationItem {
  phenomenon: string
}

export interface CompositionTopic {
  id: string
  material: string
  requirements: string[]
  angleHints: string[]
}

export interface OutlineSection {
  stage: string
  content: string
}

export interface CompositionOutline {
  title: string
  sections: OutlineSection[]
}

export interface FrameworkFeedback {
  thesis: { verdict: string; comment: string }
  points: { verdict: string; comment: string }[]
  overall: string
}

export type AnnotationKind = 'issue' | 'highlight' | 'suggestion'

export interface EssayAnnotation {
  anchor: string
  note: string
  kind: AnnotationKind
}

export interface EssayParagraph {
  text: string
  comments: EssayAnnotation[]
}

export interface EssayDimension {
  name: string
  score: number
  max: number
  comment: string
}

export interface EssayReviewData {
  title: string
  prompt: string
  paragraphs: EssayParagraph[]
  dimensions: EssayDimension[]
  totalScore: number
  totalMax: number
  grade: string
  overall: string
}

export interface EssayVersion {
  id: string
  title: string
  date: string
  score: number
  note: string
  paragraphs: string[]
}

export type MaterialOrigin = 'self' | 'ai'
export type MaterialVerification = 'verified' | 'unverified' | 'failed'

export interface WritingMaterial {
  id: number
  kind: string
  title: string
  content: string
  themes: string[]
  angles: string[]
  origin: string
  source: string | null
  verification: string
  note: string | null
  linkedWorkIds: number[]
  /** 公开素材卡来源键；收藏公开卡片时用于跨重载去重。 */
  wenshuCardId?: string | null
  createdAt: string
}

export interface GeneratedMaterial {
  kind: string
  title: string
  content: string
  themes: string[]
  angles: string[]
  source: string
  origin: string
  verification: string
}

export interface WritingVersionFeedback {
  score: { totalScore: number; totalMax: number } | null
  dimensions: { name: string; score: number; max: number; comment: string }[]
  paragraphNotes: unknown[]
  overall: string | null
}

export interface WritingVersion {
  framework?: Record<string, unknown> | null
  id: number
  versionNo: number
  text: string | null
  createdAt: string
  feedback?: WritingVersionFeedback | null
}

export interface WritingWork {
  id: number
  title: string
  createdAt: string
  versions: WritingVersion[]
}

export interface SocraticLevel {
  title: string
  content: string
}

export interface MathProblem {
  stem: string
  source: string
  knowledge: string
  levels: SocraticLevel[]
  finalQuestion: string
}

export type VariantKind = 'isomorphic' | 'condition' | 'reverse'

export interface VariantItem {
  id: VariantKind
  label: string
  stem: string
  hint: string
}

export type MistakeStatus = 'unmastered' | 'learning' | 'mastered'

export interface MistakeItem {
  id: string
  stem: string
  knowledge: string
  errorType: string
  status: MistakeStatus
  date: string
  analysis: string
}

export interface WordItem {
  id: string
  word: string
  phonetic: string
  pos: string
  meaning: string
  example: string
  exampleZh: string
  collocation: string
  isNew: boolean
}

export interface ChoiceQuestion {
  id: string
  stem: string
  options: string[]
  answer: number
  explanation: string
}

export interface GrammarBlank {
  id: string
  sentence: string
  answer: string
  given: boolean
  explanation: string
}

export interface ClozeQuestion {
  options: string[]
  answer: number
  explanation: string
}

export interface ClozeSet {
  passage: string
  questions: ClozeQuestion[]
}

export interface GrammarClozeBlank {
  no: number
  given: string | null
  answer: string
  point: string
  explanation: string
}

export interface GrammarClozeSet {
  passage: string
  blanks: GrammarClozeBlank[]
}

export interface ReadingSet {
  passage: string
  questions: ChoiceQuestion[]
}

export interface PracticeSet {
  vocab: ChoiceQuestion[]
  grammar: GrammarBlank[]
  grammarCloze?: GrammarClozeSet
  cloze: ClozeSet
  reading: ReadingSet
}

export interface WritingFrameworkSlot {
  label: string
  answer: string
}

export interface WritingTask {
  title: string
  introZh: string
  material: string
  framework: WritingFrameworkSlot[]
  review: EssayReviewData
}

export interface MasteryGroup {
  key: SubjectKey
  name: string
  items: { name: string; mastery: number }[]
}

export interface StudyStats {
  mistakesTotal: number
  mistakesMastered: number
  essayTotal: number
  essayAvgScore: number
  wordsMastered: number
  wordsTarget: number
  streak: number
}

export interface CalendarDay {
  date: number
  count: number
  plannedCount?: number
  state: 'done' | 'partial' | 'none' | 'future'
}
