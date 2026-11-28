import assert from 'node:assert/strict'
import test from 'node:test'
import {
  accountPlanBadgeClass,
  accountPlanLabel,
  accountPlanTagline,
  afLimitText,
  formatBytes,
  formatDate,
  planMemoryText,
  planModelText,
  planRows,
  planStepCount,
  planToneOf,
  usageBarWidth,
  usageFillClass,
  usageLevel,
  usageLevelText,
  usageValueClass,
} from '../../src/views/account/plan'

test('档位文案：free→Basic、premium→Plus、ultra→Pro，未知键（含残留 pro）回退 Basic', () => {
  assert.equal(accountPlanLabel('free'), 'Basic')
  assert.equal(accountPlanLabel('premium'), 'Plus')
  assert.equal(accountPlanLabel('ultra'), 'Pro')
  assert.equal(accountPlanLabel('pro'), 'Basic')
  assert.equal(accountPlanLabel('owner'), 'owner')
  assert.equal(accountPlanLabel('something'), 'Basic')
})

test('档位主题：basic 白色中性、plus/ultra 橙色主题，数据键仅认 ultra', () => {
  assert.equal(planToneOf('free'), 'basic')
  assert.equal(planToneOf('premium'), 'plus')
  assert.equal(planToneOf('ultra'), 'pro')
  assert.equal(planToneOf('pro'), 'basic')
  assert.equal(planToneOf('owner'), 'owner')
  assert.match(accountPlanBadgeClass('free'), /text-ink-soft/)
  assert.match(accountPlanBadgeClass('premium'), /var\(--plan-wash\)/)
  assert.match(accountPlanBadgeClass('ultra'), /var\(--plan-wash\)/)
  assert.match(accountPlanBadgeClass('owner'), /bg-ink/)
})

test('套餐描述：Basic 快速开始、Plus 良好进阶、Pro 卷王必备，未知键不乱给文案', () => {
  assert.equal(accountPlanTagline('free'), '快速开始')
  assert.equal(accountPlanTagline('premium'), '良好进阶')
  assert.equal(accountPlanTagline('ultra'), '卷王必备')
  assert.equal(accountPlanTagline('owner'), '')
  assert.equal(accountPlanTagline('pro'), '')
})

test('台阶数：Basic 1 级、Plus 2 级、Pro 3 级', () => {
  assert.equal(planStepCount('free'), 1)
  assert.equal(planStepCount('premium'), 2)
  assert.equal(planStepCount('ultra'), 3)
})

test('用量分级：80% 警戒、95% 危急、用尽与超限各自区分', () => {
  assert.equal(usageLevel(50, 100), 'ok')
  assert.equal(usageLevel(79, 100), 'ok')
  assert.equal(usageLevel(80, 100), 'warn')
  assert.equal(usageLevel(94, 100), 'warn')
  assert.equal(usageLevel(95, 100), 'critical')
  assert.equal(usageLevel(99, 100), 'critical')
  assert.equal(usageLevel(100, 100), 'exhausted')
  assert.equal(usageLevel(120, 100), 'over')
})

test('0 额度是有限零而非不限量：0/0 已用尽、有用量即超限，仅显式不限或 owner 才是 unlimited', () => {
  assert.equal(usageLevel(5, 0), 'over')
  assert.equal(usageLevel(0, 0), 'exhausted')
  assert.equal(usageLevelText(usageLevel(0, 0)), '已用尽')
  assert.equal(usageLevel(3245, 0, true), 'unlimited')
  assert.equal(usageLevel(5, null), 'unlimited')
  assert.equal(usageLevel(5, undefined), 'unlimited')
  assert.equal(afLimitText(0), '0')
  assert.equal(afLimitText(0, true), '不限')
  assert.equal(afLimitText(500), '500')
})

test('进度条宽度与语义文本：越界封顶、超限量化、状态各有文案', () => {
  assert.equal(usageBarWidth(80, 100), 80)
  assert.equal(usageBarWidth(120, 100), 100)
  assert.equal(usageBarWidth(5, 0), 0)
  assert.equal(usageBarWidth(5, null), 0)
  assert.equal(usageLevelText('ok'), '用量正常')
  assert.equal(usageLevelText('warn'), '接近上限')
  assert.equal(usageLevelText('critical'), '即将用尽')
  assert.equal(usageLevelText('exhausted'), '已用尽')
  assert.equal(usageLevelText('unlimited'), '不限')
  assert.equal(usageLevelText('over', 120, 100), '已超出上限 20')
  assert.equal(usageLevelText('over', 25, 10, (n) => `${n} 条`), '已超出上限 15 条')
})

