import assert from 'node:assert/strict'
import test from 'node:test'
import {
  createCalculationHistoryEntry,
  evaluateCalculation,
  evaluateComplexCalculation,
  formatComplexValue,
} from '../../src/lib/math-lab.js'
import { complexNearlyEqual, complexSin } from '../../src/lib/complex-number.js'

test('i is available by default and i*i collapses back to a real result', () => {
  const product = evaluateCalculation('i*i')
  assert.equal(product.ok, true)
  assert.equal(product.value, -1)
  assert.equal(product.display, '-1')
  assert.equal(product.complex, undefined)

  assert.equal(evaluateCalculation('i^2').value, -1)
  assert.equal(evaluateCalculation('i^4').value, 1)
  assert.equal(evaluateCalculation('i+i').display, '2i')
  assert.equal(evaluateCalculation('i-i').value, 0)
})

test('sqrt(-1) and sqrt(-4) use the principal complex branch', () => {
  const root = evaluateCalculation('sqrt(-1)')
  assert.equal(root.ok, true)
  assert.equal(root.value, null)
  assert.equal(root.display, 'i')
  assert.deepEqual(root.complex, { re: 0, im: 1 })

  const rootFour = evaluateCalculation('sqrt(-4)')
  assert.equal(rootFour.display, '2i')
  assert.deepEqual(rootFour.complex, { re: 0, im: 2 })

  const squaredBack = evaluateCalculation('sqrt(-1)*sqrt(-1)')
  assert.equal(squaredBack.ok, true)
  assert.equal(squaredBack.value, -1)
  assert.equal(squaredBack.display, '-1')
})

test('complex four operations, powers and formatting stay coherent', () => {
  const square = evaluateCalculation('(1+i)^2')
  assert.deepEqual(square.complex, { re: 0, im: 2 })
  assert.equal(square.display, '2i')

  const conjugateProduct = evaluateCalculation('(1+i)*(1-i)')
  assert.equal(conjugateProduct.value, 2)
  assert.equal(conjugateProduct.display, '2')

  const reciprocal = evaluateCalculation('1/(1+i)')
  assert.equal(reciprocal.display, '0.5-0.5i')
  assert.ok(complexNearlyEqual(reciprocal.complex ?? { re: 0, im: 0 }, { re: 0.5, im: -0.5 }))

  const quotient = evaluateCalculation('(2+3i)/(1-i)')
  assert.equal(quotient.display, '-0.5+2.5i')

  const power = evaluateCalculation('2^(1+i)')
  assert.equal(power.ok, true)
  assert.ok(power.complex)
  const expected = evaluateComplexCalculation('exp((1+i)*ln(2))')
  assert.ok(complexNearlyEqual(power.complex ?? { re: 0, im: 0 }, expected.complex ?? { re: 0, im: 0 }))

  const fractionalPower = evaluateCalculation('(-1)^0.5')
  assert.equal(fractionalPower.display, 'i')
  assert.equal(evaluateCalculation('(-1)^2').value, 1)
  const cubeRoot = evaluateCalculation('(-8)^(1/3)')
  assert.ok(
    complexNearlyEqual(cubeRoot.complex ?? { re: 0, im: 0 }, { re: 1, im: Math.sqrt(3) }),
  )
})

test('implicit multiplication precedence is explicit and stable', () => {
  const twoI = evaluateCalculation('2i')
  assert.deepEqual(twoI.complex, { re: 0, im: 2 })
  assert.equal(twoI.display, '2i')

  const powerAfterI = evaluateCalculation('2i^2')
  assert.equal(powerAfterI.value, -2)
  assert.equal(powerAfterI.display, '-2')

  const paren = evaluateCalculation('2(1+i)')
  assert.equal(paren.display, '2+2i')

  const adjacentParens = evaluateCalculation('(1+i)(1-i)')
  assert.equal(adjacentParens.value, 2)

  const leftAssociative = evaluateCalculation('2/3(1+i)')
  assert.ok(
    complexNearlyEqual(leftAssociative.complex ?? { re: 0, im: 0 }, { re: 2 / 3, im: 2 / 3 }),
  )
  assert.equal(evaluateCalculation('2i^2').display, '-2')
})

test('complex division by zero and non-finite results are rejected', () => {
  for (const source of ['i/0', '0/0', '1/(1-1)', 'ln(0)', 'sqrt(i)/0', '(1+i)/0']) {
    const result = evaluateCalculation(source)
    assert.equal(result.ok, false, source)
    assert.ok(result.error, source)
    assert.equal(result.complex, undefined, source)
  }
  assert.equal(evaluateComplexCalculation('i/0').ok, false)
  assert.equal(evaluateComplexCalculation('0/0').ok, false)
})

test('complex functions follow principal values and degree mode', () => {
  assert.equal(evaluateCalculation('abs(3+4i)').value, 5)
  assert.equal(evaluateCalculation('abs(3+4i)').display, '5')

  const exponential = evaluateCalculation('exp(i*pi)')
  assert.equal(exponential.ok, true)
  assert.equal(exponential.value, -1)
  assert.equal(exponential.display, '-1')

  const logarithm = evaluateCalculation('ln(-1)')
  assert.ok(Math.abs((logarithm.complex?.re ?? 1)) < 1e-12)
  assert.ok(Math.abs((logarithm.complex?.im ?? 0) - Math.PI) < 1e-12)

  const sine = evaluateCalculation('sin(i)')
  assert.ok(complexNearlyEqual(sine.complex ?? { re: 0, im: 0 }, { re: 0, im: Math.sinh(1) }))

  const degreeSine = evaluateComplexCalculation('sin(30+i)', 'deg')
  const expected = complexSin({ re: (30 * Math.PI) / 180, im: Math.PI / 180 })
  assert.ok(complexNearlyEqual(degreeSine.complex ?? { re: 0, im: 0 }, expected))
})

test('formatComplexValue is the shared UI display contract', () => {
  assert.equal(formatComplexValue({ re: 0, im: 0 }), '0')
  assert.equal(formatComplexValue({ re: 2, im: 0 }), '2')
  assert.equal(formatComplexValue({ re: 0, im: 1 }), 'i')
  assert.equal(formatComplexValue({ re: 0, im: -1 }), '-i')
  assert.equal(formatComplexValue({ re: 0, im: 2 }), '2i')
  assert.equal(formatComplexValue({ re: 0, im: -2 }), '-2i')
  assert.equal(formatComplexValue({ re: 1, im: 2 }), '1+2i')
  assert.equal(formatComplexValue({ re: 1, im: -2 }), '1-2i')
  assert.equal(formatComplexValue({ re: 1e-15, im: 1 }), 'i')
  assert.equal(formatComplexValue({ re: Number.NaN, im: 1 }), '')
})

test('atan2 is real-only and complex history keeps display plus components', () => {
  assert.equal(evaluateComplexCalculation('atan2(1, 1)').ok, false)
  assert.match(evaluateComplexCalculation('atan2(1, 1)').error ?? '', /不支持复数/)
  assert.equal(evaluateCalculation('atan2(1, 1)').ok, true)

  const result = evaluateCalculation('(1+i)^2')
  const entry = createCalculationHistoryEntry(result, 11)
  assert.ok(entry)
  assert.equal(entry?.display, '2i')
  assert.equal(entry?.value, null)
  assert.deepEqual(entry?.complex, { re: 0, im: 2 })
})
