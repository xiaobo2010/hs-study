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

test('复盘历史只认 wenshu:recap: 前缀，不混入其他写作情境', () => {
  const panel = read('src/components/coach/CoachPanel.vue')
  assert.ok(panel.includes("startsWith('wenshu:recap:')"), '筛选只认 wenshu:recap: 前缀')
  assert.ok(panel.includes('store.conversations.filter((item) => isRecapSource(item.context?.source))'), '历史列表按会话来源过滤')
  assert.ok(panel.includes("props.variant === 'embed' && isRecapSource(props.context?.source)"), '仅写作复盘嵌入面板启用历史侧栏')
  assert.ok(!panel.includes('isWenshuReviewSource'), '不得用含 rewrite/langup/flow 的宽口径筛历史')
})

test('桌面左侧复盘历史默认收起，移动端走浮层并可关闭', () => {
  const panel = read('src/components/coach/CoachPanel.vue')
  assert.ok(panel.includes('historyCollapsed = ref(true)'), '桌面历史默认收起')
  assert.ok(panel.includes('aria-label="展开历史复盘侧栏"'), '收起态有展开入口')
  assert.ok(panel.includes('aria-label="收起历史复盘侧栏"'), '展开态有收起入口')
  assert.ok(panel.includes('role="dialog"') && panel.includes('aria-modal="true"'), '移动端浮层是对话框语义')
  assert.ok(panel.includes('aria-label="关闭历史复盘"'), '移动端浮层可关闭')
  assert.ok(panel.includes(':aria-expanded="historyOpen"'), '移动端入口暴露展开状态')
  assert.ok(panel.includes("e.key === 'Escape'"), 'Esc 可关闭浮层')
})

test('历史侧栏参与文档流，不遮挡空态与消息内容', () => {
  const panel = read('src/components/coach/CoachPanel.vue')
  const aside = panel.match(/<aside[\s\S]*?>/)?.[0] ?? ''
  assert.ok(aside.includes('md:flex') && aside.includes('shrink-0'), '桌面侧栏与内容并排布局')
  assert.ok(!aside.includes('absolute'), '侧栏不是覆盖层，不盖内容')
  assert.ok(panel.includes('class="relative min-h-0 flex-1 overflow-hidden"'), '空态/消息区独占剩余宽度')
  assert.ok(!panel.includes('md:ml-[236px]') && !panel.includes('md:pl-[236px]') && !panel.includes('md:ml-8'), '内容不做侧栏让位补丁')
})

test('历史复盘会话只读：提示清楚并一键返回当前复盘', () => {
  const panel = read('src/components/coach/CoachPanel.vue')
  assert.ok(panel.includes('const isOldRecapSession = computed('), '有旧会话（与当前 props.context 不匹配）判定')
  assert.ok(panel.includes('（只读）'), '只读提示文案')
  assert.ok(panel.includes('backToCurrentRecap'), '有返回当前复盘入口')
  assert.ok(panel.includes('await store.prepareConversation(props.context!)'), '返回按钮用 prepareConversation 回到 props.context 并恢复当前复盘')
  assert.ok(/if \(isOldRecapSession\.value\) return 'disabled'/.test(panel), '旧会话禁用 ChatInput')
  assert.ok(panel.includes(':status="inputStatus"'), 'ChatInput 挂在统一输入状态上')
  assert.ok(panel.includes('historyLoading'), '加载中不误报只读提示')
})

test('旧会话下发送、重试、快捷填入都有守卫，不用当前草稿污染历史', () => {
  const panel = read('src/components/coach/CoachPanel.vue')
  const doSend = panel.slice(panel.indexOf('async function doSend()'), panel.indexOf('function useStarter'))
  const onRetry = panel.slice(panel.indexOf('async function onRetry('), panel.indexOf('async function newConversation'))
  const useStarter = panel.slice(panel.indexOf('function useStarter('), panel.indexOf('const onDictateTranscript'))
  assert.ok(doSend.includes('blockOldRecap()'), 'doSend 拦截错配上下文')
  assert.ok(onRetry.includes('blockOldRecap()'), 'onRetry 拦截错配上下文，避免用当前配置重跑历史')
  assert.ok(useStarter.includes('isOldRecapSession.value'), '旧会话不接收快捷填入')
  assert.ok(panel.includes('store.retry(messageId)'), '当前会话的重试能力保留')
})

test('旧会话展示与草稿按会话隔离，不复用当前复盘页草稿', () => {
  const panel = read('src/components/coach/CoachPanel.vue')
  const drafts = read('src/components/coach/drafts.ts')
  assert.ok(/Map<string \| null, CoachDraft>/.test(drafts), '草稿按会话维度建档')
  assert.ok(drafts.includes('cache.get(conversationId)'), '读写都按 conversationId 取槽位')
  assert.ok(panel.includes('coachDraft(store, store.activeId)'), '输入框绑定 active 会话自己的草稿')
  assert.ok(panel.includes('const draft = computed({'), '草稿走会话绑定的 computed，不是共享 ref')
})

test('重试清理上一次工具事件和分析状态，避免旧状态混进新尝试', () => {
  const store = read('src/stores/coach.ts')
  const retry = store.slice(store.indexOf('async retry(messageId: string)'), store.indexOf('abortStream(conversationId: string)'))
  assert.equal((retry.match(/delete message\.toolEvents/g) ?? []).length, 2, 'mock 与服务端重试都清除工具记录')
  assert.equal((retry.match(/delete message\.progressPhase/g) ?? []).length, 2, 'mock 与服务端重试都清除分析状态')
})

test('选择历史会话直接走 store.selectConversation，详情由 store 水合', () => {
  const panel = read('src/components/coach/CoachPanel.vue')
  const storeSrc = read('src/stores/coach.ts')
  const select = panel.slice(panel.indexOf('function selectRecapConversation('), panel.indexOf('async function backToCurrentRecap'))
  assert.ok(select.includes('store.selectConversation(id)'), '选择历史会话交给 store')
  const storeSelect = storeSrc.slice(storeSrc.indexOf('selectConversation(id: string)'), storeSrc.indexOf('openDrawer('))
  assert.ok(storeSelect.includes('this.hydrateConversation(id)'), 'store 选中后自动水合会话详情')
})

test('历史会话列表请求完整上限，复盘首帧不创建 pending 孤儿会话', () => {
  const store = read('src/stores/coach.ts')
  const recap = read('src/views/chinese/WenshuRecap.vue')
  assert.ok(store.includes('fetchCoachSessions({ limit: 100 })'), '历史会话不应只取默认 20 条')
  assert.ok(recap.includes('v-if="sessionKey"'), '稳定复盘 key 就绪前不挂载 CoachPanel')
  assert.ok(recap.includes('source: `wenshu:recap:${sessionKey.value || \'pending\'}`'), '复盘上下文仍保留来源语义')
})
