const INLINE_CODE_CLASS = 'rounded-sm bg-ink/[0.06] px-1 py-0.5 font-mono text-[0.85em]'
const PRE_CLASS = 'my-2 overflow-x-auto rounded-lg border border-line bg-ink/[0.03] p-3 font-mono text-[0.85em] leading-6'
const P_CLASS = 'my-1.5'
const UL_CLASS = 'my-1.5 list-disc space-y-1 pl-5'
const OL_CLASS = 'my-1.5 list-decimal space-y-1 pl-5'
const QUOTE_CLASS = 'my-2 border-l-2 border-line pl-3.5 text-ink-soft [&>*]:my-1'
const HR_CLASS = 'my-3 border-t border-line'
const LINK_CLASS = 'text-brand underline underline-offset-4'
const TABLE_WRAP_CLASS = 'my-2.5 overflow-x-auto'
const TABLE_CLASS = 'w-full border-collapse text-sm'
const TH_CLASS = 'border border-line bg-ink/[0.04] px-2.5 py-1.5 text-left font-medium text-ink'
const TD_CLASS = 'border border-line px-2.5 py-1.5 align-top text-ink'
const NOTE_TD_CLASS = 'border border-line px-2.5 py-1.5 text-2xs text-ink-faint'

const HEADING_CLASSES: Record<number, string> = {
  2: 'mt-4 mb-2 font-display text-xl font-medium text-ink',
  3: 'mt-3 mb-1.5 font-display text-lg font-medium text-ink',
  4: 'mt-2.5 mb-1 font-display text-base font-medium text-ink',
  5: 'mt-2 mb-1 font-display text-sm font-medium text-ink',
}

const MAX_QUOTE_DEPTH = 3
const MAX_TABLE_COLS = 12
const MAX_TABLE_ROWS = 30

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

function emphasis(text: string): string {
  let out = text.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>')
  out = out.replace(/__([^_\n]+)__/g, '<strong>$1</strong>')
  out = out.replace(/(?<![\w*])\*([^*\n]+)\*(?![\w*])/g, '<em>$1</em>')
  out = out.replace(/(?<![\w_])_([^_\n]+)_(?![\w_])/g, '<em>$1</em>')
  return out
}

