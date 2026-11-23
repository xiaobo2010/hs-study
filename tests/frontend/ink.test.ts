import assert from 'node:assert/strict'
import test from 'node:test'
import {
  addInkItem,
  appendInkPoint,
  commitInkHistory,
  createInkAxes,
  createInkDocument,
  createInkHistory,
  createInkShape,
  createInkStroke,
  eraseInkAlongPath,
  eraseInkAt,
  finalizeInkStroke,
  hitTestInk,
  inkDashPattern,
  inkItemBounds,
  inkItemWidthAt,
  inkPointFromPointer,
  isInkItemHit,
  normalizeInkColor,
  normalizeInkPressure,
  parseInkDocument,
  redoInkHistory,
  removeInkItem,
  renderInkDocument,
  renderInkToCanvas,
  sanitizeInkDocument,
  serializeInkDocument,
  shouldStartInkPointer,
  undoInkHistory,
  type InkPoint,
  type InkStroke,
} from '../../src/lib/ink.js'

function point(x: number, y: number, extra: Partial<InkPoint> = {}): InkPoint {
  return { x, y, pressure: 0.5, time: 1, ...extra }
}

interface RecordedCall {
  method: string
  args: unknown[]
  alpha?: number
  lineWidth?: number
  lineDash?: number[]
  lineCap?: string
  lineDashOffset?: number
}

function recorder() {
  const calls: RecordedCall[] = []
  const context = {
    strokeStyle: '#000',
    fillStyle: '#000',
    lineWidth: 1,
    lineCap: 'butt',
    lineJoin: 'miter',
    globalAlpha: 1,
    lineDashOffset: 0,
    setTransform: (...args: unknown[]) => calls.push({ method: 'setTransform', args }),
    save: () => calls.push({ method: 'save', args: [] }),
    restore: () => calls.push({ method: 'restore', args: [] }),
    clearRect: (...args: unknown[]) => calls.push({ method: 'clearRect', args }),
    fillRect: (...args: unknown[]) => calls.push({ method: 'fillRect', args }),
    scale: (...args: unknown[]) => calls.push({ method: 'scale', args }),
    beginPath: () => calls.push({ method: 'beginPath', args: [] }),
    moveTo: (...args: unknown[]) => calls.push({ method: 'moveTo', args }),
    lineTo: (...args: unknown[]) => calls.push({ method: 'lineTo', args }),
    stroke: () =>
      calls.push({
        method: 'stroke',
        args: [],
        alpha: context.globalAlpha,
        lineWidth: context.lineWidth,
        lineDash: (context as unknown as { dash?: number[] }).dash,
        lineCap: context.lineCap,
        lineDashOffset: context.lineDashOffset,
      }),
    arc: (...args: unknown[]) => calls.push({ method: 'arc', args }),
    ellipse: (...args: unknown[]) => calls.push({ method: 'ellipse', args }),
    closePath: () => calls.push({ method: 'closePath', args: [] }),
    fill: () => calls.push({ method: 'fill', args: [] }),
    strokeRect: (...args: unknown[]) => calls.push({ method: 'strokeRect', args }),
    setLineDash: (pattern: number[]) => {
      ;(context as unknown as { dash?: number[] }).dash = pattern
      calls.push({ method: 'setLineDash', args: [pattern] })
    },
    drawImage: (...args: unknown[]) => calls.push({ method: 'drawImage', args }),
  }
  return { context, calls }
}

