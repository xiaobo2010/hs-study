import {
  complexAbs,
  complexAcos,
  complexAcosh,
  complexAdd,
  complexAsin,
  complexAsinh,
  complexAtan,
  complexAtanh,
  complexCos,
  complexCosh,
  complexCot,
  complexCoth,
  complexCsc,
  complexCsch,
  complexDiv,
  complexExp,
  complexLn,
  complexLog10,
  complexMul,
  complexNeg,
  complexPow,
  complexSec,
  complexSech,
  complexSin,
  complexSinh,
  complexSqrt,
  complexSub,
  complexTan,
  complexTanh,
  complexScale,
  isComplexFinite,
  toComplex,
  type Complex,
} from './complex-number'

type Token = { value: string; kind: 'number' | 'identifier' | 'symbol' | 'end' }
type Node =
  | { kind: 'number'; value: number; depth: number }
  | { kind: 'iota'; depth: number }
  | { kind: 'variable'; depth: number }
  | { kind: 'unary'; operator: string; operand: Node; depth: number }
  | { kind: 'binary'; operator: string; left: Node; right: Node; depth: number }
  | { kind: 'call'; fn: string; args: Node[]; depth: number }
  | { kind: 'factorial'; operand: Node; depth: number }

export type MathAngleMode = 'rad' | 'deg'

const MAX_LENGTH = 160
const MAX_TOKENS = 128
const MAX_DEPTH = 24
const MAX_EXPONENT = 1024
const MAX_FACTORIAL = 170
const POLE_EPSILON = 1e-12

const NAN_COMPLEX: Complex = { re: Number.NaN, im: Number.NaN }

function toRadians(value: number, mode: MathAngleMode): number {
  return mode === 'deg' ? value * Math.PI / 180 : value
}

function fromRadians(value: number, mode: MathAngleMode): number {
  return mode === 'deg' ? value * 180 / Math.PI : value
}

function complexToRadians(value: Complex, mode: MathAngleMode): Complex {
  return mode === 'deg' ? complexScale(value, Math.PI / 180) : value
}

function complexFromRadians(value: Complex, mode: MathAngleMode): Complex {
  return mode === 'deg' ? complexScale(value, 180 / Math.PI) : value
}

interface FunctionImplementation {
  arity: 1 | 2
  domain: string
  complexDomain?: string
  note?: string
  real: (args: number[], mode: MathAngleMode) => number
  complex?: (args: Complex[], mode: MathAngleMode) => Complex
}

