<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { CheckCircle2, Gift, RefreshCw, Ticket } from 'lucide-vue-next'
import { ApiError } from '@/api/client'
import type { PlanKey, RedeemGrants } from '@/types/admin'
import { redeemCode, fetchSponsorStatus, type RedeemGranted, type SponsorStatus } from '@/api/sponsor'
import { useAuthStore } from '@/stores/auth'
import { useMock } from '@/lib/mode'
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'
import PlanSteps from '@/components/account/PlanSteps.vue'
import UsageMeter from '@/components/account/UsageMeter.vue'
import { accountPlanBadgeClass, accountPlanLabel, formatDate, planStepCount, planToneOf } from './plan'

const auth = useAuthStore()

const code = ref('')
const submitting = ref(false)
const granted = ref<RedeemGranted | null>(null)
const redeemError = ref('')
const status = ref<SponsorStatus | null>(null)
const statusError = ref('')
const refreshing = ref(false)
const afUnlimited = computed(() => status.value?.fuel.unlimited === true || status.value?.effectivePlan === 'owner')
const statusTone = computed(() => planToneOf(status.value?.effectivePlan ?? 'free'))
const statusSteps = computed(() => planStepCount(status.value?.effectivePlan ?? 'free'))

const redeemErrorText: Record<string, string> = {
  redeem_invalid_code: '兑换码不存在，请检查拼写（格式如 STAIRS-XXXX-XXXX）',
  redeem_code_disabled: '该兑换码已被停用',
  redeem_code_expired: '该兑换码已过期',
  redeem_code_exhausted: '该兑换码的兑换次数已被用完',
  redeem_already_used: '你已兑换过这个码，不能重复兑换',
  idempotency_key_conflict: '请求冲突，请稍后重试',
  validation_error: '兑换码格式不正确',
}

function redeemErrorMessage(err: unknown): string {
  if (err instanceof ApiError && redeemErrorText[err.code] !== undefined) {
    return redeemErrorText[err.code]
  }
  if (err instanceof Error) return `兑换失败：${err.message}`
  return '兑换失败，请稍后重试'
}

const grantedItems = computed(() => {
  const g = granted.value
  if (g === null) return [] as string[]
  const parts: string[] = []
  if (typeof g.af === 'number' && g.af > 0) parts.push(`AF 月度额度 +${g.af}`)
  if (g.plan) {
    const label = accountPlanLabel(g.plan as PlanKey)
    parts.push(
      g.planExpiresAt
        ? `档位升级为「${label}」，${formatDate(g.planExpiresAt)} 到期`
        : `档位升级为「${label}」，长期有效`,
    )
  }
  return parts
})

function grantedLabelOf(grants: RedeemGrants): string {
  const parts: string[] = []
  if (typeof grants.af === 'number' && grants.af > 0) parts.push(`AF +${grants.af}`)
  if (grants.plan) {
    let p = `升${accountPlanLabel(grants.plan)}`
    if (typeof grants.planDays === 'number' && grants.planDays > 0) p += ` ${grants.planDays} 天`
    parts.push(p)
  }
  return parts.length > 0 ? parts.join('，') : '—'
}

async function refreshAfterRedeem(): Promise<void> {
  refreshing.value = true
  try {
    // 兑换会改变档位/额度：刷新 session 身份与赞助状态（fuel/effectivePlan 走既有只读端点）
    await auth.loadSession(true).catch(() => {})
    status.value = await fetchSponsorStatus()
    statusError.value = ''
  } catch (err) {
    statusError.value = err instanceof Error ? err.message : String(err)
  } finally {
    refreshing.value = false
  }
}

async function submit(): Promise<void> {
  const trimmed = code.value.trim().toUpperCase()
  if (submitting.value || trimmed === '') return
  submitting.value = true
  redeemError.value = ''
  granted.value = null
  try {
    granted.value = await redeemCode(trimmed)
    code.value = ''
    await refreshAfterRedeem()
  } catch (err) {
    redeemError.value = redeemErrorMessage(err)
  } finally {
    submitting.value = false
  }
}

onMounted(async () => {
  void auth.loadSession().catch(() => {})
  try {
    status.value = await fetchSponsorStatus()
  } catch (err) {
    statusError.value = err instanceof Error ? err.message : String(err)
  }
})
</script>

