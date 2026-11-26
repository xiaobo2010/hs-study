import assert from 'node:assert/strict'
import test from 'node:test'
import { renderMarkdownSafe } from '../../src/components/MarkdownRender'

test('标题段落粗斜体与行内代码', () => {
  const html = renderMarkdownSafe('# 大标题\n\n正文 **加粗** 和 *斜体* 与 `code`。')
  assert.match(html, /<h2[^>]*>大标题<\/h2>/)
  assert.match(html, /<strong>加粗<\/strong>/)
  assert.match(html, /<em>斜体<\/em>/)
  assert.match(html, /<code[^>]*>code<\/code>/)
  assert.match(html, /<p[^>]*>正文 /)
})

test('列表引用分隔线', () => {
  const html = renderMarkdownSafe('- 甲\n- 乙\n\n1. 一\n2. 二\n\n> 引用一句\n\n---')
  assert.match(html, /<ul[^>]*>[\s\S]*<li>甲<\/li>[\s\S]*<li>乙<\/li>[\s\S]*<\/ul>/)
  assert.match(html, /<ol[^>]*>[\s\S]*<li>一<\/li>[\s\S]*<li>二<\/li>[\s\S]*<\/ol>/)
  assert.match(html, /<blockquote[^>]*>[\s\S]*引用一句[\s\S]*<\/blockquote>/)
  assert.match(html, /<hr [^>]*\/>/)
})

test('代码块内容原样转义', () => {
  const html = renderMarkdownSafe('```\n<script>alert(1)</script>\n```')
  assert.ok(!html.includes('<script>'))
  assert.match(html, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/)
})

test('原始 HTML 与属性注入一律转义', () => {
  const html = renderMarkdownSafe('<img src=x onerror=alert(1)> **<b>x</b>**')
  assert.ok(!html.includes('<img'))
  assert.ok(!html.includes('<b>'))
  assert.match(html, /&lt;img src=x onerror=alert\(1\)&gt;/)
})

test('外链 http(s) 带 noopener，站内相对路径不带 target', () => {
  const html = renderMarkdownSafe('[官网](https://example.com/a) 和 [我的练习](/library?tab=practice) 和 [锚点](#sec)')
  assert.match(html, /<a[^>]*href="https:\/\/example\.com\/a"[^>]*rel="noopener noreferrer" target="_blank">官网<\/a>/)
  const inner = /<a[^>]*href="\/library\?tab=practice"[^>]*>我的练习<\/a>/.test(html)
  assert.ok(inner)
  assert.ok(!/<a[^>]*href="\/library[^"]*"[^>]*target=/.test(html))
  assert.match(html, /<a[^>]*href="#sec"[^>]*>锚点<\/a>/)
})

test('javascript/data/协议相对链接降级为纯文本', () => {
  const html = renderMarkdownSafe('[x](javascript:alert(1)) [y](data:text/html,xx) [z](//evil.example) [w](vbscript:x)')
  assert.ok(!html.includes('<a'))
  assert.ok(!/javascript:/.test(html.replace(/<\/?[^>]+>/g, '')) || html.includes('javascript:alert(1)'))
  assert.match(html, /x/)
})

test('链接属性引号被转义，无法注入属性', () => {
  const html = renderMarkdownSafe('[t](https://e.com/a"onmouseover="x)')
  assert.ok(!html.includes('onmouseover="x"'))
  assert.ok(!/<a/.test(html) || html.includes('&quot;onmouseover=&quot;'))
})

test('表格渲染有界', () => {
  const html = renderMarkdownSafe('| 甲 | 乙 |\n| --- | --- |\n| 1 | 2 |')
  assert.match(html, /<table[^>]*>/)
  assert.match(html, /<th[^>]*>甲<\/th>/)
  assert.match(html, /<td[^>]*>2<\/td>/)
  const rows = Array.from({ length: 40 }, (_, i) => `| r${i} | v |`).join('\n')
  const big = renderMarkdownSafe(`| 甲 | 乙 |\n| --- | --- |\n${rows}`)
  assert.match(big, /表格较大，只显示前面的部分/)
  assert.ok((big.match(/<tr>/g) ?? []).length <= 32)
})

test('表格单元格内的 HTML 被转义', () => {
  const html = renderMarkdownSafe('| 甲 |\n| --- |\n| <script>x</script> |')
  assert.ok(!html.includes('<script>'))
})

test('空内容返回空串', () => {
  assert.equal(renderMarkdownSafe(''), '')
  assert.equal(renderMarkdownSafe('   \n\n  '), '')
})