const functionTable: Record<string, FunctionImplementation> = {
  sin: {
    arity: 1,
    domain: '全体实数（弧度；角度模式先换算为弧度）',
    complexDomain: '全体复数（角度模式按同一角度换算）',
    real: (args, mode) => Math.sin(toRadians(args[0], mode)),
    complex: (args, mode) => complexSin(complexToRadians(args[0], mode)),
  },
  cos: {
    arity: 1,
    domain: '全体实数（弧度；角度模式先换算为弧度）',
    complexDomain: '全体复数（角度模式按同一角度换算）',
    real: (args, mode) => Math.cos(toRadians(args[0], mode)),
    complex: (args, mode) => complexCos(complexToRadians(args[0], mode)),
  },
  tan: {
    arity: 1,
    domain: 'x ≠ π/2 + kπ；角度模式下 x ≠ 90° + k·180°',
    complexDomain: 'z ≠ π/2 + kπ',
    real: (args, mode) => {
      const radians = toRadians(args[0], mode)
      return Math.abs(Math.cos(radians)) <= POLE_EPSILON ? Number.NaN : Math.tan(radians)
    },
    complex: (args, mode) => complexTan(complexToRadians(args[0], mode)),
  },
  sec: {
    arity: 1,
    domain: 'x ≠ π/2 + kπ；角度模式下 x ≠ 90° + k·180°',
    complexDomain: 'z ≠ π/2 + kπ',
    real: (args, mode) => {
      const cosine = Math.cos(toRadians(args[0], mode))
      return Math.abs(cosine) <= POLE_EPSILON ? Number.NaN : 1 / cosine
    },
    complex: (args, mode) => complexSec(complexToRadians(args[0], mode)),
  },
  csc: {
    arity: 1,
    domain: 'x ≠ kπ；角度模式下 x ≠ k·180°',
    complexDomain: 'z ≠ kπ',
    real: (args, mode) => {
      const sine = Math.sin(toRadians(args[0], mode))
      return Math.abs(sine) <= POLE_EPSILON ? Number.NaN : 1 / sine
    },
    complex: (args, mode) => complexCsc(complexToRadians(args[0], mode)),
  },
  cot: {
    arity: 1,
    domain: 'x ≠ kπ；角度模式下 x ≠ k·180°',
    complexDomain: 'z ≠ kπ',
    real: (args, mode) => {
      const sine = Math.sin(toRadians(args[0], mode))
      return Math.abs(sine) <= POLE_EPSILON ? Number.NaN : Math.cos(toRadians(args[0], mode)) / sine
    },
    complex: (args, mode) => complexCot(complexToRadians(args[0], mode)),
  },
  asin: {
    arity: 1,
    domain: '[-1, 1]；结果按当前角度单位输出',
    complexDomain: '主体分支，分支切割在实轴 (-∞, -1] 与 [1, ∞)',
    real: (args, mode) => Math.abs(args[0]) <= 1 ? fromRadians(Math.asin(args[0]), mode) : Number.NaN,
    complex: (args, mode) => complexFromRadians(complexAsin(args[0]), mode),
  },
  acos: {
    arity: 1,
    domain: '[-1, 1]；结果按当前角度单位输出',
    complexDomain: '主体分支，分支切割在实轴 (-∞, -1] 与 [1, ∞)',
    real: (args, mode) => Math.abs(args[0]) <= 1 ? fromRadians(Math.acos(args[0]), mode) : Number.NaN,
    complex: (args, mode) => complexFromRadians(complexAcos(args[0]), mode),
  },
  atan: {
    arity: 1,
    domain: '全体实数；结果按当前角度单位输出',
    complexDomain: '主体分支，分支切割在虚轴 i[1, ∞) 与 -i[1, ∞)',
    real: (args, mode) => fromRadians(Math.atan(args[0]), mode),
    complex: (args, mode) => complexFromRadians(complexAtan(args[0]), mode),
  },
  atan2: {
    arity: 2,
    domain: 'atan2(y, x)，y、x 为实数且不同时为 0；结果按当前角度单位输出',
    note: '实函数；复数模式不支持 atan2',
    real: (args, mode) => {
      const [y, x] = args
      if (!Number.isFinite(y) || !Number.isFinite(x) || (y === 0 && x === 0)) return Number.NaN
      return fromRadians(Math.atan2(y, x), mode)
    },
  },
  sinh: {
    arity: 1,
    domain: '全体实数',
    complexDomain: '全体复数',
    real: (args) => Math.sinh(args[0]),
    complex: (args) => complexSinh(args[0]),
  },
  cosh: {
    arity: 1,
    domain: '全体实数',
    complexDomain: '全体复数',
    real: (args) => Math.cosh(args[0]),
    complex: (args) => complexCosh(args[0]),
  },
  tanh: {
    arity: 1,
    domain: '全体实数',
    complexDomain: 'z ≠ iπ/2 + ikπ',
    real: (args) => Math.tanh(args[0]),
    complex: (args) => complexTanh(args[0]),
  },
  sech: {
    arity: 1,
    domain: '全体实数',
    complexDomain: 'z ≠ iπ/2 + ikπ',
    real: (args) => 1 / Math.cosh(args[0]),
    complex: (args) => complexSech(args[0]),
  },
  csch: {
    arity: 1,
    domain: 'x ≠ 0',
    complexDomain: 'z ≠ ikπ',
    real: (args) => Math.abs(Math.sinh(args[0])) <= POLE_EPSILON ? Number.NaN : 1 / Math.sinh(args[0]),
    complex: (args) => complexCsch(args[0]),
  },
  coth: {
    arity: 1,
    domain: 'x ≠ 0',
    complexDomain: 'z ≠ ikπ',
    real: (args) => Math.abs(Math.sinh(args[0])) <= POLE_EPSILON ? Number.NaN : 1 / Math.tanh(args[0]),
    complex: (args) => complexCoth(args[0]),
  },
  asinh: {
    arity: 1,
    domain: '全体实数',
    complexDomain: '主体分支，分支切割在虚轴 (-i∞, -i] 与 [i, i∞)',
    real: (args) => Math.asinh(args[0]),
    complex: (args) => complexAsinh(args[0]),
  },
  acosh: {
    arity: 1,
    domain: 'x ≥ 1',
    complexDomain: '主体分支，分支切割在实轴 (-∞, 1)',
    real: (args) => args[0] >= 1 ? Math.acosh(args[0]) : Number.NaN,
    complex: (args) => complexAcosh(args[0]),
  },
  atanh: {
    arity: 1,
    domain: '|x| < 1',
    complexDomain: '主体分支，分支切割在实轴 (-∞, -1] 与 [1, ∞)',
    real: (args) => Math.abs(args[0]) < 1 ? Math.atanh(args[0]) : Number.NaN,
    complex: (args) => complexAtanh(args[0]),
  },
  sqrt: {
    arity: 1,
    domain: 'x ≥ 0（实数域）',
    complexDomain: '主体分支，分支切割为负实轴',
    note: '科学计算器对负数自动使用复数主值',
    real: (args) => Math.sqrt(args[0]),
    complex: (args) => complexSqrt(args[0]),
  },
  abs: {
    arity: 1,
    domain: '全体实数',
    complexDomain: '全体复数，结果为非负实数',
    real: (args) => Math.abs(args[0]),
    complex: (args) => ({ re: complexAbs(args[0]), im: 0 }),
  },
  ln: {
    arity: 1,
    domain: 'x > 0',
    complexDomain: 'z ≠ 0；主体分支，分支切割为负实轴',
    real: (args) => Math.log(args[0]),
    complex: (args) => complexLn(args[0]),
  },
  log: {
    arity: 1,
    domain: 'x > 0',
    complexDomain: 'z ≠ 0；主体分支，分支切割为负实轴',
    note: '常用对数（以 10 为底）',
    real: (args) => Math.log10(args[0]),
    complex: (args) => complexLog10(args[0]),
  },
  exp: {
    arity: 1,
    domain: '全体实数',
    complexDomain: '全体复数',
    real: (args) => Math.exp(args[0]),
    complex: (args) => complexExp(args[0]),
  },
  floor: {
    arity: 1,
    domain: '全体实数',
    real: (args) => Math.floor(args[0]),
  },
  ceil: {
    arity: 1,
    domain: '全体实数',
    real: (args) => Math.ceil(args[0]),
  },
  round: {
    arity: 1,
    domain: '全体实数',
    real: (args) => Math.round(args[0]),
  },
}

