import assert from 'node:assert/strict'
import test from 'node:test'
import {
  buildPlotSvg,
  createCalculationHistoryEntry,
  createDefaultPlotState,
  evaluateCalculation,
  formatMathValue,
  MAX_PLOT_FUNCTIONS,
  parsePlotState,
  pushCalculationHistory,
  samplePlotFunction,
  sanitizePlotState,
  serializePlotState,
  type CalculationHistoryEntry,
  type PlotState,
} from '../../src/lib/math-lab.js'
import { compileMathExpression } from '../../src/lib/math-expression.js'

test('calculator respects precedence, parentheses and right-associative powers', () => {
  assert.equal(evaluateCalculation('2 + 3 * 4').value, 14)
  assert.equal(evaluateCalculation('(2 + 3) * 4').value, 20)
  assert.equal(evaluateCalculation('2^3^2').value, 512)
  assert.equal(evaluateCalculation('-2^2').value, -4)
  assert.equal(evaluateCalculation('2 * (3 + 4) - 1').value, 13)
})

test('calculator supports constants, logs, roots and factorial with bounds', () => {
  assert.equal(evaluateCalculation('log(100)').value, 2)
  assert.equal(evaluateCalculation('ln(e)').value, 1)
  assert.equal(evaluateCalculation('sqrt(81)').value, 9)
  assert.ok(Math.abs((evaluateCalculation('pi').value ?? 0) - Math.PI) < 1e-12)
  assert.equal(evaluateCalculation('5!').value, 120)
  assert.equal(evaluateCalculation('0!').value, 1)
  assert.equal(evaluateCalculation('3! + 2').value, 8)
  assert.equal(evaluateCalculation('2^3!').value, 64)
  assert.equal(evaluateCalculation('3.5!').ok, false)
  assert.equal(evaluateCalculation('171!').ok, false)
})

test('calculator switches degree and radian for trig and inverse trig', () => {
  const degree = evaluateCalculation('sin(30)', 'deg')
  assert.equal(degree.ok, true)
  assert.ok(Math.abs((degree.value ?? 0) - 0.5) < 1e-12)
  assert.equal(degree.display, '0.5')

  const radian = evaluateCalculation('sin(pi/6)', 'rad')
  assert.ok(Math.abs((radian.value ?? 0) - 0.5) < 1e-12)

  const inverse = evaluateCalculation('asin(0.5)', 'deg')
  assert.ok(Math.abs((inverse.value ?? 0) - 30) < 1e-9)
  assert.equal(inverse.display, '30')

  const inverseRad = evaluateCalculation('asin(0.5)', 'rad')
  assert.ok(Math.abs((inverseRad.value ?? 0) - Math.PI / 6) < 1e-12)
})

test('tan returns undefined at poles and stays finite nearby', () => {
  const degreePole = evaluateCalculation('tan(90)', 'deg')
  assert.equal(degreePole.ok, false)
  assert.equal(degreePole.error, '结果不是有限数，请检查定义域或除数')

  const radianPole = evaluateCalculation('tan(pi/2)', 'rad')
  assert.equal(radianPole.ok, false)

  const degreeNear = evaluateCalculation('tan(89.999)', 'deg')
  assert.equal(degreeNear.ok, true)
  assert.ok(Math.abs(degreeNear.value ?? 0) > 1e4)

  const radianNear = evaluateCalculation('tan(pi/2 - 0.001)', 'rad')
  assert.equal(radianNear.ok, true)
  assert.ok(Math.abs(radianNear.value ?? 0) > 900)
})