test('pointer mapping clamps to document coordinates and normalizes pressure', () => {
  const document = { width: 1000, height: 500 }
  const rect = { left: 10, top: 20, width: 500, height: 250 }
  const middle = inkPointFromPointer(
    { clientX: 260, clientY: 145, pointerType: 'pen', pressure: 0.8, timeStamp: 123 },
    rect,
    document,
  )
  assert.deepEqual(middle, { x: 500, y: 250, pressure: 0.8, time: 123, pointerType: 'pen' })

  const outside = inkPointFromPointer(
    { clientX: -100, clientY: 999, pointerType: 'mouse', pressure: 0.9, timeStamp: 5 },
    rect,
    document,
  )
  assert.equal(outside.x, 0)
  assert.equal(outside.y, 500)
  assert.equal(outside.pressure, 0.5)

  const touch = inkPointFromPointer(
    { clientX: 20, clientY: 30, pointerType: 'touch', pressure: 0.2, timeStamp: 5 },
    rect,
    document,
  )
  assert.equal(touch.pressure, 0.5)
  assert.equal(touch.pointerType, 'touch')
})

test('pointer start rules separate pen, mouse and touch', () => {
  const sample = { clientX: 0, clientY: 0, pointerId: 7, button: 0, buttons: 1 }
  assert.equal(shouldStartInkPointer({ ...sample, pointerType: 'pen' }, null), true)
  assert.equal(shouldStartInkPointer({ ...sample, pointerType: 'pen' }, 7), false)
  assert.equal(shouldStartInkPointer({ ...sample, pointerType: 'mouse' }, null), true)
  assert.equal(shouldStartInkPointer({ ...sample, pointerType: 'mouse', button: 2 }, null), false)
  assert.equal(shouldStartInkPointer({ ...sample, pointerType: 'mouse', buttons: 0 }, null), false)
  assert.equal(shouldStartInkPointer({ ...sample, pointerType: 'touch' }, null), true)
  assert.equal(
    shouldStartInkPointer({ ...sample, pointerType: 'touch' }, null, { allowTouch: false }),
    false,
  )
})

test('pen pressure controls width while mouse and touch stay stable', () => {
  assert.equal(normalizeInkPressure(0.7, 'pen'), 0.7)
  assert.equal(normalizeInkPressure(2, 'pen'), 1)
  assert.equal(normalizeInkPressure(Number.NaN, 'pen'), 0.5)
  assert.equal(normalizeInkPressure(0.1, 'mouse'), 0.5)
  assert.equal(normalizeInkPressure(0.1, 'touch'), 0.5)

  const stroke = createInkStroke('pen', { width: 10 }, [
    point(0, 0, { pointerType: 'pen', pressure: 1 }),
    point(10, 0, { pointerType: 'pen', pressure: 0 }),
    point(20, 0, { pointerType: 'mouse', pressure: 0.1 }),
    point(30, 0, { pointerType: 'touch', pressure: 0.1 }),
  ])
  assert.equal(inkItemWidthAt(stroke, stroke.points[0]), 10)
  assert.equal(inkItemWidthAt(stroke, stroke.points[1]), 4)
  assert.equal(inkItemWidthAt(stroke, stroke.points[2]), 10)
  assert.equal(inkItemWidthAt(stroke, stroke.points[3]), 10)
})

test('style colors accept only 3, 4, 6 or 8 hex digits', () => {
  for (const color of ['#abc', '#abcd', '#aabbcc', '#aabbccdd']) {
    assert.equal(normalizeInkColor(color), color)
  }
  for (const color of ['#12345', '#1234567', '#123456789', '#gggggg', 'red']) {
    assert.equal(normalizeInkColor(color), '#30302e')
  }
  const stroke = createInkStroke('pen', { color: '#12345', width: 4 }, [point(0, 0)])
  assert.equal(stroke.style.color, '#30302e')
})

