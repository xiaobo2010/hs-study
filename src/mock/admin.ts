import { ApiError, delay } from '@/api/client'
import type {
  AdminContentItem,
  AdminContentItemType,
  AdminMaterialItem,
  AdminRedeemCode,
  AdminRedemption,
  AdminUsageEndpointRow,
  AdminUsageSummary,
  AdminUsageUserRow,
  AdminUser,
  AdminUserDetail,
  AdminUserGrant,
  AdminRole,
  CursorPage,
  PlanKey,
  RedeemGrants,
  SessionUser,
} from '@/types/admin'
import type {
  AdminUsersQuery,
  CreateRedeemCodeInput,
  PendingContentQuery,
  RedeemCodesQuery,
  UpdateRedeemCodeInput,
} from '@/api/admin'

const DAY_MS = 86400000
const HOUR_MS = 3600000
const DEFAULT_LIMIT = 20
const MAX_LIMIT = 100
const CODE_ALPHABET = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567'

function daysAgo(days: number): string {
  return new Date(Date.now() - days * DAY_MS).toISOString()
}

function hoursAgo(hours: number): string {
  return new Date(Date.now() - hours * HOUR_MS).toISOString()
}

function daysFromNow(days: number): string {
  return new Date(Date.now() + days * DAY_MS).toISOString()
}

function currentPeriod(): string {
  const now = new Date()
  return `${now.getFullYear()}${String(now.getMonth() + 1).padStart(2, '0')}`
}

function previousPeriod(): string {
  const d = new Date()
  d.setMonth(d.getMonth() - 1)
  return `${d.getFullYear()}${String(d.getMonth() + 1).padStart(2, '0')}`
}

function defaultMonthlyLimit(plan: PlanKey): number {
  if (plan === 'ultra') return 6000
  if (plan === 'premium') return 3000
  if (plan === 'owner') return 20000
  return 500
}

function defaultDailyLimit(plan: PlanKey): number | undefined {
  if (plan === 'ultra') return 400
  if (plan === 'premium') return 200
  if (plan === 'owner') return undefined
  return 50
}

interface MockUserRecord {
  id: number
  authentikUid: string
  username: string
  email: string
  groupPlan: PlanKey
  effectivePlan: PlanKey
  role: AdminRole
  createdAt: string
  lastLoginAt: string | null
  quota: { period: string; used: number; limit: number }
  dailyQuota?: { period: string; used: number; limit: number }
  apiKeyCount: number
  grants: AdminUserGrant[]
  redemptions: AdminRedemption[]
}

interface MockUsageRecord {
  userId: number
  endpoint: string
  period: string
  calls: number
  units: number
}

