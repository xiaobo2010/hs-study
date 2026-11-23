import { compileMathExpressionWithOptions, type MathAngleMode } from './math-expression'

export type AngleMode = MathAngleMode

export const MAX_PLOT_FUNCTIONS = 8
export const MAX_PLOT_RANGE = 1_000_000
export const MAX_EXPRESSION_LENGTH = 160
export const MAX_CALCULATION_HISTORY = 50

const DEFAULT_SAMPLES = 1200
const MAX_SAMPLES = 4000

export const PLOT_COLORS = [
  '#876044', '#326d76', '#a44e63', '#5b6f3d',
  '#7d60a4', '#b56b29', '#376cb1', '#88545f',
] as const

export interface CalculationResult {
  ok: boolean
  expression: string
  angleMode: AngleMode
  value: number | null
  display: string
  error: string | null
}

export interface CalculationHistoryEntry {
  expression: string
  angleMode: AngleMode
  display: string
  value: number | null
  createdAt: number
}

export function formatMathValue(value: number): string {
  if (!Number.isFinite(value)) return ''
  if (value === 0) return '0'
  const magnitude = Math.abs(value)
  if (magnitude >= 1e12 || magnitude < 1e-9) {
    return value.toExponential(8).replace(/\.?0+e/, 'e').replace('e+', 'e')
  }
  return String(Number(value.toPrecision(12)))
}

export function evaluateCalculation(expression: string, angleMode: AngleMode = 'rad'): CalculationResult {
  const trimmed = typeof expression === 'string' ? expression.trim() : ''
  const mode: AngleMode = angleMode === 'deg' ? 'deg' : 'rad'
  const result: CalculationResult = {
    ok: false,
    expression: trimmed,
    angleMode: mode,
    value: null,
    display: '',
    error: null,
  }
  if (!trimmed) return { ...result, error: '请输入算式' }
  try {
    const value = compileMathExpressionWithOptions(trimmed, {
      angleMode: mode,
      allowVariable: false,
    })()
    if (!Number.isFinite(value)) {
      return { ...result, error: '结果不是有限数，请检查定义域或除数' }
    }
    return { ...result, ok: true, value, display: formatMathValue(value) }
  } catch (error) {
    return { ...result, error: error instanceof Error ? error.message : '算式无法解析' }
  }
}

export function createCalculationHistoryEntry(
  result: CalculationResult,
  createdAt = Date.now(),
): CalculationHistoryEntry | null {
  if (!result.ok || result.value === null) return null
  return {
    expression: result.expression,
    angleMode: result.angleMode,
    display: result.display,
    value: result.value,
    createdAt,
  }
}

export function pushCalculationHistory(
  history: readonly CalculationHistoryEntry[],
  entry: CalculationHistoryEntry,
  limit = MAX_CALCULATION_HISTORY,
): CalculationHistoryEntry[] {
  const rest = history.filter(
    (item) => !(item.expression === entry.expression && item.angleMode === entry.angleMode),
  )
  return [entry, ...rest].slice(0, Math.max(1, limit))
}

export interface PlotFunctionSpec {
  expression: string
  color?: string
  visible?: boolean
}

export interface PlotState {
  functions: PlotFunctionSpec[]
  xRange: [number, number]
  yRange: [number, number]
}

export type PlotRange = [number, number]

export function createDefaultPlotState(): PlotState {
  return {
    functions: [{ expression: 'sin(x)', color: PLOT_COLORS[0], visible: true }],
    xRange: [-10, 10],
    yRange: [-10, 10],
  }
}

export function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

export function isPlotRange(value: unknown): value is PlotRange {
  if (!Array.isArray(value) || value.length !== 2) return false
  const [min, max] = value
  return (
    isFiniteNumber(min) &&
    isFiniteNumber(max) &&
    min < max &&
    Math.max(Math.abs(min), Math.abs(max)) <= MAX_PLOT_RANGE
  )
}

export function compilePlotExpression(expression: string): ((x: number) => number) | null {
  try {
    const compiled = compileMathExpressionWithOptions(expression, {
      angleMode: 'rad',
      allowVariable: true,
    })
    return (x: number) => compiled(x)
  } catch {
    return null
  }
}

export function sanitizePlotFunction(input: unknown): PlotFunctionSpec | null {
  if (!input || typeof input !== 'object' || Array.isArray(input)) return null
  const raw = input as Record<string, unknown>
  if (typeof raw.expression !== 'string') return null
  const expression = raw.expression.trim()
  if (!expression || expression.length > MAX_EXPRESSION_LENGTH) return null
  if (!compilePlotExpression(expression)) return null
  const fn: PlotFunctionSpec = { expression }
  if (typeof raw.color === 'string' && /^#[0-9a-fA-F]{6}$/.test(raw.color)) {
    fn.color = raw.color.toLowerCase()
  }
  if (typeof raw.visible === 'boolean') fn.visible = raw.visible
  return fn
}