test('strokes, shapes and axes keep their own style and bounds', () => {
  const stroke = createInkStroke(
    'highlighter',
    { color: '#A54732', width: 12, lineDash: 'dashed' },
    [point(10, 20), point(30, 40)],
    's1',
  )
  assert.equal(stroke.id, 's1')
  assert.equal(stroke.tool, 'highlighter')
  assert.equal(stroke.style.color, '#a54732')
  assert.deepEqual(inkItemBounds(stroke), { minX: 10, minY: 20, maxX: 30, maxY: 40 })

  for (const shape of ['line', 'rect', 'circle', 'ellipse', 'triangle'] as const) {
    const item = createInkShape(
      shape,
      { color: '#326d76', width: 2, lineDash: 'dotted' },
      point(10, 20),
      point(110, 120),
      shape,
    )
    assert.equal(item.shape, shape)
    assert.equal(item.style.lineDash, 'dotted')
    assert.deepEqual(inkItemBounds(item), { minX: 10, minY: 20, maxX: 110, maxY: 120 })
  }

  const cartesian = createInkAxes(
    'cartesian',
    { color: '#30302e', width: 2, lineDash: 'solid' },
    { x: 100, y: 80, width: 200, height: 100 },
    20,
    'ax',
  )
  assert.equal(cartesian.axes, 'cartesian')
  assert.equal(cartesian.step, 20)
  assert.deepEqual(inkItemBounds(cartesian), { minX: 0, minY: 30, maxX: 200, maxY: 130 })

  const polar = createInkAxes(
    'polar',
    { color: '#a44e63', width: 1, lineDash: 'solid' },
    { x: 50, y: 50, width: 100, height: 100 },
    10,
  )
  assert.equal(polar.axes, 'polar')
  assert.equal(polar.step, 10)
})

test('invalid points are filtered without losing a cancelled partial stroke', () => {
  const stroke = createInkStroke('pen', { width: 4 }, [
    point(1, 1),
    { ...point(2, 2), x: Number.NaN },
    { ...point(3, 3), y: Number.POSITIVE_INFINITY },
    point(4, 4),
  ])
  assert.equal(stroke.points.length, 2)
  assert.deepEqual(
    stroke.points.map((item) => [item.x, item.y]),
    [
      [1, 1],
      [4, 4],
    ],
  )
  assert.equal(appendInkPoint(stroke, { ...point(9, 9), x: Number.NaN }), stroke)
  assert.equal(finalizeInkStroke(stroke)?.points.length, 2)
  assert.equal(
    finalizeInkStroke(createInkStroke('pen', { width: 4 }, [{ ...point(0, 0), x: Number.NaN }])),
    null,
  )

  const document = createInkDocument(100, 100)
  const cancelled = finalizeInkStroke(createInkStroke('pen', { width: 4 }, [point(10, 10), point(20, 20)]))
  assert.ok(cancelled)
  const withPartial = addInkItem(document, cancelled)
  assert.equal(withPartial.items.length, 1)
  assert.equal(addInkItem(withPartial, createInkStroke('pen', { width: 4 }, [])), withPartial)
})

test('eraser removes whole strokes, shapes and axes', () => {
  const stroke = createInkStroke(
    'pen',
    { width: 4 },
    [point(100, 100), point(300, 100)],
    'stroke',
  )
  const shape = createInkShape('rect', { width: 2 }, point(10, 10), point(110, 110), 'shape')
  const cartesian = createInkAxes(
    'cartesian',
    { width: 2 },
    { x: 150, y: 150, width: 100, height: 100 },
    20,
    'axes-c',
  )
  const polar = createInkAxes(
    'polar',
    { width: 2 },
    { x: 50, y: 50, width: 100, height: 100 },
    20,
    'axes-p',
  )
  const document = createInkDocument(300, 300, [stroke, shape, cartesian, polar])
  const strokeOnly = createInkDocument(300, 300, [stroke])
  const shapeOnly = createInkDocument(300, 300, [shape])
  const cartesianOnly = createInkDocument(300, 300, [cartesian])
  const polarOnly = createInkDocument(300, 300, [polar])

  assert.equal(hitTestInk(strokeOnly, { x: 200, y: 103 }), 'stroke')
  assert.equal(hitTestInk(shapeOnly, { x: 60, y: 10 }), 'shape')
  assert.equal(hitTestInk(cartesianOnly, { x: 150, y: 190 }), 'axes-c')
  assert.equal(hitTestInk(polarOnly, { x: 50, y: 90 }), 'axes-p')
  assert.equal(hitTestInk(polarOnly, { x: 100, y: 50 }), 'axes-p')
  assert.equal(hitTestInk(document, { x: 260, y: 260 }), null)

  const erased = eraseInkAt(document, { x: 200, y: 100 })
  assert.deepEqual(erased.removedIds, ['stroke'])
  assert.equal(erased.document.items.length, 3)
  assert.equal(isInkItemHit(stroke, { x: 200, y: 100 }), true)
})