const users: MockUserRecord[] = [
  {
    id: 1,
    authentikUid: 'xiaobo',
    username: 'xiaobo',
    email: 'xiaobo@stairs.local',
    groupPlan: 'owner',
    effectivePlan: 'owner',
    role: 'owner',
    createdAt: daysAgo(300),
    lastLoginAt: hoursAgo(2),
    quota: { period: currentPeriod(), used: 18342, limit: 20000 },
    dailyQuota: { period: currentPeriod(), used: 640, limit: 2000 },
    apiKeyCount: 3,
    grants: [],
    redemptions: [],
  },
  {
    id: 2,
    authentikUid: 'chenjia',
    username: 'chenjia',
    email: 'chenjia@example.com',
    groupPlan: 'free',
    effectivePlan: 'free',
    role: 'student',
    createdAt: daysAgo(90),
    lastLoginAt: daysAgo(1),
    quota: { period: currentPeriod(), used: 437, limit: 500 },
    dailyQuota: { period: currentPeriod(), used: 38, limit: 50 },
    apiKeyCount: 1,
    grants: [],
    redemptions: [],
  },
  {
    id: 3,
    authentikUid: 'liyang',
    username: 'liyang',
    email: 'liyang@example.com',
    groupPlan: 'free',
    effectivePlan: 'free',
    role: 'student',
    createdAt: daysAgo(60),
    lastLoginAt: hoursAgo(5),
    quota: { period: currentPeriod(), used: 452, limit: 500 },
    dailyQuota: { period: currentPeriod(), used: 46, limit: 50 },
    apiKeyCount: 0,
    grants: [],
    redemptions: [],
  },
  {
    id: 4,
    authentikUid: 'wangmohan',
    username: 'wangmohan',
    email: 'wangmohan@example.com',
    groupPlan: 'free',
    effectivePlan: 'premium',
    role: 'student',
    createdAt: daysAgo(45),
    lastLoginAt: daysAgo(3),
    quota: { period: currentPeriod(), used: 1284, limit: 3000 },
    dailyQuota: { period: currentPeriod(), used: 88, limit: 200 },
    apiKeyCount: 2,
    grants: [{ plan: 'premium', expiresAt: daysFromNow(12), source: 'redeem_code' }],
    redemptions: [
      {
        codeHint: 'STAIRS-XXXXXXXX…7q',
        granted: { plan: 'premium', planDays: 30 },
        createdAt: daysAgo(18),
      },
    ],
  },
  {
    id: 5,
    authentikUid: 'zhaoqiyue',
    username: 'zhaoqiyue',
    email: 'zhaoqiyue@example.com',
    groupPlan: 'free',
    effectivePlan: 'free',
    role: 'student',
    createdAt: daysAgo(30),
    lastLoginAt: daysAgo(6),
    quota: { period: currentPeriod(), used: 78, limit: 500 },
    dailyQuota: { period: currentPeriod(), used: 12, limit: 50 },
    apiKeyCount: 0,
    grants: [],
    redemptions: [],
  },
  {
    id: 6,
    authentikUid: 'sunyutong',
    username: 'sunyutong',
    email: 'sunyutong@example.com',
    groupPlan: 'free',
    effectivePlan: 'premium',
    role: 'student',
    createdAt: daysAgo(28),
    lastLoginAt: daysAgo(2),
    quota: { period: currentPeriod(), used: 421, limit: 3000 },
    dailyQuota: { period: currentPeriod(), used: 30, limit: 200 },
    apiKeyCount: 1,
    grants: [{ plan: 'premium', expiresAt: null, source: 'manual' }],
    redemptions: [],
  },
  {
    id: 7,
    authentikUid: 'liruoxi',
    username: 'liruoxi',
    email: 'liruoxi@example.com',
    groupPlan: 'free',
    effectivePlan: 'free',
    role: 'student',
    createdAt: daysAgo(21),
    lastLoginAt: daysAgo(4),
    quota: { period: currentPeriod(), used: 203, limit: 500 },
    dailyQuota: { period: currentPeriod(), used: 21, limit: 50 },
    apiKeyCount: 0,
    grants: [],
    redemptions: [],
  },
  {
    id: 8,
    authentikUid: 'zhouhaoran',
    username: 'zhouhaoran',
    email: 'zhouhaoran@example.com',
    groupPlan: 'free',
    effectivePlan: 'free',
    role: 'student',
    createdAt: daysAgo(14),
    lastLoginAt: null,
    quota: { period: currentPeriod(), used: 0, limit: 500 },
    dailyQuota: { period: currentPeriod(), used: 0, limit: 50 },
    apiKeyCount: 0,
    grants: [],
    redemptions: [],
  },
  {
    id: 9,
    authentikUid: 'xujiaming',
    username: 'xujiaming',
    email: 'xujiaming@example.com',
    groupPlan: 'free',
    effectivePlan: 'ultra',
    role: 'student',
    createdAt: daysAgo(7),
    lastLoginAt: hoursAgo(8),
    quota: { period: currentPeriod(), used: 4380, limit: 6000 },
    dailyQuota: { period: currentPeriod(), used: 330, limit: 400 },
    apiKeyCount: 1,
    grants: [{ plan: 'ultra', expiresAt: null, source: 'manual' }],
    redemptions: [],
  },
]