test('状态配色：警戒/危急/超限各有独立类名', () => {
  assert.equal(usageValueClass('warn'), 'font-medium text-warn')
  assert.equal(usageValueClass('critical'), 'font-medium text-danger')
  assert.equal(usageValueClass('over'), 'font-medium text-danger')
  assert.equal(usageValueClass('ok'), 'text-ink-soft')
  assert.equal(usageFillClass('ok'), 'bg-brand')
  assert.equal(usageFillClass('warn'), 'bg-warn')
  assert.equal(usageFillClass('exhausted'), 'bg-danger')
})

test('记忆额度文案：缺失—、显式 null 不限、数值带条数', () => {
  assert.equal(planMemoryText(undefined), '—')
  assert.equal(planMemoryText(null), '不限')
  assert.equal(planMemoryText(200), '200 条')
  assert.equal(planMemoryText(5000), '5000 条')
  assert.equal(planMemoryText(10000), '10000 条')
})

test('可用模型文案跟随后端门控，空门控不虚报', () => {
  assert.equal(planModelText({ key: 'free', models: ['gpt-4o-mini'] }), '基础模型')
  assert.equal(planModelText({ key: 'premium', models: ['gpt-4o-mini', 'o4'] }), '更多高级模型')
  assert.equal(planModelText({ key: 'ultra', models: ['gpt-4o-mini', 'o4'] }), '全部高级模型')
  assert.equal(planModelText({ key: 'ultra', models: [] }), '暂未开放')
})

test('套餐权益行：数值来自接口事实，Pro 请求速率 ×5', () => {
  const rows = planRows({
    key: 'ultra',
    monthlyAf: 6000,
    dailyAf: 400,
    storageMb: 20480,
    maxUploadMb: 50,
    rateMultiplier: 5,
    models: ['gpt-4o-mini', 'o4'],
    memoryLimit: 10000,
  })
  const byLabel = Object.fromEntries(rows.map((row) => [row.label, row.value]))
  assert.equal(byLabel['每月 AF 额度'], '6000')
  assert.equal(byLabel['每日 AF 额度'], '400')
  assert.equal(byLabel['记忆条目额度'], '10000 条')
  assert.equal(byLabel['存储空间'], '20.0 GB')
  assert.equal(byLabel['单文件上传上限'], '50 MB')
  assert.equal(byLabel['请求速率'], '×5')
  assert.equal(byLabel['可用模型'], '全部高级模型')
})

test('套餐权益行：Basic 的 0 日额度显示 0 而非不限，缺失数据显示 —', () => {
  const rows = planRows({
    key: 'free',
    monthlyAf: 500,
    dailyAf: 0,
    storageMb: 1024,
    maxUploadMb: 10,
    rateMultiplier: 1,
    models: ['gpt-4o-mini'],
    memoryLimit: 200,
  })
  const byLabel = Object.fromEntries(rows.map((row) => [row.label, row.value]))
  assert.equal(byLabel['每日 AF 额度'], '0')
  assert.equal(byLabel['记忆条目额度'], '200 条')
  const dashed = planRows(null)
  assert.equal(dashed.length, 7)
  assert.ok(dashed.every((row) => row.value === '—'))
})

test('owner 行为：0 额度按不限显示', () => {
  const rows = planRows({
    key: 'owner',
    monthlyAf: 20000,
    dailyAf: 0,
    storageMb: 51200,
    maxUploadMb: 100,
    rateMultiplier: 0,
    models: [],
    memoryLimit: null,
  })
  const byLabel = Object.fromEntries(rows.map((row) => [row.label, row.value]))
  assert.equal(byLabel['每日 AF 额度'], '不限')
  assert.equal(byLabel['记忆条目额度'], '不限')
  assert.equal(byLabel['请求速率'], '不限速')
})

test('格式化工具：字节与日期', () => {
  assert.equal(formatBytes(0), '0 MB')
  assert.equal(formatBytes(50 * 1024 * 1024), '50.0 MB')
  assert.equal(formatBytes(150 * 1024 * 1024), '150 MB')
  assert.equal(formatBytes(20480 * 1024 * 1024), '20.0 GB')
  assert.equal(formatDate('2026-12-01T12:00:00'), '2026-12-01')
  assert.equal(formatDate(null), '')
})