export function sanitizePlotState(input: unknown): PlotState | null {
  if (!input || typeof input !== 'object' || Array.isArray(input)) return null
  const raw = input as Record<string, unknown>
  if (!Array.isArray(raw.functions) || raw.functions.length > MAX_PLOT_FUNCTIONS) return null
  if (!isPlotRange(raw.xRange) || !isPlotRange(raw.yRange)) return null
  const functions: PlotFunctionSpec[] = []
  for (const item of raw.functions) {
    const fn = sanitizePlotFunction(item)
    if (!fn) return null
    functions.push(fn)
  }
  return {
    functions,
    xRange: [raw.xRange[0], raw.xRange[1]],
    yRange: [raw.yRange[0], raw.yRange[1]],
  }
}

export function serializePlotState(state: PlotState): string {
  return JSON.stringify(state)
}

export function parsePlotState(raw: string | null | undefined): PlotState | null {
  if (!raw) return null
  try {
    return sanitizePlotState(JSON.parse(raw))
  } catch {
    return null
  }
}

export interface PlotPoint {
  x: number
  y: number
}

export interface PlotSample {
  expression: string
  points: Array<PlotPoint | null>
  error: string | null
}

export function samplePlotFunction(
  expression: string,
  xRange: PlotRange,
  count = DEFAULT_SAMPLES,
): PlotSample {
  const samples = Math.min(MAX_SAMPLES, Math.max(2, Math.round(count)))
  const fn = compilePlotExpression(expression)
  if (!fn || !isPlotRange(xRange)) {
    return {
      expression,
      points: [],
      error: fn ? '函数取值范围无效' : '表达式无法解析',
    }
  }
  const [min, max] = xRange
  const span = max - min
  const points: Array<PlotPoint | null> = []
  for (let index = 0; index <= samples; index += 1) {
    const x = min + (span * index) / samples
    const y = fn(x)
    points.push(Number.isFinite(y) ? { x, y } : null)
  }
  return { expression, points, error: null }
}

function niceTicks(range: PlotRange, count: number): number[] {
  const span = range[1] - range[0]
  if (!(span > 0)) return []
  const base = 10 ** Math.floor(Math.log10(span / count))
  const ratio = span / count / base
  const step = (ratio <= 1 ? 1 : ratio <= 2 ? 2 : ratio <= 5 ? 5 : 10) * base
  const values: number[] = []
  for (
    let index = Math.ceil(range[0] / step);
    index <= Math.floor(range[1] / step) && values.length < 12;
    index += 1
  ) {
    values.push(index * step)
  }
  return values
}

function escapeXml(value: string): string {
  return value
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&apos;')
}

export interface PlotSvgOptions {
  width?: number
  height?: number
  samples?: number
  background?: string
  padding?: { left: number; right: number; top: number; bottom: number }
}

export interface PlotCurve {
  expression: string
  color: string
  path: string
}

export interface PlotSvgResult {
  svg: string
  curves: PlotCurve[]
  errors: string[]
}

let nextSvgId = 0

function traceCurve(
  fn: (x: number) => number,
  xRange: PlotRange,
  sx: (x: number) => number,
  sy: (y: number) => number,
  top: number,
  plotHeight: number,
  samples: number,
): string {
  const [min, max] = xRange
  const span = max - min
  let path = ''
  let previous: { x: number; y: number; px: number; py: number } | null = null
  for (let index = 0; index <= samples; index += 1) {
    const x = min + (span * index) / samples
    const y = fn(x)
    const px = sx(x)
    const py = sy(y)
    if (
      !Number.isFinite(y) ||
      !Number.isFinite(py) ||
      py < top - plotHeight * 2 ||
      py > top + plotHeight * 3
    ) {
      previous = null
      continue
    }
    let connected = previous !== null
    if (previous) {
      if (Math.abs(py - previous.py) > plotHeight * 0.55) connected = false
      for (const fraction of [0.25, 0.5, 0.75]) {
        const inner = sy(fn(previous.x + (x - previous.x) * fraction))
        const expected = previous.py + (py - previous.py) * fraction
        if (!Number.isFinite(inner) || Math.abs(inner - expected) > plotHeight * 0.18) {
          connected = false
        }
      }
    }
    path += `${connected ? 'L' : 'M'}${px.toFixed(3)},${py.toFixed(3)}`
    previous = { x, y, px, py }
  }
  return path
}