const usageRecords: MockUsageRecord[] = [
  { userId: 1, endpoint: '/ai/chat/completions', period: currentPeriod(), calls: 412, units: 10000 },
  { userId: 1, endpoint: '/assets/{id}/ocr', period: currentPeriod(), calls: 88, units: 176 },
  { userId: 1, endpoint: '/math/diagnose', period: currentPeriod(), calls: 61, units: 8166 },
  { userId: 2, endpoint: '/ai/chat/completions', period: currentPeriod(), calls: 62, units: 210 },
  { userId: 2, endpoint: '/assets/{id}/ocr', period: currentPeriod(), calls: 15, units: 30 },
  { userId: 2, endpoint: '/math/diagnose', period: currentPeriod(), calls: 40, units: 197 },
  { userId: 3, endpoint: '/ai/chat/completions', period: currentPeriod(), calls: 98, units: 336 },
  { userId: 3, endpoint: '/assets/{id}/ocr', period: currentPeriod(), calls: 23, units: 46 },
  { userId: 3, endpoint: '/math/diagnose', period: currentPeriod(), calls: 35, units: 70 },
  { userId: 4, endpoint: '/ai/chat/completions', period: currentPeriod(), calls: 240, units: 988 },
  { userId: 4, endpoint: '/assets/{id}/ocr', period: currentPeriod(), calls: 12, units: 24 },
  { userId: 4, endpoint: '/math/variants', period: currentPeriod(), calls: 26, units: 272 },
  { userId: 5, endpoint: '/ai/chat/completions', period: currentPeriod(), calls: 18, units: 48 },
  { userId: 5, endpoint: '/assets/{id}/ocr', period: currentPeriod(), calls: 6, units: 12 },
  { userId: 5, endpoint: '/math/diagnose', period: currentPeriod(), calls: 5, units: 18 },
  { userId: 6, endpoint: '/ai/chat/completions', period: currentPeriod(), calls: 90, units: 321 },
  { userId: 6, endpoint: '/assets/{id}/ocr', period: currentPeriod(), calls: 4, units: 8 },
  { userId: 6, endpoint: '/math/diagnose', period: currentPeriod(), calls: 12, units: 92 },
  { userId: 7, endpoint: '/ai/chat/completions', period: currentPeriod(), calls: 44, units: 131 },
  { userId: 7, endpoint: '/assets/{id}/ocr', period: currentPeriod(), calls: 9, units: 18 },
  { userId: 7, endpoint: '/math/diagnose', period: currentPeriod(), calls: 13, units: 54 },
  { userId: 9, endpoint: '/ai/chat/completions', period: currentPeriod(), calls: 510, units: 1874 },
  { userId: 9, endpoint: '/assets/{id}/ocr', period: currentPeriod(), calls: 30, units: 60 },
  { userId: 9, endpoint: '/math/diagnose', period: currentPeriod(), calls: 88, units: 830 },
  { userId: 2, endpoint: '/ai/chat/completions', period: previousPeriod(), calls: 55, units: 189 },
  { userId: 4, endpoint: '/ai/chat/completions', period: previousPeriod(), calls: 300, units: 1100 },
  { userId: 9, endpoint: '/ai/chat/completions', period: previousPeriod(), calls: 480, units: 1702 },
  { userId: 9, endpoint: '/assets/{id}/ocr', period: previousPeriod(), calls: 26, units: 52 },
]

let nextCodeId = 7

