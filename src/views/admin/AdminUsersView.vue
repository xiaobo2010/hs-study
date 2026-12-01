<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Search } from '@lucide/vue'
import type { AdminUser, AdminUserDetail, PlanKey } from '@/types/admin'
import {
  fetchAdminUser,
  fetchAdminUsers,
  resetAdminQuota,
  updateAdminPlan,
  updateAdminQuotaLimit,
} from '@/api/admin'
import { ApiError } from '@/api/client'
import { EmptyState, ErrorState, PageHeader, Skeleton } from 'xiaobo-ui'
import AdminDataTable from '@/components/admin/AdminDataTable.vue'
import AdminDrawer from '@/components/admin/AdminDrawer.vue'
import AFMeter from '@/components/admin/AFMeter.vue'
import PlanBadge from '@/components/admin/PlanBadge.vue'
import type { AdminTableColumn } from '@/components/admin/table'
import { formatDateTime, formatDate, inputText } from '@/components/admin/format'
import { grantsLabel, planLabel } from '@/components/admin/plan'
import { pushToast } from '@/components/admin/toast'
import { useCursorList } from '@/components/admin/useCursorList'

const planSourceLabels: Record<string, string> = {
  group: '账号组',
  redeem_code: '兑换码',
  manual: '手工指定',
}

const columns: AdminTableColumn[] = [
  { key: 'username', label: '用户' },
  { key: 'plan', label: '档位', class: 'w-24' },
  { key: 'af', label: '月度 AF' },
  { key: 'lastLoginAt', label: '最近登录', class: 'w-40', hideOnMobile: true },
  { key: 'actions', label: '操作', class: 'w-24' },
]

const q = ref('')
const list = useCursorList<AdminUser>((p) => fetchAdminUsers({ ...p, q: q.value.trim() || undefined }))
const { rows, loading, loadingMore, loadError, moreError, hasMore, reload, loadMore } = list
const hasQuery = computed(() => q.value.trim() !== '')

const rowKey = (r: AdminUser) => String(r.id)

let searchTimer: ReturnType<typeof setTimeout> | undefined

watch(q, () => {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    void reload()
  }, 300)
})

onMounted(() => {
  void reload()
})

onBeforeUnmount(() => {
  clearTimeout(searchTimer)
  clearTimeout(confirmTimer)
})

function failToast(e: unknown) {
  const code = e instanceof ApiError ? `（${e.code}）` : ''
  pushToast(`操作未能完成，请稍后重试${code}`, 'error')
}

const drawerOpen = ref(false)
const detail = ref<AdminUserDetail | null>(null)
const detailLoading = ref(false)
const detailError = ref(false)
const detailUserId = ref<number | null>(null)
let detailSeq = 0

function openDetail(id: number) {
  detailUserId.value = id
  detail.value = null
  detailError.value = false
  drawerOpen.value = true
  void loadDetail(id)
}

async function loadDetail(id: number) {
  const token = ++detailSeq
  detailLoading.value = true
  detailError.value = false
  try {
    const d = await fetchAdminUser(id)
    if (token !== detailSeq) return
    detail.value = d
  } catch {
    if (token !== detailSeq) return
    detailError.value = true
  } finally {
    if (token === detailSeq) detailLoading.value = false
  }
}

function retryDetail() {
  if (detailUserId.value !== null) void loadDetail(detailUserId.value)
}

const limitInput = ref('')
const limitInvalid = computed(() => {
  const raw = inputText(limitInput.value)
  if (raw.trim() === '') return true
  const n = Number(raw)
  return !Number.isInteger(n) || n < 0
})

const planSel = ref<PlanKey>('premium')
const planExpiry = ref('')

const planExpiryInvalid = computed(() => {
  const raw = inputText(planExpiry.value).trim()
  if (raw === '') return false
  const d = new Date(`${raw}T23:59:59`)
  if (Number.isNaN(d.getTime())) return true
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  return d.getTime() < today.getTime()
})

const savingLimit = ref(false)
const resetting = ref(false)
const savingPlan = ref(false)
const confirmReset = ref(false)
let confirmTimer: ReturnType<typeof setTimeout> | undefined

const quotaBusy = computed(
  () => savingLimit.value || resetting.value || savingPlan.value,
)

