export type PlanKey = 'free' | 'premium' | 'ultra' | 'owner'

export type AdminRole = 'owner' | 'student'

export type AdminPlanSource = 'group' | 'redeem_code' | 'manual'

export type AdminContentItemType = 'variant' | 'material'

export type AdminContentStatus = 'pending' | 'verified' | 'failed'

export interface CursorPage<T> {
  items: T[]
  nextCursor: string | null
}

export interface AdminUserQuota {
  period: string
  used: number
  limit: number
}

export interface AdminUser {
  id: number
  authentikUid: string | null
  username: string
  email: string | null
  groupPlan: PlanKey
  effectivePlan: PlanKey
  role: AdminRole
  lastLoginAt: string | null
  createdAt: string | null
  quota: AdminUserQuota
}

export interface RedeemGrants {
  af?: number
  plan?: PlanKey
  planDays?: number
}

export interface AdminRedemption {
  codeHint: string | null
  granted: RedeemGrants
  createdAt: string | null
}

export interface AdminUserGrant {
  plan: PlanKey
  expiresAt: string | null
  source: AdminPlanSource
}

export interface AdminUserFuel {
  period: string
  used: number
  limit: number
  plan: PlanKey
  source: string
  unlimited?: boolean
  daily?: { period: string; used: number; limit: number }
}

export interface AdminUserDetail extends AdminUser {
  fuel: AdminUserFuel
  storage: { usedBytes: number; limitBytes: number }
  usage: { period: string; calls: number; units: number }
  apiKeyCount: number
  grants: AdminUserGrant[]
  redemptions: AdminRedemption[]
}

export interface AdminRedeemCode {
  id: number
  codeHint: string
  grants: RedeemGrants
  maxUses: number
  usedCount: number
  enabled: boolean
  expiresAt: string | null
  note?: string
  createdAt: string
  createdBy: number
}

export interface AdminUsageEndpointRow {
  endpoint: string
  calls: number
  units: number
}

export interface AdminUsageUserRow {
  userId: number
  username: string
  calls: number
  units: number
}

export interface AdminUsageSummary {
  period: string
  totals: { calls: number; units: number }
  byEndpoint: AdminUsageEndpointRow[]
  topUsers: AdminUsageUserRow[]
}

export interface AdminVariantItem {
  id: number
  itemType: 'variant'
  subject: string
  kind: string
  sourceType: string
  difficulty?: number | null
  stem: Record<string, unknown>
  answer?: Record<string, unknown> | null
  explanation?: Record<string, unknown> | null
  knowledgePointIds: number[]
  createdBy?: number | null
}

export interface AdminMaterialItem {
  id: number
  itemType: 'material'
  userId: number
  kind: string
  title: string
  content: string
  themes: string[]
  angles: string[]
  source: string
  note?: string | null
  createdAt?: string | null
}

export type AdminContentItem = AdminVariantItem | AdminMaterialItem

export interface SessionUser {
  id: number
  username: string
  name: string
  email?: string
  role: AdminRole
  groups: string[]
}