const codes: AdminRedeemCode[] = [
  {
    id: 1,
    codeHint: 'STAIRS-XXXXXXXX…k3',
    grants: { af: 200 },
    maxUses: 20,
    usedCount: 7,
    enabled: true,
    expiresAt: daysFromNow(30),
    note: '期中赞助批量码',
    createdAt: daysAgo(10),
    createdBy: 1,
  },
  {
    id: 2,
    codeHint: 'STAIRS-XXXXXXXX…7q',
    grants: { plan: 'premium', planDays: 30 },
    maxUses: 1,
    usedCount: 1,
    enabled: true,
    expiresAt: null,
    note: '单发赞助码',
    createdAt: daysAgo(18),
    createdBy: 1,
  },
  {
    id: 3,
    codeHint: 'STAIRS-XXXXXXXX…mw',
    grants: { af: 50, plan: 'premium', planDays: 7 },
    maxUses: 5,
    usedCount: 2,
    enabled: false,
    expiresAt: daysFromNow(45),
    note: '渠道测试，已停用',
    createdAt: daysAgo(12),
    createdBy: 1,
  },
  {
    id: 4,
    codeHint: 'STAIRS-XXXXXXXX…9d',
    grants: { af: 500 },
    maxUses: 1,
    usedCount: 0,
    enabled: true,
    expiresAt: daysAgo(2),
    note: '早期单发码，已过期',
    createdAt: daysAgo(20),
    createdBy: 1,
  },
  {
    id: 5,
    codeHint: 'STAIRS-XXXXXXXX…ax',
    grants: { af: 100 },
    maxUses: 50,
    usedCount: 12,
    enabled: true,
    expiresAt: null,
    note: '新生体验码',
    createdAt: daysAgo(5),
    createdBy: 1,
  },
  {
    id: 6,
    codeHint: 'STAIRS-XXXXXXXX…p9',
    grants: { plan: 'ultra', planDays: 30 },
    maxUses: 10,
    usedCount: 0,
    enabled: true,
    expiresAt: daysFromNow(60),
    note: '高阶体验码',
    createdAt: daysAgo(1),
    createdBy: 1,
  },
]

const variantItems: AdminContentItem[] = [
  {
    id: 2041,
    itemType: 'variant',
    subject: 'math',
    kind: 'exercise',
    sourceType: 'ai_generated',
    difficulty: 3,
    stem: { text: '已知等比数列 {a_n} 的前 n 项和为 S_n，且 S_3=7，S_6=63，求该数列的公比与通项公式…' },
    answer: { text: '公比 q=2，a_n = 1·2^(n-1)' },
    explanation: { text: '由 S_6-S_3=56=7q^3 得 q=2，再由 S_3=7 解出首项。' },
    knowledgePointIds: [1, 2],
    createdBy: null,
  },
  {
    id: 2042,
    itemType: 'variant',
    subject: 'math',
    kind: 'exercise',
    sourceType: 'ai_generated',
    difficulty: 3,
    stem: { text: '在 △ABC 中，角 A、B、C 的对边分别为 a、b、c，且满足 b²+c²-a²=√3·bc，求面积最大值…' },
    answer: { text: 'S_max = (√3/4)·b·c，当 b=c 时取得' },
    explanation: { text: '先由条件得 cos A = √3/2，即 A=30°，再用面积公式与基本不等式。' },
    knowledgePointIds: [3],
    createdBy: null,
  },
  {
    id: 2043,
    itemType: 'variant',
    subject: 'math',
    kind: 'exercise',
    sourceType: 'ai_generated',
    difficulty: 4,
    stem: { text: '已知椭圆 x²/4 + y²/3 = 1，过点 P(1,1) 的直线交椭圆于 A、B 两点，证明直线过定点…' },
    answer: null,
    explanation: { text: '设直线方程联立椭圆，利用韦达定理整理出定点坐标。' },
    knowledgePointIds: [4, 5],
    createdBy: null,
  },
]

