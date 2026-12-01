<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { Sparkles, Ticket } from '@lucide/vue'
import { fetchPlans, fetchStorage, type PlanView, type StorageUsage } from '@/api/account'
import { fetchMemoryQuota, type MemoryQuota } from '@/api/memory'
import { fetchSponsorStatus, type SponsorStatus } from '@/api/sponsor'
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'
import PlanCard from '@/components/account/PlanCard.vue'
import PlanSteps from '@/components/account/PlanSteps.vue'
import UsageMeter from '@/components/account/UsageMeter.vue'
import {
  accountPlanBadgeClass,
  accountPlanLabel,
  accountPlanTagline,
  formatBytes,
  formatDate,
  planRows,
  planStepCount,
  planToneOf,
} from './plan'

const loading = ref(true)
const plans = ref<PlanView[]>([])
const plansError = ref('')
const storage = ref<StorageUsage | null>(null)
const storageError = ref('')
const status = ref<SponsorStatus | null>(null)
const statusError = ref('')
const memoryQuota = ref<MemoryQuota | null>(null)
const memoryQuotaFailed = ref(false)
const redeemRoute = '/account/redeem'

const effectivePlan = computed(() => status.value?.effectivePlan ?? storage.value?.plan ?? null)
const afUnlimited = computed(
  () => status.value?.fuel.unlimited === true || effectivePlan.value === 'owner',
)
const tone = computed(() => planToneOf(effectivePlan.value ?? 'free'))
const steps = computed(() => planStepCount(effectivePlan.value ?? 'free'))
const planName = computed(() => (effectivePlan.value ? accountPlanLabel(effectivePlan.value) : '—'))

const statusNote = computed(() => {
  const st = status.value
  if (!st) return ''
  if (effectivePlan.value === 'owner') return '管理账号，AF 额度不限量。'
  if (st.grant) {
    return `兑换码档位，${st.grant.expiresAt ? `${formatDate(st.grant.expiresAt)} 到期` : '长期有效'}。`
  }
  return `随账号分组（${accountPlanLabel(st.groupPlan)}）。`
})

const storageView = computed(() => {
  const s = storage.value
  if (!s) return null
  return {
    used: s.usedBytes,
    limit: s.limitBytes,
    usedText: formatBytes(s.usedBytes),
    limitText: formatBytes(s.limitBytes),
    detail: `附件文件 ${s.assets.count} 个 · ${formatBytes(s.assets.bytes)}｜习作与素材文本 ${formatBytes(s.texts.bytes)}`,
  }
})

const memoryDetail = computed(() => {
  const q = memoryQuota.value
  if (q && q.canCreate === false) return '已达上限，无法新增记忆'
  return ''
})

const matrix = computed(() =>
  (['free', 'premium', 'ultra'] as const).map((key) => {
    const family = planToneOf(key)
    const plan = plans.value.find((p) => String(p.key) === key) ?? null
    return {
      planKey: key,
      name: accountPlanLabel(key),
      steps: planStepCount(key),
      tone: family,
      active: effectivePlan.value !== null && String(effectivePlan.value) === key,
      upcoming: plan === null && plansError.value === '',
      tagline: accountPlanTagline(key),
      rows: planRows(plan),
    }
  }),
)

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
  const [plansRes, storageRes, statusRes] = await Promise.allSettled([
    fetchPlans(),
    fetchStorage(),
    fetchSponsorStatus(),
  ])
  if (!alive) return
  if (plansRes.status === 'fulfilled') {
    plans.value = plansRes.value.plans
    plansError.value = ''
  } else {
    plansError.value = plansRes.reason instanceof Error ? plansRes.reason.message : String(plansRes.reason)
  }
  if (storageRes.status === 'fulfilled') {
    storage.value = storageRes.value
    storageError.value = ''
  } else {
    storage.value = null
    storageError.value =
      storageRes.reason instanceof Error ? storageRes.reason.message : String(storageRes.reason)
  }
  if (statusRes.status === 'fulfilled') {
    status.value = statusRes.value
    statusError.value = ''
  } else {
    status.value = null
    statusError.value =
      statusRes.reason instanceof Error ? statusRes.reason.message : String(statusRes.reason)
  }
  loading.value = false
})
</script>

