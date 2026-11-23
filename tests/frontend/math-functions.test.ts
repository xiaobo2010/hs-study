import assert from 'node:assert/strict'
import test from 'node:test'
import {
  MATH_ANGLE_MODE_NOTE,
  MATH_FUNCTION_SPECS,
  compileMathExpression,
  compileMathExpressionWithOptions,
  getMathFunctionSpec,
} from '../../src/lib/math-expression.js'

function value(expression: string, angleMode: 'rad' | 'deg' = 'rad'): number {
  return compileMathExpressionWithOptions(expression, { angleMode, allowVariable: false })()
}

function close(actual: number, expected: number, epsilon = 1e-12): void {
  assert.ok(Math.abs(actual - expected) <= epsilon, `${actual} != ${expected}`)
}

test('reciprocal trig functions evaluate and reject their poles', () => {
  close(value('sec(60)', 'deg'), 2)
  close(value('csc(30)', 'deg'), 2)
  close(value('cot(45)', 'deg'), 1)
  close(value('sec(pi/3)'), 2)
  close(value('csc(pi/6)'), 2)
  close(value('cot(pi/4)'), 1)

  assert.ok(Number.isNaN(value('sec(90)', 'deg')))
  assert.ok(Number.isNaN(value('csc(0)')))
  assert.ok(Number.isNaN(value('cot(0)')))
  assert.ok(Number.isNaN(value('tan(pi/2)')))
  assert.ok(Math.abs(value('csc(1e-6)')) > 9e5)
})

test('inverse trig keeps angle mode and real domains', () => {
  close(value('asin(0.5)', 'rad'), Math.PI / 6)
  close(value('asin(0.5)', 'deg'), 30)
  close(value('acos(0.5)', 'deg'), 60)
  close(value('atan(1)', 'deg'), 45)
  close(value('atan(1)', 'rad'), Math.PI / 4)

  assert.ok(Number.isNaN(value('asin(2)')))
  assert.ok(Number.isNaN(value('acos(-2)')))
  assert.ok(Number.isNaN(value('acosh(0.5)')))
  assert.ok(Number.isNaN(value('atanh(1)')))
  assert.ok(Number.isNaN(value('atanh(-1)')))
})

test('atan2 takes two real arguments in the active angle mode', () => {
  close(value('atan2(1, 1)', 'rad'), Math.PI / 4)
  close(value('atan2(1, 1)', 'deg'), 45)
  close(value('atan2(0, -1)', 'rad'), Math.PI)
  close(value('atan2(-1, 0)', 'deg'), -90)
  assert.ok(Number.isNaN(value('atan2(0, 0)')))
  assert.throws(() => value('atan2(1)'))
  assert.throws(() => value('atan2(1, 1, 1)'))
})

test('hyperbolic and inverse hyperbolic functions follow real domains', () => {
  close(value('sinh(1)'), Math.sinh(1))
  close(value('cosh(1)'), Math.cosh(1))
  close(value('tanh(1)'), Math.tanh(1))
  close(value('sech(0)'), 1)
  close(value('csch(1)'), 1 / Math.sinh(1))
  close(value('coth(1)'), 1 / Math.tanh(1))
  close(value('asinh(1)'), Math.asinh(1))
  close(value('acosh(2)'), Math.acosh(2))
  close(value('atanh(0.5)'), Math.atanh(0.5))

  assert.ok(Number.isNaN(value('csch(0)')))
  assert.ok(Number.isNaN(value('coth(0)')))
  assert.ok(Number.isNaN(value('acosh(0)')))
})

test('function metadata documents arity, real domains and complex branches', () => {
  const atan2 = getMathFunctionSpec('atan2')
  assert.ok(atan2)
  assert.equal(atan2?.arity, 2)
  assert.equal(atan2?.complex, false)
  assert.match(atan2?.domain ?? '', /不同时/)

  const sec = getMathFunctionSpec('sec')
  assert.match(sec?.domain ?? '', /π\/2/)

  const asin = getMathFunctionSpec('asin')
  assert.equal(asin?.complex, true)
  assert.match(asin?.complexDomain ?? '', /分支切割/)

  assert.ok(MATH_FUNCTION_SPECS.length >= 24)
  assert.ok(MATH_FUNCTION_SPECS.some((spec) => spec.name === 'atanh' && spec.complex))
  assert.match(MATH_ANGLE_MODE_NOTE, /rad/)
})

test('real parser stays strict and refuses imaginary or injected input', () => {
  assert.throws(() => compileMathExpression('i'))
  assert.throws(() => compileMathExpression('2i'))
  assert.throws(() => compileMathExpression('2(3)'))
  assert.throws(() => compileMathExpression('eval(1)'))
  assert.throws(() => compileMathExpression('constructor(1)'))
  assert.throws(() => compileMathExpression('sin(1, 2)'))
})