const materialItems: AdminMaterialItem[] = [
  {
    id: 881,
    itemType: 'material',
    userId: 2,
    kind: 'essay',
    title: '屠呦呦与青蒿素（人物事例）',
    content: '素材正文涉及诺贝尔奖获奖细节与提取工艺时间线，出处校验待人工核验…',
    themes: ['坚持', '科学精神'],
    angles: ['人物事例'],
    source: 'model',
    note: null,
    createdAt: daysAgo(1),
  },
  {
    id: 882,
    itemType: 'material',
    userId: 3,
    kind: 'essay',
    title: '「为者常成，行者常至」出处核验',
    content: '名言标注出自《晏子春秋》，需核对内篇原文与字句差异…',
    themes: ['行动'],
    angles: ['名言'],
    source: 'model',
    note: null,
    createdAt: daysAgo(3),
  },
  {
    id: 883,
    itemType: 'material',
    userId: 5,
    kind: 'essay',
    title: '北斗三号组网数据（数据事实）',
    content: '素材含全球组网卫星数量与关键时间线，需核对官方发布口径…',
    themes: ['科技', '数据事实'],
    angles: ['数据事实'],
    source: 'model',
    note: null,
    createdAt: daysAgo(2),
  },
]

function normalizeLimit(limit?: number): number {
  if (limit === undefined) return DEFAULT_LIMIT
  return Math.min(Math.max(Math.trunc(limit), 1), MAX_LIMIT)
}

function parseCursor(cursor?: string): number {
  if (cursor === undefined) return 0
  if (!/^\d+$/.test(cursor)) throw new ApiError('invalid_cursor', '游标格式不正确', 422)
  return Number(cursor)
}

function paginate<T>(items: T[], cursor: string | undefined, limit: number): CursorPage<T> {
  const offset = parseCursor(cursor)
  const page = items.slice(offset, offset + limit)
  const nextOffset = offset + page.length
  return { items: page, nextCursor: nextOffset < items.length ? String(nextOffset) : null }
}

function findUser(id: number): MockUserRecord {
  const user = users.find((u) => u.id === id)
  if (user === undefined) throw new ApiError('not_found', '用户不存在', 404)
  return user
}

function toAdminUser(user: MockUserRecord): AdminUser {
  return {
    id: user.id,
    authentikUid: user.authentikUid,
    username: user.username,
    email: user.email,
    groupPlan: user.groupPlan,
    effectivePlan: user.effectivePlan,
    role: user.role,
    lastLoginAt: user.lastLoginAt,
    createdAt: user.createdAt,
    quota: { ...user.quota },
  }
}

function userUsage(userId: number, period: string): { calls: number; units: number } {
  return usageRecords.reduce<{ calls: number; units: number }>(
    (acc, row) => {
      if (row.userId === userId && row.period === period) {
        acc.calls += row.calls
        acc.units += row.units
      }
      return acc
    },
    { calls: 0, units: 0 },
  )
}

function randomSegment(): string {
  const bytes = new Uint8Array(8)
  crypto.getRandomValues(bytes)
  let out = ''
  for (let i = 0; i < 8; i += 1) out += CODE_ALPHABET[bytes[i] & 31]
  return out
}

export async function fetchMockSession(): Promise<SessionUser> {
  await delay(120)
  return {
    id: 1,
    username: 'xiaobo',
    name: '拾级管理员',
    email: 'xiaobo@stairs.local',
    role: 'owner',
    groups: ['admins', 'study-users'],
  }
}

export async function fetchMockAdminUsers(query: AdminUsersQuery = {}): Promise<CursorPage<AdminUser>> {
  await delay()
  const q = query.q?.trim().toLowerCase()
  const keyword = q === undefined || q === '' ? null : q
  const filtered =
    keyword === null
      ? users
      : users.filter(
          (u) =>
            u.username.toLowerCase().includes(keyword) ||
            u.authentikUid.toLowerCase().includes(keyword) ||
            (u.email ?? '').toLowerCase().includes(keyword),
        )
  return paginate(filtered.map(toAdminUser), query.cursor, normalizeLimit(query.limit))
}