watch(detail, (d) => {
  limitInput.value = d ? String(d.quota.limit) : ''
  planSel.value = 'premium'
  planExpiry.value = ''
  confirmReset.value = false
  clearTimeout(confirmTimer)
})

function syncRow(userId: number, patch: Partial<AdminUser>) {
  const row = rows.value.find((r) => r.id === userId)
  if (row) Object.assign(row, patch)
}

async function saveLimit() {
  const d = detail.value
  if (!d || limitInvalid.value || quotaBusy.value) return
  savingLimit.value = true
  try {
    const limit = Number(inputText(limitInput.value))
    await updateAdminQuotaLimit(d.id, limit)
    d.quota = { ...d.quota, limit }
    syncRow(d.id, { quota: { ...d.quota, limit } })
    pushToast(`已更新月度上限为 ${limit === 0 ? '不限' : limit}`)
  } catch (e) {
    failToast(e)
  } finally {
    savingLimit.value = false
  }
}

function requestReset() {
  if (quotaBusy.value) return
  if (!confirmReset.value) {
    confirmReset.value = true
    clearTimeout(confirmTimer)
    confirmTimer = setTimeout(() => {
      confirmReset.value = false
    }, 2500)
    return
  }
  void doReset()
}

async function doReset() {
  const d = detail.value
  if (!d) return
  clearTimeout(confirmTimer)
  confirmReset.value = false
  resetting.value = true
  try {
    await resetAdminQuota(d.id)
    d.quota = { ...d.quota, used: 0 }
    syncRow(d.id, { quota: { ...d.quota, used: 0 } })
    pushToast('本月配额已重置为 0')
  } catch (e) {
    failToast(e)
  } finally {
    resetting.value = false
  }
}

async function savePlan() {
  const d = detail.value
  if (!d || quotaBusy.value || planExpiryInvalid.value) return
  savingPlan.value = true
  try {
    const expiresAt = planExpiry.value
      ? new Date(`${planExpiry.value}T23:59:59`).toISOString()
      : undefined
    await updateAdminPlan(d.id, planSel.value, expiresAt)
    d.effectivePlan = planSel.value
    syncRow(d.id, { effectivePlan: planSel.value })
    pushToast(`档位已调整为${planLabel(planSel.value)}${expiresAt ? '，到期后回落' : ''}`)
  } catch (e) {
    failToast(e)
  } finally {
    savingPlan.value = false
  }
}
</script>