test('calculator rejects non-finite results, variables and executable input', () => {
  assert.equal(evaluateCalculation('1/0').ok, false)
  assert.equal(evaluateCalculation('0/0').ok, false)
  const imaginaryRoot = evaluateCalculation('sqrt(-1)')
  assert.equal(imaginaryRoot.ok, true)
  assert.equal(imaginaryRoot.value, null)
  assert.equal(imaginaryRoot.display, 'i')
  assert.deepEqual(imaginaryRoot.complex, { re: 0, im: 1 })
  const logarithm = evaluateCalculation('ln(-1)')
  assert.equal(logarithm.ok, true)
  assert.ok(Math.abs((logarithm.complex?.re ?? 1)) < 1e-12)
  assert.ok(Math.abs((logarithm.complex?.im ?? 0) - Math.PI) < 1e-12)
  const extended = evaluateCalculation('asin(2)')
  assert.equal(extended.ok, true)
  assert.ok(Math.abs((extended.complex?.re ?? 0) - Math.PI / 2) < 1e-12)
  assert.ok(Math.abs((extended.complex?.im ?? 0) + Math.log(2 + Math.sqrt(3))) < 1e-12)
  assert.equal(evaluateCalculation('x + 1').ok, false)
  assert.match(evaluateCalculation('x + 1').error ?? '', /变量/)
  for (const source of ['eval(1)', 'Function("return 1")', '2+2;alert(1)', 'constructor(1)']) {
    const result = evaluateCalculation(source)
    assert.equal(result.ok, false, source)
    assert.ok(result.error)
  }
  assert.equal(evaluateCalculation('').ok, false)
  assert.equal(evaluateCalculation('1+'.repeat(80) + '1').ok, false)
})

test('value formatting keeps ordinary numbers readable', () => {
  assert.equal(formatMathValue(0), '0')
  assert.equal(formatMathValue(-0), '0')
  assert.equal(formatMathValue(0.5), '0.5')
  assert.equal(formatMathValue(1 / 3), '0.333333333333')
  assert.equal(formatMathValue(1e15), '1e15')
  assert.equal(formatMathValue(1e-10), '1e-10')
  assert.equal(formatMathValue(Number.NaN), '')
})

test('history keeps successful entries, dedupes and caps length', () => {
  const first = evaluateCalculation('1+1')
  const entry = createCalculationHistoryEntry(first, 1)
  assert.ok(entry)
  assert.equal(entry?.display, '2')
  assert.equal(createCalculationHistoryEntry(evaluateCalculation('1/0')), null)

  const older: CalculationHistoryEntry = {
    expression: 'sin(30)',
    angleMode: 'deg',
    display: '0.5',
    value: 0.5,
    createdAt: 0,
  }
  const history = pushCalculationHistory([older], entry as CalculationHistoryEntry)
  assert.deepEqual(history.map((item) => item.expression), ['1+1', 'sin(30)'])
  const replaced = pushCalculationHistory(history, { ...older, createdAt: 2 })
  assert.equal(replaced.length, 2)
  assert.equal(replaced[0].createdAt, 2)
  assert.equal(pushCalculationHistory(replaced, entry as CalculationHistoryEntry, 1).length, 1)
})

test('plot state saves and restores functions and ranges', () => {
  const state: PlotState = {
    functions: [
      { expression: 'sin(x)', color: '#876044', visible: true },
      { expression: 'x^2', visible: false },
    ],
    xRange: [-6, 6],
    yRange: [-3, 9],
  }
  assert.deepEqual(parsePlotState(serializePlotState(state)), state)
  assert.equal(parsePlotState('not json'), null)
  assert.equal(parsePlotState(null), null)
  assert.deepEqual(sanitizePlotState(createDefaultPlotState()), createDefaultPlotState())
})

test('plot state rejects unsafe expressions, bad colors and invalid ranges', () => {
  assert.equal(
    sanitizePlotState({ functions: [{ expression: '<script>' }], xRange: [-1, 1], yRange: [-1, 1] }),
    null,
  )
  assert.equal(
    sanitizePlotState({ functions: [{ expression: 'sin(x)' }], xRange: [3, 3], yRange: [-1, 1] }),
    null,
  )
  assert.equal(
    sanitizePlotState({ functions: [{ expression: 'sin(x)' }], xRange: [-1e9, 1e9], yRange: [-1, 1] }),
    null,
  )
  const badColor = sanitizePlotState({
    functions: [{ expression: 'sin(x)', color: 'javascript:alert(1)' }],
    xRange: [-1, 1],
    yRange: [-1, 1],
  })
  assert.deepEqual(badColor?.functions[0], { expression: 'sin(x)' })

  const tooMany = Array.from({ length: MAX_PLOT_FUNCTIONS + 1 }, () => ({ expression: 'x' }))
  assert.equal(sanitizePlotState({ functions: tooMany, xRange: [-1, 1], yRange: [-1, 1] }), null)
})

