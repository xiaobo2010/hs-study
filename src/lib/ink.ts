export const INK_DOCUMENT_VERSION = 1
export const INK_HISTORY_LIMIT = 50
export const INK_MAX_ITEMS = 5000
export const INK_MAX_POINTS = 20000
export const INK_MAX_DIMENSION = 10000
export const INK_DEFAULT_PRESSURE = 0.5
export const INK_HIGHLIGHTER_ALPHA = 0.35

export type InkPointerType = 'pen' | 'touch' | 'mouse'
export type InkTool = 'pen' | 'highlighter' | 'eraser'
export type InkDash = 'solid' | 'dashed' | 'dotted'
export type InkShapeKind = 'line' | 'rect' | 'circle' | 'ellipse' | 'triangle'
export type InkAxesKind = 'cartesian' | 'polar'

export interface InkPoint {
  x: number
  y: number
  pressure: number
  time: number
  pointerType?: InkPointerType
}

export interface InkStyle {
  color: string
  width: number
  lineDash: InkDash
}

export interface InkStroke {
  id: string
  kind: 'stroke'
  tool: 'pen' | 'highlighter'
  style: InkStyle
  points: InkPoint[]
}

export interface InkShape {
  id: string
  kind: 'shape'
  shape: InkShapeKind
  style: InkStyle
  start: InkPoint
  end: InkPoint
}

export interface InkAxes {
  id: string
  kind: 'axes'
  axes: InkAxesKind
  style: InkStyle
  x: number
  y: number
  width: number
  height: number
  step?: number
}

export type InkItem = InkStroke | InkShape | InkAxes

export interface InkDocument {
  version: 1
  width: number
  height: number
  items: InkItem[]
}

export interface InkHistory {
  past: InkDocument[]
  present: InkDocument
  future: InkDocument[]
}

export interface InkRect {
  x: number
  y: number
  width: number
  height: number
}

export interface InkBounds {
  minX: number
  minY: number
  maxX: number
  maxY: number
}

export interface InkPointerSample {
  clientX: number
  clientY: number
  pointerId?: number
  pointerType?: string
  pressure?: number
  timeStamp?: number
  button?: number
  buttons?: number
}

export interface InkViewportRect {
  left: number
  top: number
  width: number
  height: number
}

export interface InkPointerOptions {
  allowTouch?: boolean
  button?: number
}

export interface InkRenderOptions {
  width?: number
  height?: number
  devicePixelRatio?: number
  background?: string | null
  photo?: CanvasImageSource | null
  photoFit?: 'contain' | 'cover' | 'stretch'
}

const INK_COLORS = new Set(['#30302e', '#a54732', '#52634c', '#876044', '#326d76', '#a44e63'])
const INK_DASHES = new Set<InkDash>(['solid', 'dashed', 'dotted'])
const INK_SHAPES = new Set<InkShapeKind>(['line', 'rect', 'circle', 'ellipse', 'triangle'])
const INK_AXES = new Set<InkAxesKind>(['cartesian', 'polar'])
const POINTER_TYPES = new Set<InkPointerType>(['pen', 'touch', 'mouse'])
const COLOR_PATTERN = /^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$/

let inkIdSequence = 0

export function createInkId(prefix = 'ink'): string {
  inkIdSequence += 1
  return `${prefix}-${Date.now().toString(36)}-${inkIdSequence.toString(36)}`
}

function finite(value: unknown, fallback: number): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value))
}

function positive(value: unknown, fallback: number, max: number): number {
  const number = finite(value, fallback)
  return number > 0 ? Math.min(number, max) : fallback
}

export function normalizeInkPressure(pressure: unknown, pointerType?: InkPointerType): number {
  if (pointerType !== 'pen') return INK_DEFAULT_PRESSURE
  return typeof pressure === 'number' && Number.isFinite(pressure)
    ? clamp(pressure, 0, 1)
    : INK_DEFAULT_PRESSURE
}

