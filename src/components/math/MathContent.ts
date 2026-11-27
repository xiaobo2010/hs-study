import katex from 'katex'

export type MathSegment =
  | { type: 'text'; value: string }
  | { type: 'math'; value: string; display: boolean }

const MATH_SCAN_RE = /\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|\\\(([\s\S]+?)\\\)|(?<![\d\\$])\$([^$\n]+?)\$/g

const KATEX_TEXT_CLASS = 'math-content__text'

export function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

export function splitMathSegments(source: string): MathSegment[] {
  const segments: MathSegment[] = []
  let cursor = 0
  MATH_SCAN_RE.lastIndex = 0
  let match = MATH_SCAN_RE.exec(source)
  while (match !== null) {
    if (match.index > cursor) segments.push({ type: 'text', value: source.slice(cursor, match.index) })
    const display = match[1] !== undefined || match[2] !== undefined
    const tex = (match[1] ?? match[2] ?? match[3] ?? match[4] ?? '').trim()
    if (tex) segments.push({ type: 'math', value: tex, display })
    else segments.push({ type: 'text', value: match[0] })
    cursor = match.index + match[0].length
    match = MATH_SCAN_RE.exec(source)
  }
  if (cursor < source.length) segments.push({ type: 'text', value: source.slice(cursor) })
  return segments
}

export function normalizeTextControls(text: string): string {
  return stripFigureCommands(
    text
      .replace(/\[FIGURE\]/gi, '')
      .replace(/\\underline\s*\{\s*\\hspace\*?\s*\{\s*\d+(?:\.\d+)?(?:em|ex|pt|mm|cm|in)\s*\}\s*\}/g, '________')
      .replace(/\\qquad(?![A-Za-z])|\\quad(?![A-Za-z])/g, '　'),
  )
}

const FIGURE_MACRO_RE = /\\(?:solutionfigure|texfigure|choicetexfigure|examfiguregroup|bitmapinclude|texinclude)(?![A-Za-z])/g

function consumeBracketGroups(text: string, start: number): number {
  let i = start
  for (;;) {
    const open = text[i]
    if (open !== '[' && open !== '{') return i
    const close = open === '[' ? ']' : '}'
    let depth = 0
    let j = i
    let closed = false
    for (; j < text.length; j++) {
      const ch = text[j]
      if (ch === '\\') {
        j++
        continue
      }
      if (ch === open) depth++
      else if (ch === close) {
        depth--
        if (depth === 0) {
          closed = true
          break
        }
      }
    }
    if (!closed) return i
    i = j + 1
  }
}

export function stripFigureCommands(text: string): string {
  let out = ''
  let cursor = 0
  FIGURE_MACRO_RE.lastIndex = 0
  let match = FIGURE_MACRO_RE.exec(text)
  while (match !== null) {
    out += text.slice(cursor, match.index)
    const afterName = match.index + match[0].length
    cursor = consumeBracketGroups(text, afterName)
    if (FIGURE_MACRO_RE.lastIndex < cursor) FIGURE_MACRO_RE.lastIndex = cursor
    match = FIGURE_MACRO_RE.exec(text)
  }
  out += text.slice(cursor)
  return out
}

export function isMachineAlt(alt: string): boolean {
  const core = alt.trim().replace(/^(?:stem|solution|figure|fig)\s*[:：]\s*/i, '').trim()
  if (!core) return false
  if (/[^\w./-]/.test(core)) return false
  return core.includes('/') || /\.(?:tex|png|svg|jpe?g|pdf)$/i.test(core)
}

export function displayAlt(alt: string | null | undefined, fallback: string): string {
  const trimmed = alt?.trim()
  if (!trimmed) return fallback
  return isMachineAlt(trimmed) ? fallback : trimmed
}

function normalizeListControls(text: string, levels: number[]): string {
  return text.replace(/\\(begin|end)\{enumerate\}(?:\[[^\]\n]*\])?|\\item(?![A-Za-z])(?:\[([^\]\n]*)\])?[ \t]*/g, (token, boundary: string | undefined, label: string | undefined) => {
    if (boundary === 'begin') {
      levels.push(0)
      return '\n'
    }
    if (boundary === 'end') {
      if (!levels.length) return token
      levels.pop()
      return '\n'
    }
    if (!levels.length) return token
    const index = levels.length - 1
    levels[index] += 1
    return `\n${label?.trim() || `（${levels[index]}）`} `
  })
}

function renderTextSegment(raw: string, levels: number[]): string {
  const codes: string[] = []
  let out = escapeHtml(normalizeTextControls(normalizeListControls(raw, levels)))
  out = out.replace(/`([^`\n]+)`/g, (_full: string, code: string) => {
    codes.push(code)
    return `\u0000${codes.length - 1}\u0000`
  })
  out = out.replace(/\*\*([^*]+?)\*\*/g, '<strong>$1</strong>')
  out = out.replace(/\u0000(\d+)\u0000/g, (_full: string, index: string) => {
    const code = codes[Number(index)] ?? ''
    return `<code class="math-content__code">${code}</code>`
  })
  out = out.replace(/\n/g, '<br>')
  return out
}

function renderMathSegment(tex: string, display: boolean): string {
  try {
    return katex.renderToString(tex, {
      displayMode: display,
      throwOnError: true,
      trust: false,
      strict: 'warn',
      maxExpand: 1000,
      maxSize: 10,
      output: 'htmlAndMathml',
    })
  } catch {
    return `<code class="math-content__fallback">${escapeHtml(tex)}</code>`
  }
}

export function renderMathContent(source: string): string {
  const levels: number[] = []
  const parts = splitMathSegments(source).map((segment) =>
    segment.type === 'math'
      ? renderMathSegment(segment.value, segment.display)
      : renderTextSegment(segment.value, levels),
  )
  return `<div class="${KATEX_TEXT_CLASS}">${parts.join('')}</div>`
}
