import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

function source(path: string): string {
  return readFileSync(path, 'utf8')
}

const words = source('src/views/english/WordsView.vue')
const practice = source('src/views/english/PracticeView.vue')
const writing = source('src/views/english/WritingView.vue')

test('WordsView summaries never mark failed or unsynced attempts as recorded', () => {
  assert.match(words, /attemptStats = reactive\(\{ success: 0, failed: 0, pending: 0 \}\)/)
  assert.match(words, /attemptStats\.failed \+= 1/)
  assert.match(words, /attemptStats\.success \+= 1/)
  assert.match(words, /attemptStats\.pending \+= 1/)
  assert.match(words, /均未同步，未记录复习安排/)
  assert.match(words, /次失败未记录/)
  assert.match(words, /还有 \$\{pending\} 次作答正在同步/)
  assert.ok(!words.includes('已记录，复习安排以服务端为准'))
  assert.ok(!words.includes('已记录 · ${stateLabel}'))
})

test('WordsView keeps auth failures visible with an explicit login action and no retry', () => {
  assert.match(words, /attemptNeedLogin\.value = isSessionExpired\(err\)/)
  assert.match(words, /v-if="attemptNeedLogin"[\s\S]{0,200}@click="loginAgain"/)
  assert.match(words, /复习状态同步失败（\{\{ attemptStats\.failed \}\} 次）/)
  assert.ok(!/submitWordAttempt[\s\S]{0,300}retry/i.test(words))
})

test('English load failures gate login only on expired sessions in their own request scope', () => {
  assert.match(practice, /const needLogin = ref\(false\)/)
  assert.match(practice, /if \(alive && sequence === setSequence\) \{[\s\S]{0,200}isSessionExpired\(error\)/)
  assert.match(practice, /v-if="needLogin"[\s\S]{0,200}@click="loginAgain"/)

  assert.match(writing, /needLogin: false/)
  assert.match(writing, /worksNeedLogin/)
  assert.match(writing, /isSessionExpired\(err\)/)
  assert.match(writing, /v-if="worksNeedLogin"[\s\S]{0,200}@click="loginAgain"/)
  assert.match(writing, /v-if="workspace\.needLogin"[\s\S]{0,200}@click="loginAgain"/)
  assert.ok(!writing.includes('isAuthError'))
})