export function normalizeInkPointerType(pointerType: unknown): InkPointerType | undefined {
  return typeof pointerType === 'string' && POINTER_TYPES.has(pointerType as InkPointerType)
    ? (pointerType as InkPointerType)
    : undefined
}

export function normalizeInkColor(color: unknown, fallback = '#30302e'): string {
  if (typeof color !== 'string') return fallback
  const value = color.trim().toLowerCase()
  if (COLOR_PATTERN.test(value)) return value
  return INK_COLORS.has(value) ? value : fallback
}

export function normalizeInkStyle(style: Partial<InkStyle> | null | undefined): InkStyle {
  const source = style ?? {}
  return {
    color: normalizeInkColor(source.color),
    width: clamp(positive(source.width, 4, 64), 0.5, 64),
    lineDash: source.lineDash && INK_DASHES.has(source.lineDash) ? source.lineDash : 'solid',
  }
}

export function sanitizeInkPoint(input: unknown): InkPoint | null {
  if (!input || typeof input !== 'object' || Array.isArray(input)) return null
  const raw = input as Record<string, unknown>
  if (typeof raw.x !== 'number' || typeof raw.y !== 'number') return null
  if (!Number.isFinite(raw.x) || !Number.isFinite(raw.y)) return null
  if (Math.abs(raw.x) > INK_MAX_DIMENSION || Math.abs(raw.y) > INK_MAX_DIMENSION) return null
  const pointerType = normalizeInkPointerType(raw.pointerType)
  const point: InkPoint = {
    x: raw.x,
    y: raw.y,
    pressure: normalizeInkPressure(raw.pressure, pointerType),
    time: Math.max(0, finite(raw.time, 0)),
  }
  if (pointerType) point.pointerType = pointerType
  return point
}

export function inkPointFromPointer(
  sample: InkPointerSample,
  rect: InkViewportRect,
  document: Pick<InkDocument, 'width' | 'height'>,
): InkPoint {
  const ratioX = document.width / Math.max(1, rect.width)
  const ratioY = document.height / Math.max(1, rect.height)
  const pointerType = normalizeInkPointerType(sample.pointerType)
  const point: InkPoint = {
    x: clamp((sample.clientX - rect.left) * ratioX, 0, document.width),
    y: clamp((sample.clientY - rect.top) * ratioY, 0, document.height),
    pressure: normalizeInkPressure(sample.pressure, pointerType),
    time: Math.max(0, finite(sample.timeStamp, Date.now())),
  }
  if (pointerType) point.pointerType = pointerType
  return point
}

export function shouldStartInkPointer(
  sample: InkPointerSample,
  activePointerId: number | null,
  options: InkPointerOptions = {},
): boolean {
  if (activePointerId !== null) return false
  const pointerType = normalizeInkPointerType(sample.pointerType) ?? 'mouse'
  if (pointerType === 'touch' && options.allowTouch === false) return false
  const button = sample.button ?? options.button ?? 0
  if (pointerType === 'mouse') return button === 0 && (sample.buttons ?? 1) !== 0
  if (pointerType === 'pen') return button === 0 || button === -1
  return button === 0
}

export function createInkDocument(width: number, height: number, items: InkItem[] = []): InkDocument {
  return {
    version: INK_DOCUMENT_VERSION,
    width: clamp(positive(width, 1000, INK_MAX_DIMENSION), 1, INK_MAX_DIMENSION),
    height: clamp(positive(height, 1000, INK_MAX_DIMENSION), 1, INK_MAX_DIMENSION),
    items: items
      .map((item) => sanitizeInkItem(item))
      .filter((item): item is InkItem => item !== null)
      .slice(0, INK_MAX_ITEMS),
  }
}

function sanitizePoints(points: unknown): InkPoint[] {
  if (!Array.isArray(points)) return []
  const result: InkPoint[] = []
  for (const point of points) {
    const sanitized = sanitizeInkPoint(point)
    if (sanitized) result.push(sanitized)
    if (result.length >= INK_MAX_POINTS) break
  }
  return result
}

