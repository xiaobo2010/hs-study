import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'

function locate(rel: string): string {
  for (const start of [process.cwd(), __dirname]) {
    let dir = start
    for (let i = 0; i < 10; i++) {
      const candidate = path.join(dir, rel)
      if (fs.existsSync(candidate)) return candidate
      const parent = path.dirname(dir)
      if (parent === dir) break
      dir = parent
    }
  }
  throw new Error(`找不到源文件：${rel}`)
}

function read(rel: string): string {
  return fs.readFileSync(locate(rel), 'utf8')
}

test('会话历史失败/加载中不得被空白欢迎页盖住，且列表与详情各有重试入口', () => {
  const panel = read('src/components/coach/CoachPanel.vue')
  const errorBranch = panel.indexOf('v-if="isEmpty && historyNoticeText"')
  const welcomeBranch = panel.indexOf('v-else-if="isEmpty"')
  assert.ok(errorBranch >= 0, '空态区要有历史失败分支')
  assert.ok(welcomeBranch > errorBranch, '欢迎页只能在失败分支之外出现')
  assert.ok(panel.includes('store.retrySessions()'), '列表失败要能重试')
  assert.ok(panel.includes('store.retryHydrate(targetId)'), '详情失败要能重试')
  assert.ok(panel.includes('正在加载会话…'), '加载中要有真实加载态')
  assert.ok(panel.includes('正在重新加载会话记录…'), '重试在途保留提示，不退回假空态')
})

test('详情失败保留消息区并就近提示重试，请求中禁重复操作', () => {
  const panel = read('src/components/coach/CoachPanel.vue')
  assert.ok(panel.includes('historyNoticeText && !isEmpty'), '详情失败且有预览时保留消息区并提示')
  assert.ok(panel.includes(':disabled="historyRetrying || historyLoading"'), '重试请求中禁用按钮')
  assert.ok(/if \(historyRetrying\.value \|\| loadingHistory\.value \|\| store\.sessionsLoading\) return/.test(panel), '重试入口有在途去重守卫')
})

test('身份落地后重拉历史与档案，换号重置不留假空态', () => {
  const panel = read('src/components/coach/CoachPanel.vue')
  const view = read('src/views/ProfileView.vue')
  assert.ok(panel.includes("watch(() => auth.user?.id ?? null"), '历史面板监听身份变化')
  assert.ok(panel.includes('void loadHistory()'), '身份落地重拉历史')
  assert.ok(view.includes("watch(() => auth.user?.id ?? null"), '档案页监听身份变化')
  assert.ok(view.includes('loadProfile()'), '身份落地重拉档案')
})

test('备份归属文案区分三种身份，跨账号/未知归属导入必须显式确认', () => {
  const panel = read('src/components/coach/CoachPanel.vue')
  assert.ok(panel.includes('本账号本机备份'), '当前账号备份文案')
  assert.ok(panel.includes('其他账号本机备份'), '其他账号备份文案')
  assert.ok(panel.includes('归属未知旧备份'), '归属未知备份文案')
  assert.ok(panel.includes('确认导入'), '跨账号导入要有确认步')
  assert.ok(panel.includes('importNeedsConfirm.value'), '仅非当前账号归属才要求确认')
  assert.ok(panel.includes('不会自动同步'), '不得暗示备份更新会自动同步')
  assert.ok(panel.includes('requestImport'), '导入必须走显式点击')
})

test('档案保存在未加载/加载中禁用，save 函数同样守卫', () => {
  const view = read('src/views/ProfileView.vue')
  assert.ok(view.includes('!userStore.profileLoaded || userStore.loadingProfile'), '保存禁用条件包含加载态')
  const guard = /if \(saving\.value \|\| avatarBusy\.value \|\| profileError\.value \|\| !userStore\.profileLoaded \|\| userStore\.loadingProfile\) return/
  assert.ok(guard.test(view), 'save 函数要有同款守卫')
})
