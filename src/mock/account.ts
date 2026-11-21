import { delay } from '@/api/client'
import type { PlanKey } from '@/types/admin'
import type { FuelSnapshot, PlanView, StorageUsage } from '@/api/account'
import { mockSponsorStatus } from './sponsor'

// 数值对齐 backend/app/ai/config.py 与 backend/app/core/config.py 的默认值
const plans: PlanView[] = [
  {
    key: 'free',
    monthlyAf: 500,
    dailyAf: 50,
    storageMb: 1024,
    maxUploadMb: 10,
    rateMultiplier: 1,
    models: ['gpt-4o-mini'],
  },
  {
    key: 'premium',
    monthlyAf: 3000,
    dailyAf: 200,
    storageMb: 10240,
    maxUploadMb: 25,
    rateMultiplier: 3,
    models: ['gpt-4o-mini'],
  },
  {
    key: 'owner',
    monthlyAf: 20000,
    dailyAf: 0,
    storageMb: 51200,
    maxUploadMb: 100,
    rateMultiplier: 0,
    models: ['gpt-4o-mini'],
  },
]

export async function mockPlans(): Promise<{ plans: PlanView[] }> {
  await delay()
  return { plans: plans.map((p) => ({ ...p })) }
}

export async function mockStorage(): Promise<StorageUsage> {
  const status = await mockSponsorStatus()
  const plan: PlanKey = status.effectivePlan
  const limitBytes =
    plan === 'owner' ? 51200 : plan === 'premium' ? 10240 : 1024
  const assetsBytes = 168 * 1024 * 1024 + 231 * 1024
  const textsBytes = 2 * 1024 * 1024 + 871 * 1024
  return {
    plan,
    usedBytes: assetsBytes + textsBytes,
    limitBytes: limitBytes * 1024 * 1024,
    assets: { count: 23, bytes: assetsBytes },
    texts: { bytes: textsBytes },
  }
}

export async function mockFuel(): Promise<{ fuel: FuelSnapshot }> {
  const status = await mockSponsorStatus()
  return { fuel: status.fuel }
}