export function createInkStroke(
  tool: 'pen' | 'highlighter',
  style: Partial<InkStyle>,
  points: InkPoint[],
  id = createInkId('stroke'),
): InkStroke {
  return {
    id,
    kind: 'stroke',
    tool: tool === 'highlighter' ? 'highlighter' : 'pen',
    style: normalizeInkStyle(style),
    points: sanitizePoints(points),
  }
}

export function createInkShape(
  shape: InkShapeKind,
  style: Partial<InkStyle>,
  start: InkPoint,
  end: InkPoint,
  id = createInkId('shape'),
): InkShape {
  return {
    id,
    kind: 'shape',
    shape: INK_SHAPES.has(shape) ? shape : 'line',
    style: normalizeInkStyle(style),
    start: sanitizeInkPoint(start) ?? { x: 0, y: 0, pressure: INK_DEFAULT_PRESSURE, time: 0 },
    end: sanitizeInkPoint(end) ?? { x: 0, y: 0, pressure: INK_DEFAULT_PRESSURE, time: 0 },
  }
}

export function createInkAxes(
  axes: InkAxesKind,
  style: Partial<InkStyle>,
  box: { x: number; y: number; width: number; height: number },
  step?: number,
  id = createInkId('axes'),
): InkAxes {
  const item: InkAxes = {
    id,
    kind: 'axes',
    axes: INK_AXES.has(axes) ? axes : 'cartesian',
    style: normalizeInkStyle(style),
    x: finite(box.x, 0),
    y: finite(box.y, 0),
    width: positive(box.width, 400, INK_MAX_DIMENSION),
    height: positive(box.height, 400, INK_MAX_DIMENSION),
  }
  if (typeof step === 'number' && Number.isFinite(step) && step > 0) {
    item.step = Math.min(Math.max(step, 1), 1000)
  }
  return item
}

export function sanitizeInkItem(input: unknown): InkItem | null {
  if (!input || typeof input !== 'object' || Array.isArray(input)) return null
  const raw = input as Record<string, unknown>
  const kind = raw.kind
  const id = typeof raw.id === 'string' && raw.id.trim() ? raw.id.trim().slice(0, 80) : createInkId()
  if (kind === 'stroke') {
    const tool = raw.tool === 'highlighter' ? 'highlighter' : 'pen'
    const points = sanitizePoints(raw.points)
    if (!points.length) return null
    return { id, kind: 'stroke', tool, style: normalizeInkStyle(raw.style as Partial<InkStyle>), points }
  }
  if (kind === 'shape') {
    const start = sanitizeInkPoint(raw.start)
    const end = sanitizeInkPoint(raw.end)
    if (!start || !end) return null
    const shape = INK_SHAPES.has(raw.shape as InkShapeKind) ? (raw.shape as InkShapeKind) : 'line'
    return { id, kind: 'shape', shape, style: normalizeInkStyle(raw.style as Partial<InkStyle>), start, end }
  }
  if (kind === 'axes') {
    const axes = INK_AXES.has(raw.axes as InkAxesKind) ? (raw.axes as InkAxesKind) : 'cartesian'
    const x = finite(raw.x, NaN)
    const y = finite(raw.y, NaN)
    if (!Number.isFinite(x) || !Number.isFinite(y)) return null
    const item: InkAxes = {
      id,
      kind: 'axes',
      axes,
      style: normalizeInkStyle(raw.style as Partial<InkStyle>),
      x,
      y,
      width: positive(raw.width, 400, INK_MAX_DIMENSION),
      height: positive(raw.height, 400, INK_MAX_DIMENSION),
    }
    if (typeof raw.step === 'number' && Number.isFinite(raw.step) && raw.step > 0) {
      item.step = Math.min(Math.max(raw.step, 1), 1000)
    }
    return item
  }
  return null
}

