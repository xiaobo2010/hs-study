export interface PassageFields {
  text: string
  source: string
}

export type PassageSaveDecision = 'ok' | 'missing' | 'conflict'

export function normalizePassageSource(value: string | null | undefined): string {
  const trimmed = (value ?? '').trim()
  return trimmed === '' ? '我写的' : trimmed
}

export function decidePassageSave(input: {
  entry: { text: string; source?: string | null } | null
  baseline: PassageFields
  desired: PassageFields
}): PassageSaveDecision {
  if (input.entry === null) return 'missing'
  const entrySource = normalizePassageSource(input.entry.source)
  const changedFromBaseline = input.entry.text !== input.baseline.text
    || entrySource !== normalizePassageSource(input.baseline.source)
  const matchesDesired = input.entry.text === input.desired.text
    && entrySource === normalizePassageSource(input.desired.source)
  if (changedFromBaseline && !matchesDesired) return 'conflict'
  return 'ok'
}
