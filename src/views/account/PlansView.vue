<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { HardDrive, Sparkles, Ticket } from 'lucide-vue-next'
import { fetchPlans, fetchStorage, type PlanView, type StorageUsage } from '@/api/account'
import { fetchMemoryQuota, type MemoryQuota } from '@/api/memory'
import { fetchSponsorStatus, type SponsorStatus } from '@/api/sponsor'
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'
import { accountPlanBadgeClass, accountPlanLabel, formatBytes, formatDate } from './plan'

const loading = ref(true)
const plans = ref<PlanView[]>([])
const storage = ref<StorageUsage | null>(null)
const status = ref<SponsorStatus | null>(null)
const memoryQuota = ref<MemoryQuota | null>(null)
const memoryQuotaFailed = ref(false)
const loadError = ref('')
const redeemRoute = '/account/redeem'

const effectivePlan = computed(() => status.value?.effectivePlan ?? storage.value?.plan ?? null)
const afUnlimited = computed(
  () => (status.value?.fuel.unlimited ?? false) || effectivePlan.value === 'owner',
)

function isCurrent(key: PlanView['key']): boolean {
  return effectivePlan.value === key
}

function storageLimitText(plan: PlanView): string {
  return plan.storageMb > 0 ? `${formatBytes(plan.storageMb * 1024 * 1024)}` : '不限'
}

function storagePct(bytes: number, limit: number): number {
  if (limit <= 0) return 0
  return Math.min(100, Math.max(0, Math.round((bytes / limit) * 100)))
}

const fuelPct = computed(() => {
  const f = status.value?.fuel
  if (!f || f.limit <= 0) return 0
  return Math.min(100, Math.max(0, Math.round((f.used / f.limit) * 100)))
})

const memoryPct = computed(() => {
  const q = memoryQuota.value
  if (!q || typeof q.limit !== 'number' || q.limit <= 0) return 0
  return Math.min(100, Math.max(0, Math.round((q.used / q.limit) * 100)))
})

const memoryUsageText = computed(() => {
  const q = memoryQuota.value
  if (!q) return memoryQuotaFailed.value ? '记忆用量暂不可用' : '记忆用量读取中…'
  const limit = typeof q.limit === 'number' ? `${q.limit} 条` : q.limit === null ? '不限' : '—'
  return `当前账户已用记忆 ${q.used} 条 · 上限 ${limit}`
})

function memoryLimitText(plan: PlanView): string {
  const value: number | null | undefined = plan.memoryLimit
  if (value === undefined) return '—'
  if (value === null) return '不限'
  return `${value} 条`
}

const storageView = computed(() => {
  const s = storage.value
  if (!s) return null
  return {
    used: formatBytes(s.usedBytes),
    limit: s.limitBytes > 0 ? formatBytes(s.limitBytes) : '不限',
    pct: storagePct(s.usedBytes, s.limitBytes),
    assets: `${s.assets.count} 个文件 · ${formatBytes(s.assets.bytes)}`,
    texts: formatBytes(s.texts.bytes),
    danger: s.limitBytes > 0 && s.usedBytes > s.limitBytes,
  }
})

function planRows(plan: PlanView): { label: string; value: string }[] {
  return [
    { label: '月度 AF 额度', value: String(plan.monthlyAf) },
    { label: '日 AF 额度', value: String(plan.dailyAf) },
    { label: '记忆条目额度', value: memoryLimitText(plan) },
    { label: '存储空间', value: storageLimitText(plan) },
    { label: '单文件上传上限', value: plan.maxUploadMb > 0 ? `${plan.maxUploadMb} MB` : '不限' },
    {
      label: '请求速率倍率',
      value: plan.rateMultiplier > 0 ? `基础速率 ×${plan.rateMultiplier}` : '不限速',
    },
    { label: '可用模型', value: plan.key === 'free' ? '基础模型' : '更多高级模型' },
  ]
}

let alive = true

onBeforeUnmount(() => {
  alive = false
})

