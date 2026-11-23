import {
  compileComplexMathExpressionWithOptions,
  compileMathExpressionWithOptions,
  type MathAngleMode,
} from './math-expression'
import { isComplexFinite, type Complex } from './complex-number'
import {
  INK_MAX_ITEMS,
  INK_MAX_POINTS,
  sanitizeInkDocument,
  type InkDocument,
} from './ink'

export type AngleMode = MathAngleMode
export type ComplexValue = Complex

export const MAX_PLOT_FUNCTIONS = 8
export const MAX_PLOT_RANGE = 1_000_000
export const MAX_EXPRESSION_LENGTH = 160
export const MAX_CALCULATION_HISTORY = 50
export const PLOT_ANNOTATION_WIDTH = 760
export const PLOT_ANNOTATION_HEIGHT = 440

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
  complex?: ComplexValue
}

export interface CalculationHistoryEntry {
  expression: string
  angleMode: AngleMode
  display: string
  value: number | null
  createdAt: number
  complex?: ComplexValue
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

function snapComponent(value: number, scale: number): number {
  return Math.abs(value) <= 1e-12 * scale ? 0 : value
}

function normalizeComplex(value: ComplexValue): ComplexValue {
  const scale = Math.max(1, Math.abs(value.re), Math.abs(value.im))
  return {
    re: snapComponent(value.re, scale) + 0,
    im: snapComponent(value.im, scale) + 0,
  }
}

export function formatComplexValue(value: ComplexValue): string {
  if (!isComplexFinite(value)) return ''
  const { re, im } = normalizeComplex(value)
  if (im === 0) return formatMathValue(re)
  const coefficient = formatMathValue(Math.abs(im))
  const term = `${coefficient === '1' ? '' : coefficient}i`
  if (re === 0) return im < 0 ? `-${term}` : term
  return `${formatMathValue(re)}${im < 0 ? '-' : '+'}${term}`
}

const NON_FINITE_ERROR = '结果不是有限数，请检查定义域或除数'

export function evaluateComplexCalculation(expression: string, angleMode: AngleMode = 'rad'): CalculationResult {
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
    const value = compileComplexMathExpressionWithOptions(trimmed, {
      angleMode: mode,
      allowVariable: false,
    })()
    if (!isComplexFinite(value)) return { ...result, error: NON_FINITE_ERROR }
    const normalized = normalizeComplex(value)
    if (normalized.im === 0) {
      return { ...result, ok: true, value: normalized.re, display: formatMathValue(normalized.re) }
    }
    return {
      ...result,
      ok: true,
      value: null,
      display: formatComplexValue(normalized),
      complex: normalized,
    }
  } catch (error) {
    return { ...result, error: error instanceof Error ? error.message : '算式无法解析' }
  }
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
  let realError: string | null = null
  try {
    const value = compileMathExpressionWithOptions(trimmed, {
      angleMode: mode,
      allowVariable: false,
    })()
    if (Number.isFinite(value)) {
      return { ...result, ok: true, value, display: formatMathValue(value) }
    }
    realError = NON_FINITE_ERROR
  } catch (error) {
    realError = error instanceof Error ? error.message : '算式无法解析'
  }
  try {
    const value = compileComplexMathExpressionWithOptions(trimmed, {
      angleMode: mode,
      allowVariable: false,
    })()
    if (!isComplexFinite(value)) return { ...result, error: NON_FINITE_ERROR }
    const normalized = normalizeComplex(value)
    if (normalized.im === 0) {
      return { ...result, ok: true, value: normalized.re, display: formatMathValue(normalized.re) }
    }
    return {
      ...result,
      ok: true,
      value: null,
      display: formatComplexValue(normalized),
      complex: normalized,
    }
  } catch (error) {
    return {
      ...result,
      error: realError ?? (error instanceof Error ? error.message : '算式无法解析'),
    }
  }
}

