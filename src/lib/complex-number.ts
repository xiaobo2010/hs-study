export interface Complex {
  re: number
  im: number
}

const POLE_EPSILON = 1e-12
const MAX_EXPONENT = 1024

const I: Complex = { re: 0, im: 1 }
const ONE: Complex = { re: 1, im: 0 }
const NAN_COMPLEX: Complex = { re: Number.NaN, im: Number.NaN }

export function toComplex(value: Complex | number): Complex {
  return typeof value === 'number' ? { re: value, im: 0 } : { re: value.re, im: value.im }
}

export function isComplexFinite(value: Complex): boolean {
  return Number.isFinite(value.re) && Number.isFinite(value.im)
}

export function complexAdd(left: Complex, right: Complex): Complex {
  return { re: left.re + right.re, im: left.im + right.im }
}

export function complexSub(left: Complex, right: Complex): Complex {
  return { re: left.re - right.re, im: left.im - right.im }
}

export function complexMul(left: Complex, right: Complex): Complex {
  return {
    re: left.re * right.re - left.im * right.im,
    im: left.re * right.im + left.im * right.re,
  }
}

export function complexScale(value: Complex, factor: number): Complex {
  return { re: value.re * factor, im: value.im * factor }
}

export function complexNeg(value: Complex): Complex {
  return { re: -value.re, im: -value.im }
}

export function complexConj(value: Complex): Complex {
  return { re: value.re, im: -value.im }
}

export function complexAbs(value: Complex): number {
  return Math.hypot(value.re, value.im)
}

export function complexArg(value: Complex): number {
  return Math.atan2(value.im, value.re)
}

export function complexDiv(dividend: Complex, divisor: Complex): Complex {
  const denominator = divisor.re * divisor.re + divisor.im * divisor.im
  if (!(denominator > 0) || !Number.isFinite(denominator)) return NAN_COMPLEX
  return {
    re: (dividend.re * divisor.re + dividend.im * divisor.im) / denominator,
    im: (dividend.im * divisor.re - dividend.re * divisor.im) / denominator,
  }
}

export function complexSqrt(value: Complex): Complex {
  if (!isComplexFinite(value)) return NAN_COMPLEX
  if (value.im === 0) {
    if (value.re >= 0) return { re: Math.sqrt(value.re), im: 0 }
    return { re: 0, im: Math.sqrt(-value.re) }
  }
  const magnitude = Math.hypot(value.re, value.im)
  if (value.re >= 0) {
    const re = Math.sqrt((magnitude + value.re) / 2)
    return { re, im: re === 0 ? 0 : value.im / (2 * re) }
  }
  const imaginary = Math.sqrt((magnitude - value.re) / 2)
  const im = value.im < 0 ? -imaginary : imaginary
  return { re: im === 0 ? 0 : value.im / (2 * im), im }
}

export function complexExp(value: Complex): Complex {
  if (!isComplexFinite(value)) return NAN_COMPLEX
  const magnitude = Math.exp(value.re)
  return { re: magnitude * Math.cos(value.im), im: magnitude * Math.sin(value.im) }
}

export function complexLn(value: Complex): Complex {
  if (!isComplexFinite(value)) return NAN_COMPLEX
  const magnitude = Math.hypot(value.re, value.im)
  if (!(magnitude > 0) || !Number.isFinite(magnitude)) return NAN_COMPLEX
  const imaginary = value.im === 0
    ? (value.re < 0 ? Math.PI : 0)
    : Math.atan2(value.im, value.re)
  return { re: Math.log(magnitude), im: imaginary }
}

export function complexLog10(value: Complex): Complex {
  return complexScale(complexLn(value), 1 / Math.LN10)
}

function complexPowInteger(base: Complex, exponent: number): Complex {
  if (exponent === 0) return ONE
  if (base.re === 0 && base.im === 0) return exponent < 0 ? NAN_COMPLEX : { re: 0, im: 0 }
  let power = Math.abs(exponent)
  let factor = base
  let result = ONE
  while (power > 0) {
    if (power % 2 === 1) result = complexMul(result, factor)
    factor = complexMul(factor, factor)
    power = Math.floor(power / 2)
  }
  if (!isComplexFinite(result)) return NAN_COMPLEX
  return exponent < 0 ? complexDiv(ONE, result) : result
}

export function complexPow(base: Complex, exponent: Complex): Complex {
  if (!isComplexFinite(base) || !isComplexFinite(exponent)) return NAN_COMPLEX
  if (
    exponent.im === 0 &&
    Number.isInteger(exponent.re) &&
    Math.abs(exponent.re) <= MAX_EXPONENT
  ) {
    return complexPowInteger(base, exponent.re)
  }
  if (Math.hypot(exponent.re, exponent.im) > MAX_EXPONENT) return NAN_COMPLEX
  if (base.re === 0 && base.im === 0) {
    return exponent.im === 0 && exponent.re > 0 ? { re: 0, im: 0 } : NAN_COMPLEX
  }
  const logarithm = complexLn(base)
  if (!isComplexFinite(logarithm)) return NAN_COMPLEX
  return complexExp(complexMul(exponent, logarithm))
}