export interface MathFunctionSpec {
  name: string
  arity: 1 | 2
  domain: string
  complex: boolean
  complexDomain?: string
  note?: string
}

export const MATH_FUNCTION_SPECS: readonly MathFunctionSpec[] = Object.entries(functionTable).map(
  ([name, implementation]) => ({
    name,
    arity: implementation.arity,
    domain: implementation.domain,
    complex: Boolean(implementation.complex),
    complexDomain: implementation.complexDomain,
    note: implementation.note,
  }),
)

export function getMathFunctionSpec(name: string): MathFunctionSpec | undefined {
  return MATH_FUNCTION_SPECS.find((spec) => spec.name === name)
}

export interface MathConstantSpec {
  name: string
  complex: boolean
  note: string
}

export const MATH_CONSTANT_SPECS: readonly MathConstantSpec[] = [
  { name: 'pi', complex: true, note: '圆周率 π' },
  { name: 'e', complex: true, note: '自然常数 e' },
  { name: 'i', complex: true, note: '虚数单位，仅复数模式可用；pi、e 在两种模式均可用' },
]

export const MATH_ANGLE_MODE_NOTE =
  '三角/反三角函数按 angleMode 解释：rad 为弧度，deg 为角度；反三角与 atan2 的结果也按当前角度单位输出；双曲函数不受角度模式影响。'

function factorial(value: number): number {
  if (!Number.isInteger(value) || value < 0 || value > MAX_FACTORIAL) return Number.NaN
  let result = 1
  for (let index = 2; index <= value; index += 1) result *= index
  return result
}

