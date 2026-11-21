export const themeOptions = [
  { value: 'auto', label: '跟随时间' },
  { value: 'light', label: '浅色' },
  { value: 'dark', label: '深色' },
] as const

export type ThemePreference = typeof themeOptions[number]['value']
export type ResolvedTheme = Exclude<ThemePreference, 'auto'>

export const THEME_STORAGE_KEY = 'hs-study-theme'
const LIGHT_START = 7
const DARK_START = 18

export function parseThemePreference(value: unknown): ThemePreference | null {
  return value === 'auto' || value === 'light' || value === 'dark' ? value : null
}

export function readDeviceTheme(): ThemePreference | null {
  try {
    return parseThemePreference(window.localStorage.getItem(THEME_STORAGE_KEY))
  } catch {
    return null
  }
}

export function resolveTheme(preference: ThemePreference, now: Date): ResolvedTheme {
  if (preference !== 'auto') return preference
  return now.getHours() >= LIGHT_START && now.getHours() < DARK_START ? 'light' : 'dark'
}

export function msUntilThemeBoundary(now: Date): number {
  const boundary = new Date(now)
  const hour = now.getHours()
  if (hour >= DARK_START) boundary.setDate(boundary.getDate() + 1)
  boundary.setHours(hour >= LIGHT_START && hour < DARK_START ? DARK_START : LIGHT_START, 0, 0, 0)
  return boundary.getTime() - now.getTime()
}
