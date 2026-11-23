type Token = { value: string; kind: 'number' | 'identifier' | 'symbol' | 'end' }
type Node =
  | { kind: 'number'; value: number; depth: number }
  | { kind: 'variable'; depth: number }
  | { kind: 'unary'; operator: string; operand: Node; depth: number }
  | { kind: 'binary'; operator: string; left: Node; right: Node; depth: number }
  | { kind: 'call'; fn: string; argument: Node; depth: number }
  | { kind: 'factorial'; operand: Node; depth: number }

export type MathAngleMode = 'rad' | 'deg'

const MAX_LENGTH = 160
const MAX_TOKENS = 128
const MAX_DEPTH = 24
const MAX_EXPONENT = 1024
const MAX_FACTORIAL = 170

function toRadians(value: number, mode: MathAngleMode): number {
  return mode === 'deg' ? value * Math.PI / 180 : value
}

function fromRadians(value: number, mode: MathAngleMode): number {
  return mode === 'deg' ? value * 180 / Math.PI : value
}

const functions = new Map<string, (value: number, mode: MathAngleMode) => number>([
  ['sin', (value, mode) => Math.sin(toRadians(value, mode))],
  ['cos', (value, mode) => Math.cos(toRadians(value, mode))],
  ['tan', (value, mode) => {
    const radians = toRadians(value, mode)
    return Math.abs(Math.cos(radians)) <= 1e-12 ? NaN : Math.tan(radians)
  }],
  ['asin', (value, mode) => fromRadians(Math.asin(value), mode)],
  ['acos', (value, mode) => fromRadians(Math.acos(value), mode)],
  ['atan', (value, mode) => fromRadians(Math.atan(value), mode)],
  ['sqrt', (value) => Math.sqrt(value)],
  ['abs', (value) => Math.abs(value)],
  ['ln', (value) => Math.log(value)],
  ['log', (value) => Math.log10(value)],
  ['exp', (value) => Math.exp(value)],
  ['floor', (value) => Math.floor(value)],
  ['ceil', (value) => Math.ceil(value)],
  ['round', (value) => Math.round(value)],
])

function factorial(value: number): number {
  if (!Number.isInteger(value) || value < 0 || value > MAX_FACTORIAL) return NaN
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
    } else if ('+-*/^()!'.includes(rest[0])) {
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

function evaluate(node: Node, x: number, angleMode: MathAngleMode): number {
  switch (node.kind) {
    case 'number': return node.value
    case 'variable': return x
    case 'unary': {
      const value = evaluate(node.operand, x, angleMode)
      return node.operator === '-' ? -value : value
    }
    case 'call': {
      const fn = functions.get(node.fn)
      return fn ? fn(evaluate(node.argument, x, angleMode), angleMode) : NaN
    }
    case 'factorial': return factorial(evaluate(node.operand, x, angleMode))
    case 'binary': {
      const left = evaluate(node.left, x, angleMode)
      const right = evaluate(node.right, x, angleMode)
      switch (node.operator) {
        case '+': return left + right
        case '-': return left - right
        case '*': return left * right
        case '/': return left / right
        case '^': return Number.isFinite(right) && Math.abs(right) <= MAX_EXPONENT
          ? Math.pow(left, right)
          : NaN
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
      if (!functions.has(token.value)) throw new Error(`数学表达式含有非法标识符：${token.value}`)
      if (!consume('(')) throw new Error('数学函数的参数必须放在括号内')
      const argument = nested(sum)
      expectClosing()
      return checked({ kind: 'call', fn: token.value, argument, depth: argument.depth + 1 })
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
    while (peek().value === '*' || peek().value === '/') {
      const operator = tokens[position++].value
      node = binary(operator, node, unary())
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
  return (x = 0) => evaluate(root, x, angleMode)
}

export function compileMathExpression(expression: string): (x: number) => number {
  const compiled = compileMathExpressionWithOptions(expression, {
    angleMode: 'rad',
    allowVariable: true,
  })
  return (x: number) => compiled(x)
}