export function appendInkPoint(stroke: InkStroke, point: InkPoint): InkStroke {
  const sanitized = sanitizeInkPoint(point)
  if (!sanitized || stroke.points.length >= INK_MAX_POINTS) return stroke
  return { ...stroke, points: [...stroke.points, sanitized] }
}

export function finalizeInkStroke(stroke: InkStroke): InkStroke | null {
  const points = sanitizePoints(stroke.points)
  return points.length ? { ...stroke, points } : null
}

export function addInkItem(document: InkDocument, item: InkItem): InkDocument {
  const sanitized = item.kind === 'stroke'
    ? finalizeInkStroke(item as InkStroke)
    : sanitizeInkItem(item)
  if (!sanitized) return document
  const items = document.items.filter((existing) => existing.id !== sanitized.id)
  items.push(sanitized)
  return { ...document, items: items.slice(-INK_MAX_ITEMS) }
}

export function removeInkItem(document: InkDocument, id: string): InkDocument {
  const items = document.items.filter((item) => item.id !== id)
  return items.length === document.items.length ? document : { ...document, items }
}

export function inkItemBounds(item: InkItem): InkBounds {
  if (item.kind === 'stroke') {
    let minX = Infinity
    let minY = Infinity
    let maxX = -Infinity
    let maxY = -Infinity
    for (const point of item.points) {
      minX = Math.min(minX, point.x)
      minY = Math.min(minY, point.y)
      maxX = Math.max(maxX, point.x)
      maxY = Math.max(maxY, point.y)
    }
    if (!Number.isFinite(minX)) return { minX: 0, minY: 0, maxX: 0, maxY: 0 }
    return { minX, minY, maxX, maxY }
  }
  if (item.kind === 'shape') {
    return {
      minX: Math.min(item.start.x, item.end.x),
      minY: Math.min(item.start.y, item.end.y),
      maxX: Math.max(item.start.x, item.end.x),
      maxY: Math.max(item.start.y, item.end.y),
    }
  }
  return {
    minX: item.x - item.width / 2,
    minY: item.y - item.height / 2,
    maxX: item.x + item.width / 2,
    maxY: item.y + item.height / 2,
  }
}