<template>
  <div>
    <StudyWorkspaceHeader
      class="mb-5"
      eyebrow="我的 · 账户"
      title="兑换码"
      description="输入 STAIRS- 开头的兑换码。"
      back-to="/account/plans"
      back-label="返回账户与套餐"
    />

    <div class="card p-5 md:p-6">
      <div class="flex items-center gap-2">
        <Ticket class="h-4 w-4 text-ink-faint" aria-hidden="true" />
        <h2 class="font-display text-xl font-medium text-ink">输入兑换码</h2>
      </div>
      <form class="mt-4 flex flex-col gap-3 sm:flex-row" @submit.prevent="submit">
        <div class="flex-1">
          <label class="label" for="redeem-code">兑换码</label>
          <input
            id="redeem-code"
            v-model="code"
            class="input font-mono tracking-wide"
            :class="redeemError ? 'border-danger' : ''"
            type="text"
            placeholder="STAIRS-XXXX-XXXX"
            autocomplete="off"
            spellcheck="false"
            :disabled="submitting"
          />
        </div>
        <button class="btn-brand shrink-0 self-end" type="submit" :disabled="submitting || code.trim() === ''">
          {{ submitting ? '兑换中…' : '立即兑换' }}
        </button>
      </form>

      <p v-if="useMock" class="mt-4 rounded-xl bg-ink/[0.03] p-3 text-[13px] leading-6 text-ink-faint">
        演示码：STAIRS-DEMO-AF500（AF +500）、STAIRS-DEMO-PREMIUM（Plus 30 天）、
        STAIRS-DEMO-USED（已兑换）、STAIRS-DEMO-EXPIRED（已过期）、任意其他码（无效码）。
        成功兑换后再次提交同码，可演示「已兑换」错误。
      </p>

      <p v-if="redeemError" class="mt-4 rounded-xl border-l-2 border-danger bg-danger/[0.05] p-3 text-[14px] text-danger" aria-live="polite">
        {{ redeemError }}
      </p>

      <div
        v-if="granted !== null && grantedItems.length > 0"
        class="mt-4 rounded-xl border border-success/30 bg-success/[0.06] p-4"
        aria-live="polite"
      >
        <p class="flex items-center gap-2 text-sm font-medium text-success">
          <CheckCircle2 class="h-4 w-4" aria-hidden="true" />兑换成功
        </p>
        <ul class="mt-2 space-y-1 text-[15px] text-ink-soft">
          <li v-for="item in grantedItems" :key="item">{{ item }}</li>
        </ul>
        <p class="mt-2 text-xs text-ink-faint">
          {{ refreshing ? '正在刷新额度与档位…' : '额度与档位已刷新，可在「账户与套餐」查看。' }}
        </p>
      </div>
      <div v-else-if="granted !== null" class="mt-4 rounded-xl border-l-2 border-warn bg-warn/[0.06] p-3 text-[14px] text-ink-soft">
        兑换成功，但该码未携带可展示的权益。
      </div>
    </div>

    <p v-if="statusError" class="card mt-4 border-l-2 border-danger p-3 text-[13px] text-danger" aria-live="polite">
      账户状态加载失败：{{ statusError }}
    </p>

    <div v-if="status" class="card mt-4 p-5 md:p-6" :class="`plan-tone-${statusTone}`">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="flex items-center gap-2">
          <Gift class="h-4 w-4 text-ink-faint" aria-hidden="true" />
          <h2 class="font-display text-xl font-medium text-ink">当前额度</h2>
        </div>
        <div class="flex items-center gap-2">
          <span class="inline-flex h-6 select-none items-center rounded-full px-2.5 text-2xs font-medium" :class="accountPlanBadgeClass(status.effectivePlan)">
            {{ status.effectivePlan === 'owner' ? '管理账号' : '当前档位' }}
          </span>
          <button class="btn-ghost flex items-center gap-1 text-xs" type="button" :disabled="refreshing" @click="refreshAfterRedeem">
            <RefreshCw class="h-3.5 w-3.5" :class="refreshing ? 'animate-spin' : ''" aria-hidden="true" />刷新
          </button>
        </div>
      </div>
      <div class="mt-4 flex flex-wrap items-center gap-3">
        <PlanSteps :steps="statusSteps" :tone="statusTone" :width="52" />
        <span class="font-display text-2xl font-medium text-ink">{{ accountPlanLabel(status.effectivePlan) }}</span>
      </div>
      <p v-if="status.grant" class="mt-2 text-xs text-ink-faint">
        档位来自兑换码授予，{{ status.grant.expiresAt ? `${formatDate(status.grant.expiresAt)} 到期` : '长期有效' }}
      </p>
      <div class="mt-4 grid gap-5 sm:grid-cols-2">
        <UsageMeter
          v-if="status.fuel.daily"
          label="每日 AF"
          :used="status.fuel.daily.used"
          :limit="status.fuel.daily.limit"
          :unlimited="afUnlimited"
        />
        <p v-else class="text-2xs text-ink-faint">
          {{ afUnlimited ? '每日不限额；今日用量暂未提供' : '每日 AF：接口暂未提供每日额度。' }}
        </p>
        <UsageMeter
          label="每月 AF"
          :used="status.fuel.used"
          :limit="status.fuel.limit"
          :unlimited="afUnlimited"
        />
      </div>

      <div class="mt-5">
        <p class="text-sm font-medium text-ink">兑换记录</p>
        <p v-if="status.redeemHistory.length === 0" class="mt-2 text-[14px] text-ink-faint">还没有兑换记录。</p>
        <ul v-else class="mt-2 divide-y divide-line">
          <li v-for="(h, i) in status.redeemHistory" :key="i" class="flex flex-wrap items-baseline justify-between gap-2 py-2.5">
            <span class="min-w-0 font-mono text-[13px] text-ink-soft">{{ h.codeHint ?? '（码已删除）' }}</span>
            <span class="flex items-baseline gap-3">
              <span class="text-[13px] font-medium text-brand">{{ grantedLabelOf(h.granted) }}</span>
              <span class="text-2xs text-ink-faint">{{ formatDate(h.createdAt) }}</span>
            </span>
          </li>
        </ul>
      </div>

      <RouterLink to="/account/plans" class="btn-ink mt-5 inline-flex min-h-11 items-center">
        查看账户状态与套餐
      </RouterLink>
    </div>
  </div>
</template>