export async function fetchMockAdminUser(id: number): Promise<AdminUserDetail> {
  await delay()
  const user = findUser(id)
  const usage = userUsage(id, currentPeriod())
  return {
    ...toAdminUser(user),
    fuel: {
      period: user.quota.period,
      used: user.quota.used,
      limit: user.quota.limit,
      plan: user.effectivePlan,
      source: user.grants.length > 0 ? 'grant' : 'plan',
      ...(user.dailyQuota ? { daily: { ...user.dailyQuota } } : {}),
    },
    storage: { usedBytes: 1024 * 1024 * 37, limitBytes: 1024 * 1024 * 200 },
    usage: { period: currentPeriod(), calls: usage.calls, units: usage.units },
    apiKeyCount: user.apiKeyCount,
    grants: user.grants.map((g) => ({ ...g })),
    redemptions: user.redemptions.map((r) => ({ ...r, granted: { ...r.granted } })),
  }
}

export async function updateMockAdminQuotaLimit(id: number, limit: number): Promise<void> {
  await delay()
  const user = findUser(id)
  if (!Number.isInteger(limit) || limit < 0) {
    throw new ApiError('validation_error', '额度必须是非负整数', 422)
  }
  user.quota = { ...user.quota, limit }
}

export async function resetMockAdminQuota(id: number): Promise<void> {
  await delay()
  const user = findUser(id)
  user.quota = { ...user.quota, used: 0 }
}

export async function updateMockAdminPlan(id: number, plan: PlanKey, expiresAt?: string): Promise<void> {
  await delay()
  const user = findUser(id)
  if (user.role === 'owner') {
    throw new ApiError('validation_error', 'owner 档位仅来自组织组，不支持手工调整', 422)
  }
  user.effectivePlan = plan
  user.grants = [
    ...user.grants.filter((g) => g.source !== 'manual'),
    { plan, expiresAt: expiresAt ?? null, source: 'manual' },
  ]
  user.quota = { ...user.quota, limit: defaultMonthlyLimit(plan) }
  const daily = defaultDailyLimit(plan)
  user.dailyQuota = daily === undefined ? undefined : { period: currentPeriod(), used: 0, limit: daily }
}

export async function fetchMockRedeemCodes(query: RedeemCodesQuery = {}): Promise<CursorPage<AdminRedeemCode>> {
  await delay()
  return paginate(
    codes.map((code) => ({ ...code, grants: { ...code.grants } })),
    query.cursor,
    normalizeLimit(query.limit),
  )
}

export async function createMockRedeemCode(
  input: CreateRedeemCodeInput,
): Promise<{ code: string; item: AdminRedeemCode }> {
  await delay()
  if (input.af === undefined && input.plan === undefined) {
    throw new ApiError('validation_error', '兑换码至少要携带一项授予（AF 或档位）', 422)
  }
  if (input.plan === 'owner') {
    throw new ApiError('validation_error', '兑换码不能授予 owner 档位', 422)
  }
  if (!Number.isInteger(input.maxUses) || input.maxUses < 1) {
    throw new ApiError('validation_error', 'maxUses 必须是正整数', 422)
  }
  if (input.af !== undefined && (!Number.isInteger(input.af) || input.af < 1)) {
    throw new ApiError('validation_error', 'af 必须是正整数', 422)
  }
  if (input.planDays !== undefined && (!Number.isInteger(input.planDays) || input.planDays < 1)) {
    throw new ApiError('validation_error', 'planDays 必须是正整数', 422)
  }
  if (input.expiresInDays !== undefined && (!Number.isInteger(input.expiresInDays) || input.expiresInDays < 1)) {
    throw new ApiError('validation_error', 'expiresInDays 必须是正整数', 422)
  }
  const code = `STAIRS-${randomSegment()}-${randomSegment()}`
  const grants: RedeemGrants = {}
  if (input.af !== undefined) grants.af = input.af
  if (input.plan !== undefined) grants.plan = input.plan
  if (input.planDays !== undefined) grants.planDays = input.planDays
  const item: AdminRedeemCode = {
    id: nextCodeId,
    codeHint: `${code.slice(0, 15)}…${code.slice(-2)}`,
    grants,
    maxUses: input.maxUses,
    usedCount: 0,
    enabled: true,
    expiresAt: input.expiresInDays !== undefined ? daysFromNow(input.expiresInDays) : null,
    createdAt: new Date().toISOString(),
    createdBy: 1,
  }
  if (input.note !== undefined) item.note = input.note
  nextCodeId += 1
  codes.unshift(item)
  return { code, item: { ...item, grants: { ...item.grants } } }
}

