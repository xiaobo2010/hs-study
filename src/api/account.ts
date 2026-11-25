import { requestJson } from './client'
import { useMock } from '@/lib/mode'
import type { AdminUserFuel, PlanKey } from '@/types/admin'

// backend/app/routers/account.py
// GET /api/v1/account/plans  → { plans: PlanView[] }
// GET /api/v1/me/storage     → StorageUsage
// backend/app/routers/ai.py + app/ai/quota.py:180-194
// GET /api/v1/ai/quota       → { fuel: AdminUserFuel }
export interface PlanView {
  key: PlanKey
  monthlyAf: number
  dailyAf: number
  storageMb: number
  maxUploadMb: number
  rateMultiplier: number
  models: string[]
  memoryLimit: number | null
}

export interface StorageUsage {
  plan: PlanKey
  usedBytes: number
  limitBytes: number
  maxUploadMb: number
  assets: { count: number; bytes: number }
  texts: { bytes: number }
}

export type FuelSnapshot = AdminUserFuel

const PLANS_PATH = '/api/v1/account/plans'
const STORAGE_PATH = '/api/v1/me/storage'
const FUEL_PATH = '/api/v1/ai/quota'

export async function fetchPlans(): Promise<{ plans: PlanView[] }> {
  if (useMock) {
    const mock = await import('../mock/account')
    return mock.mockPlans()
  }
  return requestJson<{ plans: PlanView[] }>(PLANS_PATH)
}

export async function fetchStorage(): Promise<StorageUsage> {
  if (useMock) {
    const mock = await import('../mock/account')
    return mock.mockStorage()
  }
  return requestJson<StorageUsage>(STORAGE_PATH)
}

export async function fetchFuel(): Promise<{ fuel: FuelSnapshot }> {
  if (useMock) {
    const mock = await import('../mock/account')
    return mock.mockFuel()
  }
  return requestJson<{ fuel: FuelSnapshot }>(FUEL_PATH)
}