<template>
  <div>
    <PageHeader
      eyebrow="运营台"
      title="用户管理"
      desc="搜索查看用户档位与月度用量，进详情可调额度、重置配额、手工调档。"
    />

    <div class="card p-4 md:p-5">
      <div class="flex flex-col gap-3 md:flex-row md:items-center">
        <div class="relative flex-1 md:max-w-sm">
          <Search class="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-ink-faint" aria-hidden="true" />
          <label class="sr-only" for="admin-user-search">搜索用户</label>
          <input
            id="admin-user-search"
            v-model="q"
            class="input pl-9"
            type="search"
            placeholder="用户名、邮箱或 UID"
            autocomplete="off"
          >
        </div>
        <p class="text-2xs text-ink-faint">列表按游标分页，输入即搜（有 300ms 防抖）</p>
      </div>

      <div class="mt-4">
        <Transition name="study-load" mode="out-in">
        <Skeleton v-if="loading" :lines="4" />
        <ErrorState v-else-if="loadError" desc="用户列表暂时拉取失败，可以稍后重试。" @retry="reload" />
        <EmptyState
          v-else-if="rows.length === 0"
          title="没有匹配的用户"
          :desc="hasQuery ? '换个关键词试试，或清空搜索。' : '还没有任何用户。'"
        >
          <template #action>
            <button v-if="hasQuery" class="btn-ghost" @click="q = ''">清空搜索</button>
          </template>
        </EmptyState>
        <AdminDataTable
          v-else
          :columns="columns"
          :rows="rows"
          :row-key="rowKey"
          label="用户列表"
          :has-more="hasMore"
          :loading-more="loadingMore"
          @load-more="loadMore"
        >
          <template #cell-username="{ row }">
            <div class="min-w-0">
              <p class="truncate font-medium text-ink">{{ row.username }}</p>
              <p class="truncate text-2xs text-ink-faint">{{ row.email }} · {{ row.authentikUid }}</p>
            </div>
          </template>
          <template #cell-plan="{ row }">
            <PlanBadge :plan="row.effectivePlan" />
          </template>
          <template #cell-af="{ row }">
            <AFMeter :used="row.quota.used" :limit="row.quota.limit" :show-label="false" />
          </template>
          <template #cell-lastLoginAt="{ row }">
            <span class="tabular-nums text-ink-soft">{{ formatDateTime(row.lastLoginAt) }}</span>
          </template>
          <template #cell-actions="{ row }">
            <button class="btn-ghost min-h-11 w-full md:w-auto" @click="openDetail(row.id)">详情</button>
          </template>
        </AdminDataTable>
        </Transition>
        <p v-if="moreError" class="mt-3 text-center text-xs text-danger">加载下一页失败，可再点一次「加载更多」</p>
      </div>
    </div>

    <AdminDrawer :open="drawerOpen" :title="detail?.username ?? '用户详情'" desc="额度与档位的调整以服务端记录为准" @close="drawerOpen = false">
      <div v-if="detailLoading" class="space-y-4">
        <Skeleton variant="block" />
        <Skeleton :lines="5" />
      </div>
      <ErrorState v-else-if="detailError" desc="详情拉取失败。" @retry="retryDetail" />
      <div v-else-if="detail" class="space-y-6">
        <div class="flex flex-wrap items-center gap-2">
          <PlanBadge :plan="detail.effectivePlan" />
          <span v-if="detail.role === 'owner'" class="chip bg-ink/[0.06] text-ink-soft">owner</span>
          <span class="text-2xs text-ink-faint">{{ detail.email }} · {{ detail.authentikUid }}</span>
        </div>

        <section>
          <h3 class="text-xs font-medium uppercase tracking-wider text-ink-faint">档位来源</h3>
          <div class="mt-2 space-y-1.5 text-sm">
            <p class="flex justify-between gap-3">
              <span class="text-ink-soft">当前档位</span>
              <span class="text-ink">{{ planLabel(detail.effectivePlan) }}</span>
            </p>
            <p class="flex justify-between gap-3">
              <span class="text-ink-soft">账号组档位</span>
              <span class="text-ink">{{ planLabel(detail.groupPlan) }}</span>
            </p>
            <p v-if="detail.grants.length === 0" class="flex justify-between gap-3">
              <span class="text-ink-soft">活跃授予</span>
              <span class="text-ink">无</span>
            </p>
            <p v-for="(grant, gi) in detail.grants" :key="gi" class="flex justify-between gap-3">
              <span class="text-ink-soft">活跃授予 {{ gi + 1 }}</span>
              <span class="text-ink">
                {{ planLabel(grant.plan) }} · {{ grant.expiresAt ? formatDate(grant.expiresAt) : '长期有效' }} ·
                {{ planSourceLabels[grant.source] ?? grant.source }}
              </span>
            </p>
          </div>
        </section>

        <section class="rounded-xl border border-line bg-paper p-4">
          <div class="flex items-center justify-between gap-3">
            <h3 class="text-xs font-medium uppercase tracking-wider text-ink-faint">本月配额</h3>
            <button
              class="btn-ghost min-h-11"
              :class="confirmReset ? 'text-danger' : ''"
              :disabled="quotaBusy"
              @click="requestReset"
            >
              {{ resetting ? '重置中…' : confirmReset ? '再点一次确认重置' : '重置本月用量' }}
            </button>
          </div>
          <AFMeter class="mt-3" :used="detail.quota.used" :limit="detail.quota.limit" />
          <p v-if="detail.fuel.daily" class="mt-3 text-2xs text-ink-faint">
            今日：{{ detail.fuel.daily.used }} / {{ detail.fuel.daily.limit }} AF（重置不影响日额度）
          </p>
          <div class="mt-4 flex items-end gap-2">
            <div class="flex-1">
              <label class="label" :for="`quota-limit-${detail.id}`">月度 AF 上限（0 = 不限）</label>
              <input
                :id="`quota-limit-${detail.id}`"
                v-model="limitInput"
                class="input"
                type="number"
                min="0"
                step="1"
                inputmode="numeric"
                :disabled="quotaBusy"
              >
            </div>
            <button class="btn-ink min-h-11 shrink-0" :disabled="quotaBusy || limitInvalid" @click="saveLimit">
              {{ savingLimit ? '保存中…' : '保存上限' }}
            </button>
          </div>
          <p v-if="limitInvalid" class="mt-1.5 text-2xs text-warn">请输入不小于 0 的整数</p>
          <p class="mt-2 text-2xs leading-5 text-ink-faint">重置将本月已用清零，不改上限与今日额度；改上限会覆盖兑换码带来的当月加成。</p>
        </section>

        <section v-if="detail.role === 'owner'" class="rounded-xl border border-line bg-paper p-4">
          <h3 class="text-xs font-medium uppercase tracking-wider text-ink-faint">手工档位</h3>
          <p class="mt-2.5 text-sm leading-6 text-ink-soft">
            owner 档位仅由 Authentik admins 组决定，不支持在运营台手工调整。
          </p>
        </section>

        <section v-else class="rounded-xl border border-line bg-paper p-4">
          <h3 class="text-xs font-medium uppercase tracking-wider text-ink-faint">手工档位</h3>
          <div class="mt-3 grid gap-3 sm:grid-cols-2">
            <div>
              <label class="label" :for="`plan-sel-${detail.id}`">目标档位</label>
              <select :id="`plan-sel-${detail.id}`" v-model="planSel" class="input" :disabled="quotaBusy">
                <option value="free">Basic</option>
                <option value="premium">Plus</option>
                <option value="ultra">Pro</option>
              </select>
            </div>
            <div>
              <label class="label" :for="`plan-exp-${detail.id}`">到期日（可选）</label>
              <input
                :id="`plan-exp-${detail.id}`"
                v-model="planExpiry"
                class="input"
                type="date"
                :disabled="quotaBusy"
              >
            </div>
          </div>
          <button class="btn-ink mt-3 min-h-11" :disabled="quotaBusy || planExpiryInvalid" @click="savePlan">
            {{ savingPlan ? '应用中…' : '应用档位' }}
          </button>
          <p v-if="planExpiryInvalid" class="mt-1.5 text-2xs text-warn">到期日需是晚于今天的有效日期</p>
          <p class="mt-2 text-2xs leading-5 text-ink-faint">
            手工档位与兑换码共用合并机制，生效取最晚过期者；到期后自动回落账号组档位。
          </p>
        </section>

        <section class="grid grid-cols-3 gap-3 text-center">
          <div class="rounded-xl bg-ink/[0.03] p-3">
            <p class="font-display text-xl font-medium tabular-nums text-ink">{{ detail.usage.calls }}</p>
            <p class="mt-0.5 text-2xs text-ink-faint">调用次数</p>
          </div>
          <div class="rounded-xl bg-ink/[0.03] p-3">
            <p class="font-display text-xl font-medium tabular-nums text-ink">{{ detail.usage.units }}</p>
            <p class="mt-0.5 text-2xs text-ink-faint">AF 消耗</p>
          </div>
          <div class="rounded-xl bg-ink/[0.03] p-3">
            <p class="font-display text-xl font-medium tabular-nums text-ink">{{ detail.apiKeyCount }}</p>
            <p class="mt-0.5 text-2xs text-ink-faint">API keys</p>
          </div>
        </section>

        <section>
          <h3 class="text-xs font-medium uppercase tracking-wider text-ink-faint">兑换历史</h3>
          <p v-if="detail.redemptions.length === 0" class="mt-2 text-sm text-ink-faint">暂无兑换记录</p>
          <ul v-else class="mt-2 divide-y divide-line">
            <li v-for="(r, ri) in detail.redemptions" :key="ri" class="flex items-center justify-between gap-3 py-2.5 text-sm">
              <div class="min-w-0">
                <p class="truncate font-mono text-2xs text-ink-soft">{{ r.codeHint }}</p>
                <p class="mt-0.5 text-2xs text-ink-faint">{{ formatDateTime(r.createdAt) }}</p>
              </div>
              <span class="shrink-0 text-xs text-ink">{{ grantsLabel(r.granted) }}</span>
            </li>
          </ul>
        </section>
      </div>
    </AdminDrawer>
  </div>
</template>
