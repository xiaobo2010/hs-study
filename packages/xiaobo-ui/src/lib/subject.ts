export type SubjectKey = 'brand' | 'chinese' | 'math' | 'english'

export const subjectNames: Record<SubjectKey, string> = {
  brand: '综合',
  chinese: '语文',
  math: '数学',
  english: '英语',
}

export const subjectText: Record<SubjectKey, string> = {
  brand: 'text-brand',
  chinese: 'text-chinese',
  math: 'text-math',
  english: 'text-english',
}

export const subjectBg: Record<SubjectKey, string> = {
  brand: 'bg-brand',
  chinese: 'bg-chinese',
  math: 'bg-math',
  english: 'bg-english',
}

export const subjectSoft: Record<SubjectKey, string> = {
  brand: 'bg-brand/[0.06]',
  chinese: 'bg-chinese/[0.06]',
  math: 'bg-math/[0.06]',
  english: 'bg-english/[0.06]',
}
