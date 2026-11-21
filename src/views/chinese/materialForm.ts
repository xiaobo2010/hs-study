export const materialKinds = [
  { key: 'person', label: '人物事例' },
  { key: 'quote', label: '名言警句' },
  { key: 'event', label: '时事热点' },
  { key: 'data', label: '数据事实' },
  { key: 'expression', label: '金句表达' },
] as const

export function splitMaterialTags(raw: string): string[] {
  return raw.split(/[,，;；、\s]+/).map((tag) => tag.trim()).filter(Boolean)
}