onMounted(async () => {
  void fetchMemoryQuota()
    .then((q) => {
      if (!alive) return
      memoryQuota.value = q
      memoryQuotaFailed.value = false
    })
    .catch(() => {
      if (!alive) return
      memoryQuota.value = null
      memoryQuotaFailed.value = true
    })
  try {
    // 三端点并行：套餐矩阵 / 空间用量 / 当前档位与 fuel
    const [p, s, st] = await Promise.all([fetchPlans(), fetchStorage(), fetchSponsorStatus()])
    if (!alive) return
    plans.value = p.plans.filter(plan => plan.key === 'free' || plan.key === 'premium')
    storage.value = s
    status.value = st
  } catch (err) {
    if (!alive) return
    loadError.value = err instanceof Error ? err.message : String(err)
  } finally {
    if (alive) loading.value = false
  }
})
</script>

<template>
  <div>
    <StudyWorkspaceHeader
      class="mb-5"
      eyebrow="我的 · 账户"
      title="账户与套餐"
      description="查看档位、AF 与存储用量，比较各档位权益。"
    />

    <div v-if="loading" class="card p-8 text-center text-sm text-ink-faint">正在加载账户信息…</div>

    <div v-else class="space-y-4">
      <p v-if="loadError" class="card border-l-2 border-danger p-3 text-[13px] text-danger" aria-live="polite">
        账户信息加载失败：{{ loadError }}
      </p>

      <div class="card p-5 md:p-6">
        <div class="flex flex-wrap items-center justify-between gap-3">
          <div class="flex items-center gap-2">
            <Sparkles class="h-4 w-4 text-ink-faint" aria-hidden="true" />
            <h2 class="font-display text-xl font-medium text-ink">当前状态</h2>
          </div>
          <span
            v-if="effectivePlan && effectivePlan !== 'owner'"
            class="inline-flex h-6 select-none items-center rounded-full px-2.5 text-2xs font-medium"
            :class="accountPlanBadgeClass(effectivePlan)"
          >
            {{ accountPlanLabel(effectivePlan) }}
          </span>
        </div>

        <template v-if="status">
          <div class="mt-4 w-full max-w-[420px]">
            <div class="flex items-baseline justify-between gap-2">
              <span class="text-2xs text-ink-faint">月度 AF</span>
              <span class="text-sm tabular-nums" :class="!afUnlimited && status.fuel.limit > 0 && status.fuel.used > status.fuel.limit ? 'font-medium text-danger' : 'text-ink-soft'">
                {{ status.fuel.used }} / {{ afUnlimited ? '无限' : status.fuel.limit }}
              </span>
            </div>
            <div v-if="!afUnlimited" class="mt-1.5 h-1.5 overflow-hidden rounded-full bg-ink/[0.06]" role="img" :aria-label="`已用 ${status.fuel.used}，上限 ${status.fuel.limit}`">
              <div
                class="h-full rounded-full"
                :class="status.fuel.limit > 0 && status.fuel.used > status.fuel.limit ? 'bg-danger' : fuelPct >= 80 ? 'bg-warn' : 'bg-brand'"
                :style="{ width: `${fuelPct}%` }"
              />
            </div>
            <p v-if="status.fuel.daily" class="mt-2 text-2xs text-ink-faint">
              今日：{{ status.fuel.daily.used }} / {{ afUnlimited ? '无限' : status.fuel.daily.limit }} AF
            </p>
          </div>
          <p class="mt-3 text-[13px] text-ink-faint">
            <template v-if="effectivePlan === 'owner'">管理账号，AF 额度无限。</template>
            <template v-else-if="status.grant">
              兑换码档位，{{ status.grant.expiresAt ? `${formatDate(status.grant.expiresAt)} 到期` : '长期有效' }}。
            </template>
            <template v-else>随账号分组{{ status.groupPlan !== 'free' ? `（${accountPlanLabel(status.groupPlan)}）` : '（免费档）' }}。</template>
          </p>
        </template>
        <p v-else class="mt-3 text-[14px] text-ink-faint">额度信息暂不可用。</p>

        <RouterLink :to="redeemRoute" class="btn-brand mt-5 inline-flex min-h-11 items-center">
          <Ticket class="mr-1.5 h-4 w-4" aria-hidden="true" />使用兑换码升级
        </RouterLink>
      </div>

      <div class="card p-5 md:p-6">
        <h2 class="font-display text-xl font-medium text-ink">套餐对比</h2>
        <p class="mt-1 text-xs text-ink-faint">各档位权益</p>
        <div class="mt-5 grid gap-4 sm:grid-cols-2">
          <div
            v-for="plan in plans"
            :key="plan.key"
            class="rounded-2xl border p-5 transition-shadow"
            :class="isCurrent(plan.key) ? 'border-brand/40 ring-2 ring-brand/30' : 'border-line'"
          >
            <div class="flex items-center justify-between gap-2">
              <span class="font-display text-lg font-medium text-ink">{{ accountPlanLabel(plan.key) }}</span>
              <span
                class="inline-flex h-6 select-none items-center rounded-full px-2.5 text-2xs font-medium"
                :class="accountPlanBadgeClass(plan.key)"
              >{{ accountPlanLabel(plan.key) }}</span>
            </div>
            <p v-if="isCurrent(plan.key)" class="mt-1.5 text-2xs font-medium text-brand">当前档位</p>
            <dl class="mt-4 space-y-2.5">
              <div v-for="row in planRows(plan)" :key="row.label" class="flex items-baseline justify-between gap-3 text-[14px]">
                <dt class="shrink-0 text-ink-faint">{{ row.label }}</dt>
                <dd class="min-w-0 text-right tabular-nums text-ink-soft">{{ row.value }}</dd>
              </div>
            </dl>
          </div>
        </div>
        <div class="mt-4 rounded-xl bg-ink/[0.03] p-3">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <p class="text-[13px] leading-6 text-ink-faint">{{ memoryUsageText }}</p>
            <RouterLink to="/library/memories" class="inline-flex min-h-10 items-center text-[13px] font-medium text-brand underline underline-offset-4">管理记忆图谱</RouterLink>
          </div>
          <div
            v-if="memoryQuota && typeof memoryQuota.limit === 'number'"
            class="mt-2 h-1.5 overflow-hidden rounded-full bg-ink/[0.06]"
            role="img"
            :aria-label="`记忆已用 ${memoryQuota.used} 条，上限 ${memoryQuota.limit} 条`"
          >
            <div
              class="h-full rounded-full"
              :class="memoryPct >= 80 ? 'bg-warn' : 'bg-brand'"
              :style="{ width: `${memoryPct}%` }"
            />
          </div>
        </div>
      </div>

      <div class="card p-5 md:p-6">
        <div class="flex items-center gap-2">
          <HardDrive class="h-4 w-4 text-ink-faint" aria-hidden="true" />
          <h2 class="font-display text-xl font-medium text-ink">空间用量</h2>
        </div>
        <template v-if="storageView">
          <div class="mt-4 w-full max-w-[420px]">
            <div class="flex items-baseline justify-between gap-2">
              <span class="text-2xs text-ink-faint">已用空间</span>
              <span class="text-sm tabular-nums" :class="storageView.danger ? 'font-medium text-danger' : 'text-ink-soft'">
                {{ storageView.used }} / {{ storageView.limit }}
              </span>
            </div>
            <div class="mt-1.5 h-1.5 overflow-hidden rounded-full bg-ink/[0.06]" role="img" :aria-label="`已用 ${storageView.used}，上限 ${storageView.limit}`">
              <div
                class="h-full rounded-full"
                :class="storageView.danger ? 'bg-danger' : storageView.pct >= 80 ? 'bg-warn' : 'bg-brand'"
                :style="{ width: `${storageView.pct}%` }"
              />
            </div>
          </div>
          <dl class="mt-4 grid gap-3 sm:grid-cols-2">
            <div class="rounded-xl bg-ink/[0.03] p-3">
              <dt class="text-2xs text-ink-faint">附件文件</dt>
              <dd class="mt-1 text-[14px] tabular-nums text-ink-soft">{{ storageView.assets }}</dd>
            </div>
            <div class="rounded-xl bg-ink/[0.03] p-3">
              <dt class="text-2xs text-ink-faint">习作与素材文本</dt>
              <dd class="mt-1 text-[14px] tabular-nums text-ink-soft">{{ storageView.texts }}</dd>
            </div>
          </dl>
        </template>
        <p v-else class="mt-3 text-[14px] text-ink-faint">空间用量暂不可用。</p>
      </div>
    </div>
  </div>
</template>
