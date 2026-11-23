import assert from 'node:assert/strict'
import test from 'node:test'
import {
  createInkAxes,
  createInkDocument,
  createInkShape,
  createInkStroke,
  type InkDocument,
} from '../../src/lib/ink.js'
import {
  PLOT_ANNOTATION_HEIGHT,
  PLOT_ANNOTATION_WIDTH,
  parsePlotState,
  sanitizePlotAnnotation,
  sanitizePlotState,
  serializePlotState,
  type PlotState,
} from '../../src/lib/math-lab.js'

function sampleDocument(): InkDocument {
  return createInkDocument(PLOT_ANNOTATION_WIDTH, PLOT_ANNOTATION_HEIGHT, [
    createInkStroke(
      'pen',
      { color: '#30302e', width: 4.5, lineDash: 'solid' },
      [
        { x: 12.5, y: 18, pressure: 0.42, time: 1680000000000, pointerType: 'pen' },
        { x: 34, y: 56.25, pressure: 0.78, time: 1680000000016, pointerType: 'pen' },
      ],
      'stroke-1',
    ),
    createInkShape(
      'rect',
      { color: '#a54732', width: 3, lineDash: 'dashed' },
      { x: 100, y: 120, pressure: 0.5, time: 1680000000100 },
      { x: 300, y: 260, pressure: 0.5, time: 1680000000101 },
      'shape-1',
    ),
    createInkAxes(
      'cartesian',
      { color: '#326d76', width: 2, lineDash: 'dotted' },
      { x: 380, y: 220, width: 260, height: 180 },
      20,
      'axes-1',
    ),
  ])
}

function sampleState(annotation?: InkDocument | null): PlotState {
  const state: PlotState = {
    functions: [{ expression: 'x^2', color: '#12abef', visible: true }],
    xRange: [-5, 5],
    yRange: [-2, 10],
  }
  if (annotation !== undefined) state.annotation = annotation as InkDocument
  return state
}

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

test('legacy plot state without annotation still parses', () => {
  const parsed = sanitizePlotState(sampleState())
  assert.ok(parsed)
  assert.equal(parsed.annotation, undefined)
  assert.equal(JSON.stringify(parsed).includes('annotation'), false)

  const restored = parsePlotState(serializePlotState({ ...sampleState(), annotation: undefined }))
  assert.ok(restored)
  assert.equal(restored.annotation, undefined)
})

test('null annotation is treated as absent for compatibility', () => {
  const parsed = sanitizePlotState({ ...sampleState(), annotation: null })
  assert.ok(parsed)
  assert.equal(parsed.annotation, undefined)
})

test('real ink annotation round trips through state serialization', () => {
  const document = sampleDocument()
  const parsed = sanitizePlotState(sampleState(document))
  assert.ok(parsed)
  assert.ok(parsed.annotation)
  assert.deepEqual(parsed.annotation, document)
  assert.equal(parsed.annotation.width, 760)
  assert.equal(parsed.annotation.height, 440)
  assert.equal(parsed.annotation.items.length, 3)
  assert.equal(parsed.annotation.items[0].kind, 'stroke')
  assert.equal((parsed.annotation.items[0] as { points: unknown[] }).points.length, 2)

  const restored = parsePlotState(serializePlotState(parsed))
  assert.ok(restored)
  assert.deepEqual(restored.annotation, document)
})

test('invalid annotation rejects the whole plot state instead of dropping it', () => {
  const document = sampleDocument()
  const mutations: Array<(doc: InkDocument) => void> = [
    (doc) => {
      ;(doc as unknown as Record<string, unknown>).version = 2
    },
    (doc) => {
      doc.width = 800
    },
    (doc) => {
      doc.height = 400
    },
    (doc) => {
      ;(doc as unknown as Record<string, unknown>).unexpected = true
    },
    (doc) => {
      ;(doc.items[0] as unknown as Record<string, unknown>).tool = 'eraser'
    },
    (doc) => {
      ;(doc.items[0] as unknown as Record<string, unknown>).id = ''
    },
    (doc) => {
      ;(doc.items[0] as unknown as { style: Record<string, unknown> }).style.color = 'red'
    },
    (doc) => {
      ;(doc.items[0] as unknown as { style: Record<string, unknown> }).style.width = 100
    },
    (doc) => {
      ;(doc.items[0] as unknown as { style: Record<string, unknown> }).style.lineDash = 'wavy'
    },
    (doc) => {
      ;(doc.items[0] as unknown as { points: Array<Record<string, unknown>> }).points[0]!.x = 10001
    },
    (doc) => {
      ;(doc.items[0] as unknown as { points: Array<Record<string, unknown>> }).points[0]!.pressure = 1.5
    },
    (doc) => {
      ;(doc.items[0] as unknown as { points: Array<Record<string, unknown>> }).points[0]!.unknown = 1
    },
    (doc) => {
      ;(doc.items[0] as unknown as { points: unknown[] }).points = []
    },
    (doc) => {
      ;(doc.items[1] as unknown as Record<string, unknown>).kind = 'scribble'
    },
  ]
  for (const mutate of mutations) {
    const broken = clone(document)
    mutate(broken)
    assert.equal(sanitizePlotAnnotation(broken), null)
    assert.equal(sanitizePlotState(sampleState(broken)), null)
  }
})

test('annotation canvas must match the shared 760x440 contract', () => {
  const document = sampleDocument()
  document.width = 760.5
  assert.equal(sanitizePlotAnnotation(document), null)
  document.width = 760
  document.height = 439
  assert.equal(sanitizePlotAnnotation(document), null)
})

test('null optional pointerType and step are tolerated on restore', () => {
  const document = clone(sampleDocument())
  ;(document.items[1] as unknown as { start: Record<string, unknown> }).start.pointerType = null
  ;(document.items[2] as unknown as Record<string, unknown>).step = null
  const parsed = sanitizePlotState(sampleState(document))
  assert.ok(parsed)
  assert.ok(parsed.annotation)
  assert.equal(parsed.annotation.items[2].kind, 'axes')
  assert.equal((parsed.annotation.items[2] as { step?: number }).step, undefined)
})