export function buildPlotSvg(state: PlotState, options: PlotSvgOptions = {}): PlotSvgResult {
  const width = Math.max(160, Math.round(options.width ?? 640))
  const height = Math.max(120, Math.round(options.height ?? 400))
  const padding = options.padding ?? { left: 46, right: 16, top: 20, bottom: 38 }
  const left = Math.max(0, padding.left)
  const right = Math.max(0, padding.right)
  const top = Math.max(0, padding.top)
  const bottom = Math.max(0, padding.bottom)
  const plotWidth = Math.max(1, width - left - right)
  const plotHeight = Math.max(1, height - top - bottom)
  const xRange: PlotRange = isPlotRange(state.xRange) ? state.xRange : [-10, 10]
  const yRange: PlotRange = isPlotRange(state.yRange) ? state.yRange : [-10, 10]
  const samples = Math.min(MAX_SAMPLES, Math.max(2, Math.round(options.samples ?? DEFAULT_SAMPLES)))
  const sx = (x: number) => left + ((x - xRange[0]) / (xRange[1] - xRange[0])) * plotWidth
  const sy = (y: number) => top + ((yRange[1] - y) / (yRange[1] - yRange[0])) * plotHeight
  const curves: PlotCurve[] = []
  const errors: string[] = []
  const functions = Array.isArray(state.functions) ? state.functions : []
  functions.forEach((entry, index) => {
    const fn = sanitizePlotFunction(entry)
    if (!fn) {
      errors.push(`第 ${index + 1} 个函数无法解析`)
      return
    }
    if (fn.visible === false) return
    const compiled = compilePlotExpression(fn.expression)
    if (!compiled) {
      errors.push(`第 ${index + 1} 个函数无法解析`)
      return
    }
    curves.push({
      expression: fn.expression,
      color: fn.color ?? PLOT_COLORS[index % PLOT_COLORS.length],
      path: traceCurve(compiled, xRange, sx, sy, top, plotHeight, samples),
    })
  })
  const clipId = `math-lab-plot-${(nextSvgId += 1)}`
  const grid = [
    ...niceTicks(xRange, width < 350 ? 3 : 5).map((tick) => {
      const x = sx(tick)
      return `<line x1="${x.toFixed(3)}" x2="${x.toFixed(3)}" y1="${top}" y2="${(top + plotHeight).toFixed(3)}" stroke="#e6dfd2" stroke-width="1"/><text x="${x.toFixed(3)}" y="${(top + plotHeight + 18).toFixed(3)}" fill="#71695d" font-size="12" text-anchor="middle">${escapeXml(formatMathValue(tick))}</text>`
    }),
    ...niceTicks(yRange, 5).map((tick) => {
      const y = sy(tick)
      return `<line x1="${left}" x2="${(left + plotWidth).toFixed(3)}" y1="${y.toFixed(3)}" y2="${y.toFixed(3)}" stroke="#e6dfd2" stroke-width="1"/><text x="${(left - 8).toFixed(3)}" y="${(y + 4).toFixed(3)}" fill="#71695d" font-size="12" text-anchor="end">${escapeXml(formatMathValue(tick))}</text>`
    }),
  ].join('')
  const axes = [
    xRange[0] <= 0 && xRange[1] >= 0
      ? `<line x1="${sx(0).toFixed(3)}" x2="${sx(0).toFixed(3)}" y1="${top}" y2="${(top + plotHeight).toFixed(3)}" stroke="#9a8b76" stroke-width="1.2"/>`
      : '',
    yRange[0] <= 0 && yRange[1] >= 0
      ? `<line x1="${left}" x2="${(left + plotWidth).toFixed(3)}" y1="${sy(0).toFixed(3)}" y2="${sy(0).toFixed(3)}" stroke="#9a8b76" stroke-width="1.2"/>`
      : '',
  ].join('')
  const paths = curves
    .map(
      (curve) =>
        `<path d="${curve.path}" stroke="${curve.color}" fill="none" stroke-width="2.3" stroke-linejoin="round"/>`,
    )
    .join('')
  const description = curves.map((curve) => `y = ${curve.expression}`).join('；')
  const background = /^#[0-9a-fA-F]{6}$/.test(options.background ?? '') ? options.background : '#faf8f2'
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img"><title>函数图像</title><desc>${escapeXml(description || '无可见函数')}</desc><defs><clipPath id="${clipId}"><rect x="${left}" y="${top}" width="${plotWidth}" height="${plotHeight}"/></clipPath></defs><rect width="${width}" height="${height}" fill="${background}"/><g>${grid}${axes}</g><g clip-path="url(#${clipId})">${paths}</g><rect x="${left}" y="${top}" width="${plotWidth}" height="${plotHeight}" fill="none" stroke="#cabfae"/></svg>`
  return { svg, curves, errors }
}