test('drag eraser removes every touched item and removeInkItem is stable', () => {
  const first = createInkStroke('pen', { width: 4 }, [point(100, 100), point(300, 100)], 'a')
  const second = createInkStroke('pen', { width: 4 }, [point(100, 200), point(300, 200)], 'b')
  const document = createInkDocument(400, 300, [first, second])
  const result = eraseInkAlongPath(document, [
    { x: 150, y: 100 },
    { x: 150, y: 200 },
  ])
  assert.deepEqual(result.removedIds, ['a', 'b'])
  assert.equal(result.document.items.length, 0)
  assert.equal(removeInkItem(result.document, 'missing'), result.document)
})

test('undo and redo snapshots stay bounded and clear future on commit', () => {
  let document = createInkDocument(100, 100)
  let history = createInkHistory(document)
  const stroke = createInkStroke('pen', { width: 4 }, [point(10, 10), point(20, 20)], 's1')
  document = addInkItem(document, stroke)
  history = commitInkHistory(history, document)
  assert.equal(history.past.length, 1)
  assert.equal(history.present.items.length, 1)

  const undone = undoInkHistory(history)
  assert.equal(undone.present.items.length, 0)
  assert.equal(undone.future.length, 1)
  const redone = redoInkHistory(undone)
  assert.equal(redone.present.items.length, 1)

  const shape = createInkShape('line', { width: 2 }, point(0, 0), point(50, 50), 'sh')
  const withShape = addInkItem(redone.present, shape)
  const next = commitInkHistory(redone, withShape)
  assert.equal(next.future.length, 0)
  assert.equal(next.present.items.length, 2)

  let bounded = createInkHistory(createInkDocument(100, 100))
  let current = bounded.present
  for (let index = 0; index < 60; index += 1) {
    current = addInkItem(
      current,
      createInkStroke('pen', { width: 2 }, [point(index, index)], `h-${index}`),
    )
    bounded = commitInkHistory(bounded, current)
  }
  assert.equal(bounded.past.length, 50)
  assert.deepEqual(undoInkHistory(createInkHistory(current)), createInkHistory(current))
})

test('documents serialize, sanitize and reject invalid payloads', () => {
  const document = createInkDocument(1000, 700, [
    createInkStroke('pen', { color: '#30302e', width: 5, lineDash: 'dashed' }, [
      point(10, 10, { pointerType: 'pen', pressure: 0.7 }),
      point(20, 20),
    ], 'stroke'),
    createInkShape('ellipse', { color: '#326d76', width: 3, lineDash: 'dotted' }, point(30, 30), point(90, 80), 'shape'),
    createInkAxes('polar', { color: '#a54732', width: 2, lineDash: 'solid' }, { x: 50, y: 50, width: 100, height: 100 }, 10, 'axes'),
  ])
  const restored = parseInkDocument(serializeInkDocument(document))
  assert.deepEqual(restored, document)
  assert.equal(parseInkDocument('not json'), null)
  assert.equal(parseInkDocument(null), null)
  assert.equal(parseInkDocument(JSON.stringify({ ...document, version: 2 })), null)
  assert.equal(parseInkDocument(JSON.stringify({ ...document, width: 0 })), null)

  const partial = sanitizeInkDocument({
    version: 1,
    width: 500,
    height: 500,
    items: [
      createInkStroke('pen', { width: 4 }, [point(1, 1)], 'good'),
      { kind: 'stroke', points: [] },
      { kind: 'unknown' },
    ],
  })
  assert.equal(partial?.items.length, 1)
  assert.equal(partial?.items[0].id, 'good')
})