test('sampling marks non-finite points as null', () => {
  const sample = samplePlotFunction('1/x', [-1, 1], 4)
  assert.equal(sample.error, null)
  assert.equal(sample.points.length, 5)
  assert.equal(sample.points[2], null)
  assert.equal(samplePlotFunction('eval(1)', [-1, 1]).error, '表达式无法解析')

  const tangent = samplePlotFunction('tan(x)', [0, Math.PI], 2)
  assert.equal(tangent.error, null)
  assert.equal(tangent.points[1], null)
})

test('plot SVG breaks at discontinuities and never embeds unsafe content', () => {
  const state: PlotState = {
    functions: [{ expression: '1/x', color: '#876044' }],
    xRange: [-1, 1],
    yRange: [-5, 5],
  }
  const result = buildPlotSvg(state, { samples: 1200 })
  assert.equal(result.errors.length, 0)
  assert.equal(result.curves.length, 1)
  assert.ok((result.curves[0].path.match(/M/g) ?? []).length >= 2)
  assert.ok(result.svg.startsWith('<svg'))
  assert.ok(!result.svg.includes('javascript:'))

  const tangent = buildPlotSvg(
    {
      functions: [{ expression: 'tan(x)' }],
      xRange: [0, Math.PI],
      yRange: [-10, 10],
    },
    { samples: 2 },
  )
  assert.ok((tangent.curves[0].path.match(/M/g) ?? []).length >= 2)

  const unsafe = buildPlotSvg(
    {
      functions: [{ expression: 'sin(x)', color: 'javascript:alert(1)' }],
      xRange: [-1, 1],
      yRange: [-1, 1],
    },
    { samples: 20 },
  )
  assert.equal(unsafe.curves.length, 1)
  assert.ok(!unsafe.svg.includes('javascript:'))
  assert.ok(!unsafe.svg.includes('<script>'))
})

test('existing plot compiler behavior stays compatible', () => {
  assert.equal(compileMathExpression('sin(pi/2)')(0), 1)
  assert.equal(compileMathExpression('x^2')(3), 9)
  assert.throws(() => compileMathExpression('2x'))
})

test('complex calculations keep the real result contract and history entry', () => {
  const squared = evaluateCalculation('(1+i)^2')
  assert.equal(squared.ok, true)
  assert.equal(squared.value, null)
  assert.equal(squared.display, '2i')
  assert.deepEqual(squared.complex, { re: 0, im: 2 })

  const entry = createCalculationHistoryEntry(squared, 7)
  assert.ok(entry)
  assert.equal(entry?.value, null)
  assert.equal(entry?.display, '2i')
  assert.deepEqual(entry?.complex, { re: 0, im: 2 })

  const product = evaluateCalculation('i*i')
  assert.equal(product.ok, true)
  assert.equal(product.value, -1)
  assert.equal(product.display, '-1')
  assert.equal(product.complex, undefined)
  assert.ok(createCalculationHistoryEntry(product))
})

test('plot pipeline stays real and never receives complex values', () => {
  const compiled = compileMathExpression('sqrt(-1)')
  assert.ok(Number.isNaN(compiled(0)))
  const sample = samplePlotFunction('sqrt(-1)', [-1, 1], 4)
  assert.equal(sample.error, null)
  assert.equal(sample.points.length, 5)
  assert.ok(sample.points.every((point) => point === null))
  assert.equal(samplePlotFunction('i', [-1, 1]).error, '表达式无法解析')
})