function tokenize(expression: string): Token[] {
  const tokens: Token[] = []
  let position = 0
  while (position < expression.length) {
    const rest = expression.slice(position)
    const whitespace = /^\s+/.exec(rest)
    if (whitespace) {
      position += whitespace[0].length
      continue
    }
    const number = /^(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?/.exec(rest)
    const identifier = /^[A-Za-z_][A-Za-z0-9_]*/.exec(rest)
    let token: Token
    if (number) {
      if (!Number.isFinite(Number(number[0]))) throw new Error('数学表达式中的数值超出范围')
      token = { kind: 'number', value: number[0] }
    } else if (identifier) {
      token = { kind: 'identifier', value: identifier[0] }
    } else if ('+-*/^()!,'.includes(rest[0])) {
      token = { kind: 'symbol', value: rest[0] }
    } else {
      throw new Error(`数学表达式含有非法字符：${rest[0]}`)
    }
    tokens.push(token)
    if (tokens.length > MAX_TOKENS) throw new Error('数学表达式的符号数量过多')
    position += token.value.length
  }
  tokens.push({ kind: 'end', value: '' })
  return tokens
}

function parseAst(
  expression: string,
  allowVariable: boolean,
  allowImaginary: boolean,
  complexMode: boolean,
): Node {
  if (typeof expression !== 'string') throw new Error('数学表达式必须是字符串')
  if (expression.length > MAX_LENGTH) throw new Error('数学表达式长度不能超过160个字符')
  if (!expression.trim()) throw new Error('数学表达式不能为空')
  const tokens = tokenize(expression)
  let position = 0
  let nesting = 0
  const peek = () => tokens[position]
  const consume = (value: string): boolean => {
    if (peek().value !== value) return false
    position += 1
    return true
  }
  const checked = (node: Node): Node => {
    if (node.depth > MAX_DEPTH) throw new Error('数学表达式深度不能超过24层')
    return node
  }
  const nested = (parse: () => Node): Node => {
    nesting += 1
    if (nesting > MAX_DEPTH) throw new Error('数学表达式深度不能超过24层')
    try {
      return parse()
    } finally {
      nesting -= 1
    }
  }
  const binary = (operator: string, left: Node, right: Node): Node => checked({
    kind: 'binary', operator, left, right, depth: 1 + Math.max(left.depth, right.depth),
  })
  const expectClosing = () => {
    if (!consume(')')) throw new Error('数学表达式缺少右括号')
  }
  function primary(): Node {
    const token = peek()
    if (token.kind === 'number') {
      position += 1
      return { kind: 'number', value: Number(token.value), depth: 1 }
    }
    if (consume('(')) {
      const result = nested(sum)
      expectClosing()
      return result
    }
    if (token.kind === 'identifier') {
      position += 1
      if (token.value === 'x') {
        if (!allowVariable) throw new Error('科学计算器不支持变量 x')
        return { kind: 'variable', depth: 1 }
      }
      if (token.value === 'pi' || token.value === 'e') {
        return { kind: 'number', value: token.value === 'pi' ? Math.PI : Math.E, depth: 1 }
      }
      if (token.value === 'i' && allowImaginary) {
        return { kind: 'iota', depth: 1 }
      }
      const implementation = functionTable[token.value]
      if (!implementation) throw new Error(`数学表达式含有非法标识符：${token.value}`)
      if (complexMode && !implementation.complex) {
        throw new Error(`数学函数 ${token.value} 不支持复数`)
      }
      if (!consume('(')) throw new Error('数学函数的参数必须放在括号内')
      const args: Node[] = []
      if (!consume(')')) {
        args.push(nested(sum))
        while (consume(',')) args.push(nested(sum))
        expectClosing()
      }
      if (args.length !== implementation.arity) {
        throw new Error(`数学函数 ${token.value} 需要 ${implementation.arity} 个参数`)
      }
      return checked({
        kind: 'call',
        fn: token.value,
        args,
        depth: 1 + Math.max(0, ...args.map((argument) => argument.depth)),
      })
    }
    throw new Error('数学表达式缺少数值、变量或函数参数')
  }
  function postfix(): Node {
    let node = primary()
    while (consume('!')) {
      node = checked({ kind: 'factorial', operand: node, depth: node.depth + 1 })
    }
    return node
  }
  function power(): Node {
    const left = postfix()
    return consume('^') ? binary('^', left, nested(unary)) : left
  }
  function unary(): Node {
    if (peek().value === '+' || peek().value === '-') {
      const operator = tokens[position++].value
      const operand = nested(unary)
      return checked({ kind: 'unary', operator, operand, depth: operand.depth + 1 })
    }
    return power()
  }
  function product(): Node {
    let node = unary()
    while (true) {
      if (peek().value === '*' || peek().value === '/') {
        const operator = tokens[position++].value
        node = binary(operator, node, unary())
        continue
      }
      if (allowImaginary && peek().kind === 'identifier' && peek().value === 'i') {
        node = binary('*', node, unary())
        continue
      }
      if (allowImaginary && peek().value === '(') {
        node = binary('*', node, unary())
        continue
      }
      break
    }
    return node
  }
  function sum(): Node {
    let node = product()
    while (peek().value === '+' || peek().value === '-') {
      const operator = tokens[position++].value
      node = binary(operator, node, product())
    }
    return node
  }
  const root = sum()
  if (peek().kind !== 'end') throw new Error('数学表达式存在多余内容或缺少运算符')
  return root
}

function evaluateReal(node: Node, x: number, angleMode: MathAngleMode): number {
  switch (node.kind) {
    case 'number': return node.value
    case 'iota': return Number.NaN
    case 'variable': return x
    case 'unary': {
      const value = evaluateReal(node.operand, x, angleMode)
      return node.operator === '-' ? -value : value
    }
    case 'call': {
      const implementation = functionTable[node.fn]
      if (!implementation) return Number.NaN
      return implementation.real(node.args.map((argument) => evaluateReal(argument, x, angleMode)), angleMode)
    }
    case 'factorial': return factorial(evaluateReal(node.operand, x, angleMode))
    case 'binary': {
      const left = evaluateReal(node.left, x, angleMode)
      const right = evaluateReal(node.right, x, angleMode)
      switch (node.operator) {
        case '+': return left + right
        case '-': return left - right
        case '*': return left * right
        case '/': return left / right
        case '^': return Number.isFinite(right) && Math.abs(right) <= MAX_EXPONENT
          ? Math.pow(left, right)
          : Number.NaN
        default: throw new Error('数学表达式含有非法运算符')
      }
    }
  }
}

function evaluateComplex(node: Node, x: Complex, angleMode: MathAngleMode): Complex {
  switch (node.kind) {
    case 'number': return { re: node.value, im: 0 }
    case 'iota': return { re: 0, im: 1 }
    case 'variable': return x
    case 'unary': {
      const value = evaluateComplex(node.operand, x, angleMode)
      return node.operator === '-' ? complexNeg(value) : value
    }
    case 'call': {
      const implementation = functionTable[node.fn]
      if (!implementation?.complex) return NAN_COMPLEX
      return implementation.complex(
        node.args.map((argument) => evaluateComplex(argument, x, angleMode)),
        angleMode,
      )
    }
    case 'factorial': {
      const value = evaluateComplex(node.operand, x, angleMode)
      if (value.im !== 0) return NAN_COMPLEX
      return { re: factorial(value.re), im: 0 }
    }
    case 'binary': {
      const left = evaluateComplex(node.left, x, angleMode)
      const right = evaluateComplex(node.right, x, angleMode)
      switch (node.operator) {
        case '+': return complexAdd(left, right)
        case '-': return complexSub(left, right)
        case '*': return complexMul(left, right)
        case '/': return complexDiv(left, right)
        case '^': return complexPow(left, right)
        default: throw new Error('数学表达式含有非法运算符')
      }
    }
  }
}

export interface MathExpressionOptions {
  angleMode?: MathAngleMode
  allowVariable?: boolean
}

export function compileMathExpressionWithOptions(
  expression: string,
  options: MathExpressionOptions = {},
): (x?: number) => number {
  const angleMode = options.angleMode ?? 'rad'
  const allowVariable = options.allowVariable ?? true
  const root = parseAst(expression, allowVariable, false, false)
  return (x = 0) => evaluateReal(root, x, angleMode)
}

export function compileMathExpression(expression: string): (x: number) => number {
  const compiled = compileMathExpressionWithOptions(expression, {
    angleMode: 'rad',
    allowVariable: true,
  })
  return (x: number) => compiled(x)
}

export function compileComplexMathExpressionWithOptions(
  expression: string,
  options: MathExpressionOptions = {},
): (x?: Complex | number) => Complex {
  const angleMode = options.angleMode ?? 'rad'
  const allowVariable = options.allowVariable ?? true
  const root = parseAst(expression, allowVariable, true, true)
  return (x: Complex | number = 0) => {
    const result = evaluateComplex(root, toComplex(x), angleMode)
    return isComplexFinite(result) ? result : NAN_COMPLEX
  }
}

export function compileComplexMathExpression(expression: string): (x?: Complex | number) => Complex {
  return compileComplexMathExpressionWithOptions(expression, {
    angleMode: 'rad',
    allowVariable: true,
  })
}