test('renderer uses transparent layer, dot-pitch transforms and item styles', () => {
  const document = createInkDocument(100, 100, [
    createInkStroke('pen', { color: '#30302e', width: 4, lineDash: 'solid' }, [point(0, 0), point(50, 50)], 'pen'),
    createInkStroke('highlighter', { color: '#a54732', width: 12, lineDash: 'dashed' }, [point(10, 10), point(40, 40)], 'marker'),
    createInkShape('rect', { color: '#326d76', width: 2, lineDash: 'dotted' }, point(20, 20), point(60, 60), 'shape'),
  ])
  const before = serializeInkDocument(document)
  const { context, calls } = recorder()
  renderInkDocument(context as unknown as CanvasRenderingContext2D, document, {
    width: 400,
    height: 400,
    devicePixelRatio: 2,
  })
  assert.deepEqual(
    calls.find((call) => call.method === 'setTransform')?.args,
    [2, 0, 0, 2, 0, 0],
  )
  assert.ok(calls.some((call) => call.method === 'clearRect'))
  assert.ok(!calls.some((call) => call.method === 'fillRect'))
  assert.deepEqual(calls.find((call) => call.method === 'scale')?.args, [4, 4])

  const strokes = calls.filter((call) => call.method === 'stroke')
  assert.ok(strokes.some((call) => call.alpha === 1))
  assert.ok(strokes.some((call) => call.alpha === 0.35))
  const dashCalls = calls.filter((call) => call.method === 'setLineDash')
  assert.ok(dashCalls.some((call) => (call.args[0] as number[]).length > 0))
  assert.ok(dashCalls.some((call) => (call.args[0] as number[]).length === 0))
  assert.equal(serializeInkDocument(document), before)

  const filled = recorder()
  renderInkDocument(filled.context as unknown as CanvasRenderingContext2D, document, {
    width: 100,
    height: 100,
    background: '#ffffff',
  })
  assert.ok(filled.calls.some((call) => call.method === 'fillRect'))
  assert.ok(!filled.calls.some((call) => call.method === 'clearRect'))
})

test('renderer composites photos under ink and maps document boxes', () => {
  const document = createInkDocument(100, 100, [
    createInkStroke('pen', { width: 4 }, [point(0, 0), point(100, 100)], 'pen'),
  ])
  const photo = { width: 200, height: 100 }
  const { context, calls } = recorder()
  renderInkDocument(context as unknown as CanvasRenderingContext2D, document, {
    width: 100,
    height: 100,
    photo: photo as unknown as CanvasImageSource,
    photoFit: 'contain',
  })
  const imageCall = calls.find((call) => call.method === 'drawImage')
  assert.deepEqual(imageCall?.args, [photo, 0, 25, 100, 50])
  assert.ok(
    calls.findIndex((call) => call.method === 'drawImage') <
      calls.findIndex((call) => call.method === 'stroke'),
  )
})

test('canvas renderer sizes backing store by device pixel ratio without changing data', () => {
  const document = createInkDocument(100, 100, [
    createInkStroke('pen', { width: 4 }, [point(0, 0), point(10, 10)], 'pen'),
  ])
  const snapshot = serializeInkDocument(document)
  const { context, calls } = recorder()
  const canvas = {
    width: 0,
    height: 0,
    clientWidth: 500,
    clientHeight: 250,
    getContext: () => context,
  }
  renderInkToCanvas(canvas as unknown as HTMLCanvasElement, document, { devicePixelRatio: 2 })
  assert.equal(canvas.width, 1000)
  assert.equal(canvas.height, 500)
  assert.deepEqual(
    calls.find((call) => call.method === 'setTransform')?.args,
    [2, 0, 0, 2, 0, 0],
  )
  assert.equal(serializeInkDocument(document), snapshot)
})

