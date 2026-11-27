import assert from 'node:assert/strict'
import test from 'node:test'
import { describeSource, passageJumpHref } from '../../src/lib/sourceLabel'

test('flow 来源不露出原始标识', () => {
  const info = describeSource('flow:q01')
  assert.ok(!`${info.label}${info.detail}`.includes('flow:'))
  assert.equal(info.label, '语文 · 写作流程')
  assert.equal(info.href, '/chinese/composition?w=practice&question=q01')
  const custom = describeSource('flow:custom')
  assert.ok(!`${custom.label}${custom.detail}`.includes('flow:'))
  assert.equal(custom.href, '/chinese/composition?w=practice')
})

test('langup 支持条目片段：detail 精简、不重复去处，链接与按钮仍在', () => {
  const info = describeSource('langup:u01#2')
  assert.equal(info.label, '语文 · 语言升格 · 第 2 组')
  assert.equal(info.href, '/chinese/composition?w=langup')
  assert.equal(info.actionLabel, '去语言升格')
  assert.match(info.detail, /升格稿/)
  assert.ok(info.detail.length <= 20)
  assert.doesNotMatch(info.detail, /保存在|里，|回头能接着练/)
})

test('站内路由来源不重复解释去处，label 与按钮保留', () => {
  const info = describeSource('/math/mistakes')
  assert.equal(info.label, '数学 · 错题本')
  assert.equal(info.detail, '')
  assert.equal(info.actionLabel, '去错题本')
  assert.equal(info.href, '/math/mistakes')
})

test('question 与 practice 来源跳对应步骤并保留白名单参数', () => {
  assert.equal(describeSource('question:q01').href, '/chinese/composition?w=questions&question=q01')
  assert.equal(describeSource('practice:q01').href, '/chinese/composition?w=practice&question=q01')
  assert.equal(describeSource('passages:mp7').href, passageJumpHref('mp7'))
  assert.equal(passageJumpHref('mp7'), '/chinese/composition?w=passages&pass=mp7')
})

test('coach 中文来源给友好解释', () => {
  const info = describeSource('语文')
  assert.equal(info.label, 'AI 学习教练 · 语文')
  assert.equal(info.href, '/coach')
  assert.equal(describeSource('AI 学习教练').href, '/coach')
  assert.equal(describeSource('个人空间 · 语段仿写').href, '/library')
})

test('带 w 的站内路由识别具体页面', () => {
  const info = describeSource('/chinese/composition?w=langup')
  assert.equal(info.label, '语文 · 语言升格')
  const rewrite = describeSource('/chinese/composition?w=rewrite&from=langup:u01')
  assert.equal(rewrite.label, '语文 · 片段修改')
  assert.equal(rewrite.href, '/chinese/composition?w=rewrite')
})

test('安全 query 白名单保留，其余丢弃，恶意值不进链接', () => {
  const info = describeSource('/chinese/composition?w=passages&pass=mp7&essay=e1&evil=<script>')
  assert.equal(info.href, '/chinese/composition?w=passages&pass=mp7&essay=e1')
  const bad = describeSource('/chinese/composition?w=passages&pass=<script>')
  assert.equal(bad.href, '/chinese/composition?w=passages')
})

test('未知站内路径不提供跳转', () => {
  const info = describeSource('/unknown/place')
  assert.equal(info.href, null)
  assert.equal(info.actionLabel, null)
})

test('自由文本与空来源不生成链接', () => {
  assert.equal(describeSource('我写的').href, null)
  assert.equal(describeSource('2024 新高考 I 卷范文').href, null)
  assert.equal(describeSource('').href, null)
})