export async function updateMockRedeemCode(id: number, input: UpdateRedeemCodeInput): Promise<void> {
  await delay()
  const code = codes.find((it) => it.id === id)
  if (code === undefined) throw new ApiError('not_found', '兑换码不存在', 404)
  if (input.enabled !== undefined) code.enabled = input.enabled
  if (input.note !== undefined) code.note = input.note
}

export async function fetchMockAdminUsage(period: string): Promise<AdminUsageSummary> {
  await delay()
  const rows = usageRecords.filter((row) => row.period === period)
  const byEndpointMap = new Map<string, AdminUsageEndpointRow>()
  const byUserMap = new Map<number, AdminUsageUserRow>()
  let totalCalls = 0
  let totalUnits = 0
  for (const row of rows) {
    totalCalls += row.calls
    totalUnits += row.units
    const endpointRow = byEndpointMap.get(row.endpoint)
    if (endpointRow === undefined) {
      byEndpointMap.set(row.endpoint, { endpoint: row.endpoint, calls: row.calls, units: row.units })
    } else {
      endpointRow.calls += row.calls
      endpointRow.units += row.units
    }
    const user = users.find((u) => u.id === row.userId)
    const username = user === undefined ? `user-${row.userId}` : user.username
    const userRow = byUserMap.get(row.userId)
    if (userRow === undefined) {
      byUserMap.set(row.userId, { userId: row.userId, username, calls: row.calls, units: row.units })
    } else {
      userRow.calls += row.calls
      userRow.units += row.units
    }
  }
  return {
    period,
    totals: { calls: totalCalls, units: totalUnits },
    byEndpoint: [...byEndpointMap.values()].sort((a, b) => b.units - a.units),
    topUsers: [...byUserMap.values()].sort((a, b) => b.units - a.units).slice(0, 5),
  }
}

export async function fetchMockPendingContent(query: PendingContentQuery = {}): Promise<CursorPage<AdminContentItem>> {
  await delay()
  const itemType: AdminContentItemType = query.itemType ?? 'variant'
  const source = itemType === 'material' ? materialItems : variantItems
  const filtered = source.filter((item) => {
    if (query.subject !== undefined && item.itemType === 'variant' && item.subject !== query.subject) return false
    if (query.kind !== undefined && item.kind !== query.kind) return false
    return true
  })
  return paginate(filtered.map((item) => ({ ...item })), query.cursor, DEFAULT_LIMIT)
}

export async function verifyMockAdminContent(
  itemType: AdminContentItemType,
  itemId: number,
  status: 'verified' | 'failed',
  note?: string,
): Promise<void> {
  await delay()
  if (status !== 'verified' && status !== 'failed') {
    throw new ApiError('invalid_status', 'status 只能是 verified 或 failed', 422)
  }
  if (itemType === 'material') {
    const index = materialItems.findIndex((it) => it.id === itemId)
    if (index === -1) throw new ApiError('not_found', '内容项不存在', 404)
    const item = materialItems[index]
    materialItems.splice(index, 1)
    if (note !== undefined) item.note = note
    return
  }
  const index = variantItems.findIndex((it) => it.id === itemId)
  if (index === -1) throw new ApiError('not_found', '内容项不存在', 404)
  variantItems.splice(index, 1)
}