<template>
  <div>
    <StudyWorkspaceHeader
      class="mb-5"
      eyebrow="我的 · 账户"
      title="账户与套餐"
      description="账户状态、每日与每月 AF、存储用量一览，并对比 Basic / Plus / Pro 权益。"
    />

    <Transition name="study-load" mode="out-in">
    <div v-if="loading" class="card p-8 text-center text-sm text-ink-faint">正在加载账户信息…</div>

    <div v-else class="space-y-4">
      <section
        class="card account-reveal relative overflow-hidden p-5 md:p-6"
        :class="`plan-tone-${tone}`"
      >
        <div class="pointer-events-none absolute -top-6 -right-6 opacity-[0.08]" aria-hidden="true">
          <PlanSteps :steps="steps" :tone="tone" :width="220" />
        </div>

        <div class="relative flex flex-wrap items-center justify-between gap-3">
          <div class="flex items-center gap-2">
            <Sparkles class="h-4 w-4 text-ink-faint" aria-hidden="true" />
            <h2 class="font-display text-xl font-medium text-ink">账户状态</h2>
          </div>
          <RouterLink :to="redeemRoute" class="btn-brand inline-flex min-h-11 items-center">
            <Ticket class="mr-1.5 h-4 w-4" aria-hidden="true" />使用兑换码升级
          </RouterLink>
        </div>

        <div class="relative mt-5 flex items-center gap-4">
          <PlanSteps :steps="steps" :tone="tone" :width="64" />
          <div class="min-w-0">
            <div class="flex flex-wrap items-center gap-2">
              <span class="font-display text-3xl font-medium text-ink">{{ planName }}</span>
              <span
                v-if="effectivePlan"
                class="inline-flex h-6 select-none items-center rounded-full px-2.5 text-2xs font-medium"
                :class="accountPlanBadgeClass(effectivePlan)"
              >
                {{ effectivePlan === 'owner' ? '管理账号' : '当前档位' }}
              </span>
            </div>
            <p v-if="statusNote" class="mt-1 text-[13px] text-ink-faint">{{ statusNote }}</p>
          </div>
        </div>

        <div class="relative mt-6 grid gap-5 sm:grid-cols-2">
          <div class="min-w-0">
            <template v-if="status">
              <UsageMeter
                v-if="status.fuel.daily || afUnlimited"
                label="每日 AF"
                :used="status.fuel.daily ? status.fuel.daily.used : null"
                :limit="status.fuel.daily ? status.fuel.daily.limit : null"
                :unlimited="afUnlimited"
                missing-text="今日用量暂未提供"
              />
              <p v-else class="text-2xs text-ink-faint">每日 AF：接口暂未提供每日额度。</p>
            </template>
            <p v-else class="text-[13px] text-danger">
              每日 AF 暂不可用{{ statusError ? `：${statusError}` : '' }}
            </p>
          </div>

          <div class="min-w-0">
            <UsageMeter
              v-if="status"
              label="每月 AF"
              :used="status.fuel.used"
              :limit="status.fuel.limit"
              :unlimited="afUnlimited"
            />
            <p v-else class="text-[13px] text-danger">
              每月 AF 暂不可用{{ statusError ? `：${statusError}` : '' }}
            </p>
          </div>

          <div class="min-w-0">
            <UsageMeter
              v-if="storageView"
              label="存储空间"
              :used="storageView.used"
              :limit="storageView.limit"
              :used-text="storageView.usedText"
              :limit-text="storageView.limitText"
              :detail="storageView.detail"
              :format="formatBytes"
            />
            <p v-else class="text-[13px] text-danger">
              存储空间暂不可用{{ storageError ? `：${storageError}` : '' }}
            </p>
          </div>

          <div class="min-w-0">
            <template v-if="memoryQuota">
              <UsageMeter
                label="记忆条目"
                :used="memoryQuota.used"
                :limit="memoryQuota.limit"
                :detail="memoryDetail"
              />
              <RouterLink
                to="/library/memories"
                class="mt-2 inline-flex min-h-10 items-center text-[13px] font-medium text-brand underline underline-offset-4"
              >
                管理记忆图谱
              </RouterLink>
            </template>
            <p v-else class="text-[13px]" :class="memoryQuotaFailed ? 'text-danger' : 'text-ink-faint'">
              记忆用量{{ memoryQuotaFailed ? '暂不可用' : '读取中…' }}
            </p>
          </div>
        </div>
      </section>

      <section class="card p-5 md:p-6">
        <h2 class="font-display text-xl font-medium text-ink">套餐对比</h2>
        <p class="mt-1 text-xs text-ink-faint">Basic / Plus / Pro 各档位权益</p>

        <p
          v-if="plansError"
          class="mt-4 rounded-xl border-l-2 border-danger bg-danger/[0.05] p-3 text-[13px] text-danger"
          aria-live="polite"
        >
          套餐信息加载失败：{{ plansError }}，权益数值暂以「—」显示。
        </p>

        <div class="mt-5 grid gap-5 md:grid-cols-3">
          <PlanCard
            v-for="(card, index) in matrix"
            :key="card.planKey"
            :name="card.name"
            :steps="card.steps"
            :tone="card.tone"
            :rows="card.rows"
            :active="card.active"
            :upcoming="card.upcoming"
            :tagline="card.tagline"
            class="account-reveal"
            :style="{ animationDelay: `${index * 90}ms` }"
          />
        </div>

        <p class="mt-4 text-xs leading-6 text-ink-faint">
          单位时间内允许的请求次数，回答生成速度取决于模型与负载。
        </p>
      </section>
    </div>
    </Transition>
  </div>
</template>
