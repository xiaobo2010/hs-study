import { parseApiError, requestJson } from './client'

const COURSEWARE_PATH = '/api/v1/courseware'

export interface CoursewareMeta {
  id: string
  title: string
  status: string
  pageCount: number
  sourceType: string
  sourceName: string | null
  sizeBytes: number
  convertedBytes: number
  errorCode: string | null
  createdAt: string
  updatedAt: string
  formatPreserved: boolean
  hasFonts: boolean
}

export interface CoursewareHeading {
  level: number
  text: string
}

export interface CoursewarePage {
  number: number
  title: string
  text: string
  html: string
  readingHtml: string
  fontFamilies: string[]
  headings: CoursewareHeading[]
}

export interface CoursewareOutlineEntry {
  page: number
  title: string
  headings?: CoursewareHeading[]
}

export interface CoursewareOutline {
  coursewareId: string
  title: string
  pageCount: number
  pages: CoursewareOutlineEntry[]
}

export interface CoursewareAskScope {
  pages?: number[]
}

export interface CoursewareUploadResult {
  courseware: CoursewareMeta
  jobId?: string
}

export interface CoursewareReference {
  page: number
  quote: string
}

export interface CoursewareBlackboardStep {
  heading: string
  body: string
}

export interface CoursewareBlackboardPointer {
  page: number
  quote: string
}

export interface CoursewareBlackboard {
  title: string
  steps: CoursewareBlackboardStep[]
  pointers: CoursewareBlackboardPointer[]
}

export interface CoursewareAnswer {
  answer: string
  references: CoursewareReference[]
  blackboard: CoursewareBlackboard
}

export interface CoursewareAskInput {
  question: string
  page: number
  selectedText?: string
  scope?: CoursewareAskScope
}

export async function uploadCourseware(
  file: File,
  title?: string,
  options: { signal?: AbortSignal } = {},
): Promise<CoursewareUploadResult> {
  const form = new FormData()
  form.append('file', file)
  if (title && title.trim()) form.append('title', title.trim())
  const response = await fetch(COURSEWARE_PATH, {
    method: 'POST',
    credentials: 'include',
    signal: options.signal,
    body: form,
  })
  if (!response.ok) throw await parseApiError(response)
  return (await response.json()) as CoursewareUploadResult
}

export function fetchCourseware(id: string): Promise<CoursewareMeta> {
  return requestJson<CoursewareMeta>(`${COURSEWARE_PATH}/${encodeURIComponent(id)}`)
}

export function fetchCoursewarePage(id: string, page: number): Promise<CoursewarePage> {
  return requestJson<CoursewarePage>(
    `${COURSEWARE_PATH}/${encodeURIComponent(id)}/pages/${page}`,
  )
}

export function fetchCoursewareOutline(id: string): Promise<CoursewareOutline> {
  return requestJson<CoursewareOutline>(
    `${COURSEWARE_PATH}/${encodeURIComponent(id)}/outline`,
  )
}

export function askCourseware(
  id: string,
  input: CoursewareAskInput,
  options: { idempotencyKey?: string; signal?: AbortSignal } = {},
): Promise<CoursewareAnswer> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (options.idempotencyKey) headers['Idempotency-Key'] = options.idempotencyKey
  return requestJson<CoursewareAnswer>(
    `${COURSEWARE_PATH}/${encodeURIComponent(id)}/ask`,
    {
      method: 'POST',
      headers,
      signal: options.signal,
      body: JSON.stringify(input),
    },
  )
}