export function complexSin(value: Complex): Complex {
  if (!isComplexFinite(value)) return NAN_COMPLEX
  return {
    re: Math.sin(value.re) * Math.cosh(value.im),
    im: Math.cos(value.re) * Math.sinh(value.im),
  }
}

export function complexCos(value: Complex): Complex {
  if (!isComplexFinite(value)) return NAN_COMPLEX
  return {
    re: Math.cos(value.re) * Math.cosh(value.im),
    im: -Math.sin(value.re) * Math.sinh(value.im),
  }
}

export function complexTan(value: Complex): Complex {
  const cosine = complexCos(value)
  if (complexAbs(cosine) <= POLE_EPSILON) return NAN_COMPLEX
  return complexDiv(complexSin(value), cosine)
}

export function complexSec(value: Complex): Complex {
  const cosine = complexCos(value)
  if (complexAbs(cosine) <= POLE_EPSILON) return NAN_COMPLEX
  return complexDiv(ONE, cosine)
}

export function complexCsc(value: Complex): Complex {
  const sine = complexSin(value)
  if (complexAbs(sine) <= POLE_EPSILON) return NAN_COMPLEX
  return complexDiv(ONE, sine)
}

export function complexCot(value: Complex): Complex {
  const sine = complexSin(value)
  if (complexAbs(sine) <= POLE_EPSILON) return NAN_COMPLEX
  return complexDiv(complexCos(value), sine)
}

export function complexSinh(value: Complex): Complex {
  if (!isComplexFinite(value)) return NAN_COMPLEX
  return {
    re: Math.sinh(value.re) * Math.cos(value.im),
    im: Math.cosh(value.re) * Math.sin(value.im),
  }
}

export function complexCosh(value: Complex): Complex {
  if (!isComplexFinite(value)) return NAN_COMPLEX
  return {
    re: Math.cosh(value.re) * Math.cos(value.im),
    im: Math.sinh(value.re) * Math.sin(value.im),
  }
}

export function complexTanh(value: Complex): Complex {
  const cosine = complexCosh(value)
  if (complexAbs(cosine) <= POLE_EPSILON) return NAN_COMPLEX
  return complexDiv(complexSinh(value), cosine)
}

export function complexSech(value: Complex): Complex {
  const cosine = complexCosh(value)
  if (complexAbs(cosine) <= POLE_EPSILON) return NAN_COMPLEX
  return complexDiv(ONE, cosine)
}

export function complexCsch(value: Complex): Complex {
  const sine = complexSinh(value)
  if (complexAbs(sine) <= POLE_EPSILON) return NAN_COMPLEX
  return complexDiv(ONE, sine)
}

export function complexCoth(value: Complex): Complex {
  const sine = complexSinh(value)
  if (complexAbs(sine) <= POLE_EPSILON) return NAN_COMPLEX
  return complexDiv(complexCosh(value), sine)
}

function isSingular(value: Complex): boolean {
  return !isComplexFinite(value)
}

export function complexAsin(value: Complex): Complex {
  if (!isComplexFinite(value)) return NAN_COMPLEX
  const root = complexSqrt(complexSub(ONE, complexMul(value, value)))
  const logarithm = complexLn(complexAdd(complexMul(I, value), root))
  if (isSingular(logarithm)) return NAN_COMPLEX
  return complexMul({ re: 0, im: -1 }, logarithm)
}

export function complexAcos(value: Complex): Complex {
  const result = complexSub({ re: Math.PI / 2, im: 0 }, complexAsin(value))
  return isSingular(result) ? NAN_COMPLEX : result
}

export function complexAtan(value: Complex): Complex {
  if (!isComplexFinite(value)) return NAN_COMPLEX
  const imaginary = complexMul(I, value)
  const upper = complexLn(complexAdd(ONE, imaginary))
  const lower = complexLn(complexSub(ONE, imaginary))
  if (isSingular(upper) || isSingular(lower)) return NAN_COMPLEX
  return complexDiv(complexSub(upper, lower), { re: 0, im: 2 })
}

export function complexAsinh(value: Complex): Complex {
  if (!isComplexFinite(value)) return NAN_COMPLEX
  const root = complexSqrt(complexAdd(complexMul(value, value), ONE))
  const result = complexLn(complexAdd(value, root))
  return isSingular(result) ? NAN_COMPLEX : result
}

export function complexAcosh(value: Complex): Complex {
  if (!isComplexFinite(value)) return NAN_COMPLEX
  const root = complexMul(complexSqrt(complexAdd(value, ONE)), complexSqrt(complexSub(value, ONE)))
  const result = complexLn(complexAdd(value, root))
  return isSingular(result) ? NAN_COMPLEX : result
}

export function complexAtanh(value: Complex): Complex {
  if (!isComplexFinite(value)) return NAN_COMPLEX
  const upper = complexLn(complexAdd(ONE, value))
  const lower = complexLn(complexSub(ONE, value))
  if (isSingular(upper) || isSingular(lower)) return NAN_COMPLEX
  return complexScale(complexSub(upper, lower), 0.5)
}

export function complexNearlyEqual(left: Complex, right: Complex, epsilon = 1e-12): boolean {
  const scale = Math.max(1, complexAbs(left), complexAbs(right))
  return (
    Math.abs(left.re - right.re) <= epsilon * scale &&
    Math.abs(left.im - right.im) <= epsilon * scale
  )
}