function distanceToSegmentSquared(
  px: number, py: number, ax: number, ay: number, bx: number, by: number,
): number {
  const dx = bx - ax
  const dy = by - ay
  if (dx === 0 && dy === 0) return (px - ax) ** 2 + (py - ay) ** 2
  const t = clamp(((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy), 0, 1)
  const x = ax + t * dx
  const y = ay + t * dy
  return (px - x) ** 2 + (py - y) ** 2
}

function distanceToPolyline(
  px: number, py: number, points: Array<{ x: number; y: number }>, close = false,
): number {
  if (!points.length) return Infinity
  let best = Infinity
  for (let index = 1; index < points.length; index += 1) {
    best = Math.min(best, distanceToSegmentSquared(px, py, points[index - 1].x, points[index - 1].y, points[index].x, points[index].y))
  }
  if (close && points.length > 1) {
    const first = points[0]
    const last = points[points.length - 1]
    best = Math.min(best, distanceToSegmentSquared(px, py, last.x, last.y, first.x, first.y))
  }
  return best
}

export function inkItemWidthAt(item: InkItem, point?: InkPoint): number {
  if (item.kind !== 'stroke' || !point || point.pointerType !== 'pen') return item.style.width
  return Math.max(0.5, item.style.width * (0.4 + 0.6 * clamp(point.pressure, 0, 1)))
}

function pointsAlongEllipse(cx: number, cy: number, rx: number, ry: number, steps = 72): Array<{ x: number; y: number }> {
  const points: Array<{ x: number; y: number }> = []
  for (let index = 0; index <= steps; index += 1) {
    const angle = (Math.PI * 2 * index) / steps
    points.push({ x: cx + Math.cos(angle) * rx, y: cy + Math.sin(angle) * ry })
  }
  return points
}

function axesCenter(item: InkAxes): { x: number; y: number } {
  return { x: item.x, y: item.y }
}

function shapePolyline(item: InkShape): Array<{ x: number; y: number }> {
  const bounds = inkItemBounds(item)
  const cx = (bounds.minX + bounds.maxX) / 2
  const cy = (bounds.minY + bounds.maxY) / 2
  if (item.shape === 'line') return [{ x: item.start.x, y: item.start.y }, { x: item.end.x, y: item.end.y }]
  if (item.shape === 'rect') {
    return [
      { x: bounds.minX, y: bounds.minY },
      { x: bounds.maxX, y: bounds.minY },
      { x: bounds.maxX, y: bounds.maxY },
      { x: bounds.minX, y: bounds.maxY },
    ]
  }
  if (item.shape === 'circle') {
    const radius = Math.min(bounds.maxX - bounds.minX, bounds.maxY - bounds.minY) / 2
    return pointsAlongEllipse(cx, cy, Math.max(radius, 0.5), Math.max(radius, 0.5))
  }
  if (item.shape === 'ellipse') {
    return pointsAlongEllipse(cx, cy, Math.max((bounds.maxX - bounds.minX) / 2, 0.5), Math.max((bounds.maxY - bounds.minY) / 2, 0.5))
  }
  return [
    { x: cx, y: bounds.minY },
    { x: bounds.minX, y: bounds.maxY },
    { x: bounds.maxX, y: bounds.maxY },
  ]
}

export function isInkItemHit(item: InkItem, point: { x: number; y: number }, tolerance = 8): boolean {
  const hitRadius = Math.max(0.5, tolerance)
  if (item.kind === 'stroke') {
    if (!item.points.length) return false
    if (item.points.length === 1) {
      const only = item.points[0]
      return Math.hypot(point.x - only.x, point.y - only.y) <= hitRadius + inkItemWidthAt(item, only) / 2
    }
    for (let index = 1; index < item.points.length; index += 1) {
      const previous = item.points[index - 1]
      const current = item.points[index]
      const limit = hitRadius + Math.max(inkItemWidthAt(item, previous), inkItemWidthAt(item, current)) / 2
      if (distanceToSegmentSquared(point.x, point.y, previous.x, previous.y, current.x, current.y) <= limit * limit) {
        return true
      }
    }
    return false
  }
  if (item.kind === 'shape') {
    const path = shapePolyline(item)
    const close = item.shape !== 'line'
    return distanceToPolyline(point.x, point.y, path, close) <= (hitRadius + item.style.width / 2) ** 2
  }
  const center = axesCenter(item)
  if (item.axes === 'cartesian') {
    const halfWidth = item.width / 2
    const halfHeight = item.height / 2
    const vertical = distanceToSegmentSquared(point.x, point.y, center.x, center.y - halfHeight, center.x, center.y + halfHeight)
    const horizontal = distanceToSegmentSquared(point.x, point.y, center.x - halfWidth, center.y, center.x + halfWidth, center.y)
    return Math.min(vertical, horizontal) <= (hitRadius + item.style.width / 2) ** 2
  }
  const radius = Math.min(item.width, item.height) / 2
  const distance = Math.hypot(point.x - center.x, point.y - center.y)
  const ringStep = Math.max(1, item.step ?? Math.max(20, radius / 5))
  for (let ring = ringStep; ring <= radius + 0.5; ring += ringStep) {
    if (Math.abs(distance - ring) <= hitRadius + item.style.width / 2) return true
  }
  if (Math.abs(distance - radius) <= hitRadius + item.style.width / 2) return true
  if (distance > radius + hitRadius) return false
  for (let angle = 0; angle < 360; angle += 45) {
    const radians = (angle * Math.PI) / 180
    const x = center.x + Math.cos(radians) * radius
    const y = center.y + Math.sin(radians) * radius
    if (distanceToSegmentSquared(point.x, point.y, center.x, center.y, x, y) <= (hitRadius + item.style.width / 2) ** 2) {
      return true
    }
  }
  return false
}

export function hitTestInk(document: InkDocument, point: { x: number; y: number }, tolerance = 8): string | null {
  for (let index = document.items.length - 1; index >= 0; index -= 1) {
    const item = document.items[index]
    if (isInkItemHit(item, point, tolerance)) return item.id
  }
  return null
}

export function eraseInkAt(
  document: InkDocument,
  point: { x: number; y: number },
  tolerance = 8,
): { document: InkDocument; removedIds: string[] } {
  const id = hitTestInk(document, point, tolerance)
  if (!id) return { document, removedIds: [] }
  return { document: removeInkItem(document, id), removedIds: [id] }
}

export function eraseInkAlongPath(
  document: InkDocument,
  points: Array<{ x: number; y: number }>,
  tolerance = 8,
): { document: InkDocument; removedIds: string[] } {
  let current = document
  const removedIds: string[] = []
  for (const point of points) {
    const result = eraseInkAt(current, point, tolerance)
    current = result.document
    removedIds.push(...result.removedIds)
  }
  return { document: current, removedIds }
}

function documentsEqual(left: InkDocument, right: InkDocument): boolean {
  return left === right || JSON.stringify(left) === JSON.stringify(right)
}

export function createInkHistory(document: InkDocument): InkHistory {
  return { past: [], present: document, future: [] }
}

export function commitInkHistory(history: InkHistory, next: InkDocument): InkHistory {
  if (documentsEqual(history.present, next)) return history
  return {
    past: [...history.past, history.present].slice(-INK_HISTORY_LIMIT),
    present: next,
    future: [],
  }
}

export function undoInkHistory(history: InkHistory): InkHistory {
  if (!history.past.length) return history
  const previous = history.past[history.past.length - 1]
  return {
    past: history.past.slice(0, -1),
    present: previous,
    future: [history.present, ...history.future].slice(0, INK_HISTORY_LIMIT),
  }
}

export function redoInkHistory(history: InkHistory): InkHistory {
  if (!history.future.length) return history
  const next = history.future[0]
  return {
    past: [...history.past, history.present].slice(-INK_HISTORY_LIMIT),
    present: next,
    future: history.future.slice(1),
  }
}

export function sanitizeInkDocument(input: unknown): InkDocument | null {
  if (!input || typeof input !== 'object' || Array.isArray(input)) return null
  const raw = input as Record<string, unknown>
  if (raw.version !== INK_DOCUMENT_VERSION) return null
  const width = positive(raw.width, NaN, INK_MAX_DIMENSION)
  const height = positive(raw.height, NaN, INK_MAX_DIMENSION)
  if (!Number.isFinite(width) || !Number.isFinite(height) || !Array.isArray(raw.items)) return null
  const items: InkItem[] = []
  for (const entry of raw.items) {
    if (items.length >= INK_MAX_ITEMS) break
    const item = sanitizeInkItem(entry)
    if (item) items.push(item)
  }
  return { version: INK_DOCUMENT_VERSION, width, height, items }
}

export function serializeInkDocument(document: InkDocument): string {
  return JSON.stringify(document)
}

export function parseInkDocument(raw: string | null | undefined): InkDocument | null {
  if (!raw) return null
  try {
    return sanitizeInkDocument(JSON.parse(raw))
  } catch {
    return null
  }
}

export function inkDashPattern(lineDash: InkDash, width: number): number[] {
  const base = Math.max(0.5, width)
  if (lineDash === 'dashed') return [base * 2.5, base * 1.8]
  if (lineDash === 'dotted') return [0, Math.max(2, base * 1.6)]
  return []
}

function applyInkStyle(context: CanvasRenderingContext2D, style: InkStyle): void {
  context.strokeStyle = style.color
  context.fillStyle = style.color
  context.lineWidth = style.width
  context.lineCap = 'round'
  context.lineJoin = 'round'
  context.lineDashOffset = 0
  context.setLineDash(inkDashPattern(style.lineDash, style.width))
}

function drawInkStroke(context: CanvasRenderingContext2D, stroke: InkStroke): void {
  context.save()
  applyInkStyle(context, stroke.style)
  const dotted = stroke.style.lineDash === 'dotted'
  const dashed = stroke.style.lineDash === 'dashed'
  if (stroke.tool === 'highlighter') {
    context.globalAlpha = INK_HIGHLIGHTER_ALPHA
    context.lineCap = dotted ? 'round' : 'butt'
  } else {
    context.lineCap = dashed ? 'butt' : 'round'
  }
  if (stroke.points.length === 1) {
    const point = stroke.points[0]
    context.beginPath()
    context.arc(point.x, point.y, Math.max(0.5, inkItemWidthAt(stroke, point) / 2), 0, Math.PI * 2)
    context.fill()
    context.restore()
    return
  }
  let distance = 0
  for (let index = 1; index < stroke.points.length; index += 1) {
    const previous = stroke.points[index - 1]
    const current = stroke.points[index]
    context.lineWidth = Math.max(
      0.5,
      (inkItemWidthAt(stroke, previous) + inkItemWidthAt(stroke, current)) / 2,
    )
    context.lineDashOffset = stroke.style.lineDash === 'solid' || distance === 0 ? 0 : -distance
    context.beginPath()
    context.moveTo(previous.x, previous.y)
    context.lineTo(current.x, current.y)
    context.stroke()
    distance += Math.hypot(current.x - previous.x, current.y - previous.y)
  }
  context.restore()
}

function drawInkShape(context: CanvasRenderingContext2D, shape: InkShape): void {
  context.save()
  applyInkStyle(context, shape.style)
  const bounds = inkItemBounds(shape)
  const cx = (bounds.minX + bounds.maxX) / 2
  const cy = (bounds.minY + bounds.maxY) / 2
  context.beginPath()
  if (shape.shape === 'line') {
    context.moveTo(shape.start.x, shape.start.y)
    context.lineTo(shape.end.x, shape.end.y)
  } else if (shape.shape === 'rect') {
    context.strokeRect(bounds.minX, bounds.minY, bounds.maxX - bounds.minX, bounds.maxY - bounds.minY)
    context.restore()
    return
  } else if (shape.shape === 'circle') {
    const radius = Math.max(0.5, Math.min(bounds.maxX - bounds.minX, bounds.maxY - bounds.minY) / 2)
    context.arc(cx, cy, radius, 0, Math.PI * 2)
  } else if (shape.shape === 'ellipse') {
    context.ellipse(
      cx,
      cy,
      Math.max(0.5, (bounds.maxX - bounds.minX) / 2),
      Math.max(0.5, (bounds.maxY - bounds.minY) / 2),
      0,
      0,
      Math.PI * 2,
    )
  } else {
    context.moveTo(cx, bounds.minY)
    context.lineTo(bounds.minX, bounds.maxY)
    context.lineTo(bounds.maxX, bounds.maxY)
    context.closePath()
  }
  context.stroke()
  context.restore()
}

function drawInkAxes(context: CanvasRenderingContext2D, axes: InkAxes): void {
  context.save()
  applyInkStyle(context, axes.style)
  const halfWidth = axes.width / 2
  const halfHeight = axes.height / 2
  if (axes.axes === 'cartesian') {
    const stepValue = Math.max(1, axes.step ?? Math.max(20, Math.min(axes.width, axes.height) / 10))
    context.globalAlpha = 0.3
    for (let x = axes.x - halfWidth; x <= axes.x + halfWidth; x += stepValue) {
      context.beginPath()
      context.moveTo(x, axes.y - halfHeight)
      context.lineTo(x, axes.y + halfHeight)
      context.stroke()
    }
    for (let y = axes.y - halfHeight; y <= axes.y + halfHeight; y += stepValue) {
      context.beginPath()
      context.moveTo(axes.x - halfWidth, y)
      context.lineTo(axes.x + halfWidth, y)
      context.stroke()
    }
    context.globalAlpha = 1
    context.beginPath()
    context.moveTo(axes.x - halfWidth, axes.y)
    context.lineTo(axes.x + halfWidth, axes.y)
    context.moveTo(axes.x, axes.y - halfHeight)
    context.lineTo(axes.x, axes.y + halfHeight)
    context.stroke()
    context.restore()
    return
  }
  const radius = Math.max(0.5, Math.min(axes.width, axes.height) / 2)
  const ringStep = Math.max(1, axes.step ?? Math.max(20, radius / 5))
  context.globalAlpha = 0.45
  for (let ring = ringStep; ring <= radius; ring += ringStep) {
    context.beginPath()
    context.arc(axes.x, axes.y, ring, 0, Math.PI * 2)
    context.stroke()
  }
  context.globalAlpha = 1
  for (let angle = 0; angle < 360; angle += 45) {
    const radians = (angle * Math.PI) / 180
    context.beginPath()
    context.moveTo(axes.x, axes.y)
    context.lineTo(axes.x + Math.cos(radians) * radius, axes.y + Math.sin(radians) * radius)
    context.stroke()
  }
  context.restore()
}

function drawInkPhoto(
  context: CanvasRenderingContext2D,
  source: CanvasImageSource,
  document: InkDocument,
  fit: 'contain' | 'cover' | 'stretch',
): void {
  const image = source as unknown as {
    width?: number
    height?: number
    naturalWidth?: number
    naturalHeight?: number
  }
  const sourceWidth = image.naturalWidth ?? image.width ?? 0
  const sourceHeight = image.naturalHeight ?? image.height ?? 0
  if (!sourceWidth || !sourceHeight) return
  if (fit === 'stretch') {
    context.drawImage(source, 0, 0, document.width, document.height)
    return
  }
  const scaleX = document.width / sourceWidth
  const scaleY = document.height / sourceHeight
  const scale = fit === 'cover' ? Math.max(scaleX, scaleY) : Math.min(scaleX, scaleY)
  const width = sourceWidth * scale
  const height = sourceHeight * scale
  context.drawImage(
    source,
    (document.width - width) / 2,
    (document.height - height) / 2,
    width,
    height,
  )
}

export function renderInkDocument(
  context: CanvasRenderingContext2D,
  document: InkDocument,
  options: InkRenderOptions = {},
): void {
  const width = positive(options.width, document.width, INK_MAX_DIMENSION)
  const height = positive(options.height, document.height, INK_MAX_DIMENSION)
  const dpr = clamp(finite(options.devicePixelRatio, 1), 1, 4)
  context.save()
  context.setTransform(dpr, 0, 0, dpr, 0, 0)
  if (options.background) {
    context.fillStyle = options.background
    context.fillRect(0, 0, width, height)
  } else {
    context.clearRect(0, 0, width, height)
  }
  context.scale(width / document.width, height / document.height)
  if (options.photo) drawInkPhoto(context, options.photo, document, options.photoFit ?? 'contain')
  for (const item of document.items) {
    if (item.kind === 'stroke') drawInkStroke(context, item)
    else if (item.kind === 'shape') drawInkShape(context, item)
    else drawInkAxes(context, item)
  }
  context.restore()
}

export function renderInkToCanvas(
  canvas: HTMLCanvasElement,
  document: InkDocument,
  options: InkRenderOptions = {},
): void {
  const width = positive(options.width ?? canvas.clientWidth, document.width, INK_MAX_DIMENSION)
  const height = positive(options.height ?? canvas.clientHeight, document.height, INK_MAX_DIMENSION)
  const dpr = clamp(
    finite(options.devicePixelRatio ?? (typeof globalThis.devicePixelRatio === 'number' ? globalThis.devicePixelRatio : 1), 1),
    1,
    4,
  )
  canvas.width = Math.max(1, Math.round(width * dpr))
  canvas.height = Math.max(1, Math.round(height * dpr))
  const context = canvas.getContext('2d')
  if (!context) return
  renderInkDocument(context, document, { ...options, width, height, devicePixelRatio: dpr })
}
