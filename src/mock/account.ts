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
    memoryLimit: 200,
  },
  {
    key: 'premium',
    monthlyAf: 3000,
    dailyAf: 200,
    storageMb: 10240,
    maxUploadMb: 25,
    rateMultiplier: 3,
    models: ['gpt-4o-mini', 'deepseek-r1'],
    memoryLimit: 5000,
  },
  {
    key: 'ultra',
    monthlyAf: 6000,
    dailyAf: 400,
    storageMb: 20480,
    maxUploadMb: 50,
    rateMultiplier: 5,
    models: ['gpt-4o-mini', 'deepseek-r1', 'qwen-vl-plus'],
    memoryLimit: 10000,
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
    plan === 'owner' ? 51200 : plan === 'ultra' ? 20480 : plan === 'premium' ? 10240 : 1024
  const assetsBytes = 168 * 1024 * 1024 + 231 * 1024
  const textsBytes = 2 * 1024 * 1024 + 871 * 1024
  return {
    plan,
    usedBytes: assetsBytes + textsBytes,
    limitBytes: limitBytes * 1024 * 1024,
    maxUploadMb: plan === 'owner' ? 100 : plan === 'ultra' ? 50 : plan === 'premium' ? 25 : 10,
    assets: { count: 23, bytes: assetsBytes },
    texts: { bytes: textsBytes },
  }
}

export async function mockFuel(): Promise<{ fuel: FuelSnapshot }> {
  const status = await mockSponsorStatus()
  return { fuel: status.fuel }
}