export function createCalculationHistoryEntry(
  result: CalculationResult,
  createdAt = Date.now(),
): CalculationHistoryEntry | null {
  if (!result.ok) return null
  if (result.value === null && !result.complex) return null
  const entry: CalculationHistoryEntry = {
    expression: result.expression,
    angleMode: result.angleMode,
    display: result.display,
    value: result.value,
    createdAt,
  }
  if (result.complex) entry.complex = { re: result.complex.re, im: result.complex.im }
  return entry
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
  annotation?: InkDocument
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

const ANNOTATION_KEYS = ['version', 'width', 'height', 'items'] as const
const ANNOTATION_STYLE_KEYS = ['color', 'width', 'lineDash'] as const
const ANNOTATION_POINT_KEYS = ['x', 'y', 'pressure', 'time', 'pointerType'] as const
const ANNOTATION_ITEM_KEYS: Record<string, readonly string[]> = {
  stroke: ['id', 'kind', 'tool', 'style', 'points'],
  shape: ['id', 'kind', 'shape', 'style', 'start', 'end'],
  axes: ['id', 'kind', 'axes', 'style', 'x', 'y', 'width', 'height', 'step'],
}
const ANNOTATION_POINTER_TYPES = new Set(['pen', 'touch', 'mouse'])
const ANNOTATION_TOOLS = new Set(['pen', 'highlighter'])
const ANNOTATION_SHAPES = new Set(['line', 'rect', 'circle', 'ellipse', 'triangle'])
const ANNOTATION_AXES = new Set(['cartesian', 'polar'])
const ANNOTATION_DASHES = new Set(['solid', 'dashed', 'dotted'])
const ANNOTATION_COLOR_PATTERN = /^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/
const ANNOTATION_MAX_DIMENSION = 10000
const ANNOTATION_MAX_TIME = 1e15

function annotationNumber(value: unknown, min?: number, max?: number): boolean {
  if (typeof value !== 'number' || !Number.isFinite(value)) return false
  if (min !== undefined && value < min) return false
  if (max !== undefined && value > max) return false
  return true
}

function hasOnlyAnnotationKeys(value: Record<string, unknown>, keys: readonly string[]): boolean {
  return Object.keys(value).every((key) => keys.includes(key))
}

function isStrictAnnotationPoint(input: unknown): boolean {
  if (!input || typeof input !== 'object' || Array.isArray(input)) return false
  const raw = input as Record<string, unknown>
  if (!hasOnlyAnnotationKeys(raw, ANNOTATION_POINT_KEYS)) return false
  if (!annotationNumber(raw.x, -ANNOTATION_MAX_DIMENSION, ANNOTATION_MAX_DIMENSION)) return false
  if (!annotationNumber(raw.y, -ANNOTATION_MAX_DIMENSION, ANNOTATION_MAX_DIMENSION)) return false
  if (!annotationNumber(raw.pressure, 0, 1)) return false
  if (!annotationNumber(raw.time, 0, ANNOTATION_MAX_TIME)) return false
  return raw.pointerType === undefined
    || raw.pointerType === null
    || ANNOTATION_POINTER_TYPES.has(raw.pointerType as string)
}

function isStrictAnnotationStyle(input: unknown): boolean {
  if (!input || typeof input !== 'object' || Array.isArray(input)) return false
  const raw = input as Record<string, unknown>
  if (!hasOnlyAnnotationKeys(raw, ANNOTATION_STYLE_KEYS)) return false
  if (typeof raw.color !== 'string' || !ANNOTATION_COLOR_PATTERN.test(raw.color)) return false
  if (!annotationNumber(raw.width, 0.5, 64)) return false
  return ANNOTATION_DASHES.has(raw.lineDash as string)
}

function isStrictAnnotationItem(input: unknown): boolean {
  if (!input || typeof input !== 'object' || Array.isArray(input)) return false
  const raw = input as Record<string, unknown>
  if (typeof raw.kind !== 'string') return false
  const keys = ANNOTATION_ITEM_KEYS[raw.kind]
  if (!keys || !hasOnlyAnnotationKeys(raw, keys)) return false
  if (typeof raw.id !== 'string' || !raw.id.trim() || raw.id.trim().length > 80) return false
  if (!isStrictAnnotationStyle(raw.style)) return false
  if (raw.kind === 'stroke') {
    if (!ANNOTATION_TOOLS.has(raw.tool as string)) return false
    if (!Array.isArray(raw.points) || raw.points.length === 0 || raw.points.length > INK_MAX_POINTS) return false
    return raw.points.every(isStrictAnnotationPoint)
  }
  if (raw.kind === 'shape') {
    if (!ANNOTATION_SHAPES.has(raw.shape as string)) return false
    return isStrictAnnotationPoint(raw.start) && isStrictAnnotationPoint(raw.end)
  }
  if (!ANNOTATION_AXES.has(raw.axes as string)) return false
  if (!annotationNumber(raw.x, -ANNOTATION_MAX_DIMENSION, ANNOTATION_MAX_DIMENSION)) return false
  if (!annotationNumber(raw.y, -ANNOTATION_MAX_DIMENSION, ANNOTATION_MAX_DIMENSION)) return false
  if (!annotationNumber(raw.width, 0, ANNOTATION_MAX_DIMENSION) || (raw.width as number) <= 0) return false
  if (!annotationNumber(raw.height, 0, ANNOTATION_MAX_DIMENSION) || (raw.height as number) <= 0) return false
  return raw.step === undefined || raw.step === null || annotationNumber(raw.step, 1, 1000)
}

export function sanitizePlotAnnotation(input: unknown): InkDocument | null {
  if (!input || typeof input !== 'object' || Array.isArray(input)) return null
  const raw = input as Record<string, unknown>
  if (!hasOnlyAnnotationKeys(raw, ANNOTATION_KEYS)) return null
  if (raw.version !== 1) return null
  if (!annotationNumber(raw.width) || !annotationNumber(raw.height)) return null
  if (raw.width !== PLOT_ANNOTATION_WIDTH || raw.height !== PLOT_ANNOTATION_HEIGHT) return null
  if (!Array.isArray(raw.items) || raw.items.length > INK_MAX_ITEMS) return null
  if (!raw.items.every(isStrictAnnotationItem)) return null
  const document = sanitizeInkDocument(raw)
  if (!document) return null
  if (document.width !== PLOT_ANNOTATION_WIDTH || document.height !== PLOT_ANNOTATION_HEIGHT) return null
  if (document.items.length !== raw.items.length) return null
  let total = 0
  for (let index = 0; index < raw.items.length; index += 1) {
    const source = raw.items[index] as Record<string, unknown>
    const item = document.items[index]
    if (!item || item.kind !== source.kind) return null
    if (item.kind === 'stroke') {
      if (!Array.isArray(source.points) || item.points.length !== source.points.length) return null
      total += item.points.length
    } else if (item.kind === 'shape') {
      total += 2
    }
    if (total > INK_MAX_POINTS) return null
  }
  return document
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
  const state: PlotState = {
    functions,
    xRange: [raw.xRange[0], raw.xRange[1]],
    yRange: [raw.yRange[0], raw.yRange[1]],
  }
  if (raw.annotation !== undefined && raw.annotation !== null) {
    const annotation = sanitizePlotAnnotation(raw.annotation)
    if (!annotation) return null
    state.annotation = annotation
  }
  return state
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