function safeHref(raw: string): { href: string; external: boolean } | null {
  const value = raw.trim()
  if (value === '') return null
  if (/^https?:\/\/\S+$/i.test(value)) return { href: value, external: true }
  if (/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(value)) return null
  if (value.startsWith('//')) return null
  if (/[\s<>"'`\\]/.test(value)) return null
  return { href: value, external: false }
}

function renderInline(escaped: string): string {
  const stash: string[] = []
  const keep = (html: string): string => {
    stash.push(html)
    return `\u0000${stash.length - 1}\u0000`
  }
  let out = escaped.replace(/`([^`\n]+)`/g, (_m, code: string) => keep(`<code class="${INLINE_CODE_CLASS}">${code}</code>`))
  out = out.replace(/\[([^\]\n]+)\]\(([^()\s]+)\)/g, (_m, label: string, href: string) => {
    const target = safeHref(href)
    if (target === null) return emphasis(label)
    const rel = target.external ? ' rel="noopener noreferrer" target="_blank"' : ''
    return keep(`<a class="${LINK_CLASS}" href="${target.href}"${rel}>${emphasis(label)}</a>`)
  })
  out = emphasis(out)
  out = out.replace(/\u0000(\d+)\u0000/g, (_m, index: string) => stash[Number(index)] ?? '')
  return out
}

function isTableSeparator(line: string): boolean {
  const trimmed = line.trim()
  if (!trimmed.includes('-')) return false
  return /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/.test(trimmed)
}

function splitRow(line: string): string[] {
  let row = line.trim()
  if (row.startsWith('|')) row = row.slice(1)
  if (row.endsWith('|')) row = row.slice(0, -1)
  return row.split('|').map((cell) => cell.trim())
}

function renderTable(header: string[], rows: string[][]): string {
  const cols = Math.min(header.length, MAX_TABLE_COLS)
  const cappedRows = rows.slice(0, MAX_TABLE_ROWS)
  const truncated = rows.length > MAX_TABLE_ROWS || header.length > MAX_TABLE_COLS
  const head = header.slice(0, cols).map((cell) => `<th class="${TH_CLASS}">${renderInline(cell)}</th>`).join('')
  const body = cappedRows.map((row) => {
    const cells: string[] = []
    for (let i = 0; i < cols; i++) cells.push(`<td class="${TD_CLASS}">${renderInline(row[i] ?? '')}</td>`)
    return `<tr>${cells.join('')}</tr>`
  })
  if (truncated) body.push(`<tr><td class="${NOTE_TD_CLASS}" colspan="${cols}">表格较大，只显示前面的部分</td></tr>`)
  return `<div class="${TABLE_WRAP_CLASS}"><table class="${TABLE_CLASS}"><thead><tr>${head}</tr></thead><tbody>${body.join('')}</tbody></table></div>`
}

function renderBlocks(lines: string[], depth: number): string {
  const html: string[] = []
  let para: string[] = []
  let list: 'ul' | 'ol' | null = null
  let code: string[] | null = null

  const flushPara = () => {
    if (para.length > 0) {
      html.push(`<p class="${P_CLASS}">${para.map(renderInline).join('<br>')}</p>`)
      para = []
    }
  }
  const flushList = () => {
    if (list !== null) {
      html.push(`</${list}>`)
      list = null
    }
  }

  let i = 0
  while (i < lines.length) {
    const line = lines[i] ?? ''
    if (code !== null) {
      if (/^```/.test(line)) {
        html.push(`<pre class="${PRE_CLASS}"><code>${code.join('\n')}</code></pre>`)
        code = null
      } else {
        code.push(line)
      }
      i++
      continue
    }
    if (/^```/.test(line)) {
      flushPara()
      flushList()
      code = []
      i++
      continue
    }
    if (line.trim() === '') {
      flushPara()
      flushList()
      i++
      continue
    }
    const heading = /^(#{1,6})\s+(.*)$/.exec(line)
    if (heading !== null) {
      flushPara()
      flushList()
      const level = Math.min(5, Math.max(2, (heading[1] ?? '').length + 1))
      html.push(`<h${level} class="${HEADING_CLASSES[level] ?? HEADING_CLASSES[5]}">${renderInline(heading[2] ?? '')}</h${level}>`)
      i++
      continue
    }
    if (/^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/.test(line)) {
      flushPara()
      flushList()
      html.push(`<hr class="${HR_CLASS}" />`)
      i++
      continue
    }
    if (/^\s*&gt;\s?/.test(line)) {
      flushPara()
      flushList()
      const inner: string[] = []
      while (i < lines.length && /^\s*&gt;\s?/.test(lines[i] ?? '')) {
        inner.push((lines[i] ?? '').replace(/^\s*&gt;\s?/, ''))
        i++
      }
      const body = depth < MAX_QUOTE_DEPTH ? renderBlocks(inner, depth + 1) : `<p class="${P_CLASS}">${inner.map(renderInline).join('<br>')}</p>`
      html.push(`<blockquote class="${QUOTE_CLASS}">${body}</blockquote>`)
      continue
    }
    if (line.includes('|') && isTableSeparator(lines[i + 1] ?? '')) {
      flushPara()
      flushList()
      const header = splitRow(line)
      i += 2
      const rows: string[][] = []
      while (i < lines.length && (lines[i] ?? '').trim() !== '' && (lines[i] ?? '').includes('|')) {
        rows.push(splitRow(lines[i] ?? ''))
        i++
      }
      html.push(renderTable(header, rows))
      continue
    }
    const ul = /^\s*[-*+]\s+(.*)$/.exec(line)
    if (ul !== null) {
      flushPara()
      if (list !== 'ul') {
        flushList()
        list = 'ul'
        html.push(`<ul class="${UL_CLASS}">`)
      }
      html.push(`<li>${renderInline(ul[1] ?? '')}</li>`)
      i++
      continue
    }
    const ol = /^\s*\d+[.)、]\s+(.*)$/.exec(line)
    if (ol !== null) {
      flushPara()
      if (list !== 'ol') {
        flushList()
        list = 'ol'
        html.push(`<ol class="${OL_CLASS}">`)
      }
      html.push(`<li>${renderInline(ol[1] ?? '')}</li>`)
      i++
      continue
    }
    flushList()
    para.push(line)
    i++
  }
  if (code !== null) {
    html.push(`<pre class="${PRE_CLASS}"><code>${code.join('\n')}</code></pre>`)
  }
  flushPara()
  flushList()
  return html.join('')
}

export function renderMarkdownSafe(source: string): string {
  const escaped = escapeHtml(source.replace(/\r\n?/g, '\n'))
  return renderBlocks(escaped.split('\n'), 0)
}