test('coordinate data is independent of viewport size and dash patterns scale', () => {
  const document = createInkDocument(1000, 500)
  const wide = inkPointFromPointer(
    { clientX: 510, clientY: 270, pointerType: 'pen', pressure: 0.5, timeStamp: 1 },
    { left: 10, top: 20, width: 1000, height: 500 },
    document,
  )
  const narrow = inkPointFromPointer(
    { clientX: 260, clientY: 145, pointerType: 'pen', pressure: 0.5, timeStamp: 1 },
    { left: 10, top: 20, width: 500, height: 250 },
    document,
  )
  assert.deepEqual({ x: wide.x, y: wide.y }, { x: narrow.x, y: narrow.y })

  assert.deepEqual(inkDashPattern('solid', 4), [])
  assert.deepEqual(inkDashPattern('dashed', 4), [10, 7.2])
  assert.deepEqual(inkDashPattern('dotted', 4), [0, 6.4])
})

test('dash phase accumulates across 200 short segments without resetting', () => {
  const points = Array.from({ length: 201 }, (_, index) => point(index * 2, 0))
  const stroke = createInkStroke('pen', { width: 4, lineDash: 'dashed' }, points, 'dashed')
  const { context, calls } = recorder()
  renderInkDocument(
    context as unknown as CanvasRenderingContext2D,
    createInkDocument(500, 50, [stroke]),
    { width: 500, height: 50 },
  )
  const strokes = calls.filter((call) => call.method === 'stroke')
  assert.equal(strokes.length, 200)
  assert.ok(strokes.every((call, index) => call.lineDashOffset === -2 * index))
  assert.ok(strokes.every((call) => call.lineCap === 'butt'))
  assert.deepEqual(strokes[0].lineDash, [10, 7.2])
  assert.ok(strokes.every((call) => call.lineDash?.[0] === 10 && call.lineDash?.[1] === 7.2))
})

test('dotted strokes keep zero-length dashes round and phase continuous', () => {
  const stroke = createInkStroke(
    'pen',
    { width: 4, lineDash: 'dotted' },
    [point(0, 0), point(2, 0), point(4, 0), point(6, 0)],
    'dotted',
  )
  const { context, calls } = recorder()
  renderInkDocument(
    context as unknown as CanvasRenderingContext2D,
    createInkDocument(20, 20, [stroke]),
    { width: 20, height: 20 },
  )
  const strokes = calls.filter((call) => call.method === 'stroke')
  assert.equal(strokes.length, 3)
  assert.deepEqual(strokes.map((call) => call.lineDashOffset), [0, -2, -4])
  assert.ok(strokes.every((call) => call.lineCap === 'round'))
  assert.ok(strokes.every((call) => call.lineDash?.[0] === 0 && call.lineDash?.[1] === 6.4))
})

test('solid strokes keep round caps and zero dash offset', () => {
  const stroke = createInkStroke(
    'pen',
    { width: 4, lineDash: 'solid' },
    [point(0, 0), point(2, 0), point(4, 0)],
    'solid',
  )
  const { context, calls } = recorder()
  renderInkDocument(
    context as unknown as CanvasRenderingContext2D,
    createInkDocument(20, 20, [stroke]),
    { width: 20, height: 20 },
  )
  const strokes = calls.filter((call) => call.method === 'stroke')
  assert.ok(strokes.every((call) => call.lineCap === 'round'))
  assert.ok(strokes.every((call) => call.lineDashOffset === 0))
})

test('stroke with a single point still renders a dot', () => {
  const stroke = createInkStroke('pen', { width: 6 }, [point(5, 5)], 'dot')
  assert.ok(stroke)
  const { context, calls } = recorder()
  renderInkDocument(context as unknown as CanvasRenderingContext2D, createInkDocument(20, 20, [stroke]), {
    width: 20,
    height: 20,
  })
  assert.ok(calls.some((call) => call.method === 'arc'))
})
