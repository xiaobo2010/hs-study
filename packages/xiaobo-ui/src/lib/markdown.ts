// 受限 Markdown 渲染（聊天消息用）：先对全文做 HTML escape，再做白名单格式化。
// 安全边界：不透传任何 HTML 标签、不做链接自动可点化（URL 原样纯文本展示）、
// 行内代码/代码块内容保持已转义状态；支持标题/加粗/行内代码/代码块/有序无序列表。

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')
}

const INLINE_CODE_CLASS = 'rounded-sm bg-ink/[0.06] px-1 py-0.5 font-mono text-[0.85em]'
const PRE_CLASS =
  'my-1.5 overflow-x-auto rounded-lg border border-line bg-ink/[0.03] p-3 font-mono text-[0.85em] leading-6'
const HEADING_CLASS = 'font-display font-semibold text-ink'
const LIST_CLASS = 'my-1.5 list-disc space-y-0.5 pl-5'
const OLIST_CLASS = 'my-1.5 list-decimal space-y-0.5 pl-5'

function renderInline(text: string): string {
  const codes: string[] = []
  let out = text.replace(/`([^`\n]+)`/g, (_m: string, code: string) => {
    codes.push(code)
    return `\u0000${codes.length - 1}\u0000`
  })
  out = out.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
  out = out.replace(/\u0000(\d+)\u0000/g, (_m: string, i: string) => {
    const code = codes[Number(i)] ?? ''
    return `<code class="${INLINE_CODE_CLASS}">${code}</code>`
  })
  return out
}

export function renderChatMarkdown(source: string): string {
  const lines = escapeHtml(source.replace(/\r\n?/g, '\n')).split('\n')
  const html: string[] = []
  let para: string[] = []
  let list: 'ul' | 'ol' | null = null
  let code: string[] | null = null

  const flushPara = () => {
    if (para.length > 0) {
      html.push(`<p>${para.map(renderInline).join('<br>')}</p>`)
      para = []
    }
  }
  const flushList = () => {
    if (list !== null) {
      html.push(`</${list}>`)
      list = null
    }
  }

  for (const line of lines) {
    if (code !== null) {
      if (/^```/.test(line)) {
        html.push(`<pre class="${PRE_CLASS}"><code>${code.join('\n')}</code></pre>`)
        code = null
      } else {
        code.push(line)
      }
      continue
    }
    if (/^```/.test(line)) {
      flushPara()
      flushList()
      code = []
      continue
    }
    if (line.trim() === '') {
      flushPara()
      flushList()
      continue
    }
    const heading = /^(#{1,4})\s+(.*)$/.exec(line)
    if (heading !== null) {
      flushPara()
      flushList()
      const tag = heading[1].length === 1 ? 'h3' : 'h4'
      html.push(`<${tag} class="${HEADING_CLASS}">${renderInline(heading[2])}</${tag}>`)
      continue
    }
    const ul = /^\s*[-*]\s+(.*)$/.exec(line)
    if (ul !== null) {
      flushPara()
      if (list !== 'ul') {
        flushList()
        list = 'ul'
        html.push(`<ul class="${LIST_CLASS}">`)
      }
      html.push(`<li>${renderInline(ul[1])}</li>`)
      continue
    }
    const ol = /^\s*\d+[.)、]\s+(.*)$/.exec(line)
    if (ol !== null) {
      flushPara()
      if (list !== 'ol') {
        flushList()
        list = 'ol'
        html.push(`<ol class="${OLIST_CLASS}">`)
      }
      html.push(`<li>${renderInline(ol[1])}</li>`)
      continue
    }
    flushList()
    para.push(line)
  }
  if (code !== null) {
    html.push(`<pre class="${PRE_CLASS}"><code>${code.join('\n')}</code></pre>`)
  }
  flushPara()
  flushList()
  return html.join('')
}
