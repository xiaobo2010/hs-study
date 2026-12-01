<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ChevronLeft, ChevronRight, Fuel, Hash } from '@lucide/vue'
import type { AdminUsageSummary, AdminUsageUserRow } from '@/types/admin'
import { fetchAdminUsage } from '@/api/admin'
import { EmptyState, ErrorState, PageHeader, Skeleton } from 'xiaobo-ui'
import AdminDataTable from '@/components/admin/AdminDataTable.vue'
import { periodLabel, periodOf, shiftPeriod } from '@/components/admin/format'

const currentPeriod = periodOf(new Date())
const period = ref(currentPeriod)
const summary = ref<AdminUsageSummary | null>(null)
const loading = ref(true)
const error = ref(false)
let seq = 0

async function load() {
  const token = ++seq
  loading.value = true
  error.value = false
  try {
    const s = await fetchAdminUsage(period.value)
    if (token !== seq) return
    summary.value = s
  } catch {
    if (token === seq) error.value = true
  } finally {
    if (token === seq) loading.value = false
  }
}

onMounted(() => {
  void load()
})

const canForward = computed(() => period.value < currentPeriod)

function shift(delta: number) {
  period.value = shiftPeriod(period.value, delta)
  void load()
}

const userColumns = [
  { key: 'username', label: '用户' },
  { key: 'calls', label: '调用' },
  { key: 'af', label: 'AF' },
]

const userRowKey = (u: AdminUsageUserRow) => String(u.userId)

function endpointShare(units: number): number {
  const total = summary.value?.totals.units ?? 0
  if (!(units > 0) || total <= 0) return 0
  return Math.max(2, Math.round((units / total) * 100))
}
</script>

<template>
  <div>
    <PageHeader
      eyebrow="运营台"
      title="用量大盘"
      desc="按月查看 AF 消耗、调用次数与端点分布；池余量为上游成本视角，可能暂缺。"
    />

    <div class="mb-4 flex items-center gap-2">
      <button class="btn-ghost min-h-11 px-3" aria-label="上一月" @click="shift(-1)">
        <ChevronLeft class="h-4 w-4" aria-hidden="true" />
      </button>
      <span class="min-w-32 text-center text-sm font-medium tabular-nums text-ink" aria-live="polite">
        {{ periodLabel(period) }}
      </span>
      <button class="btn-ghost min-h-11 px-3" :disabled="!canForward" aria-label="下一月" @click="shift(1)">
        <ChevronRight class="h-4 w-4" aria-hidden="true" />
      </button>
    </div>

    <Transition name="study-load" mode="out-in">
    <div v-if="loading" class="space-y-4">
      <Skeleton variant="block" />
      <Skeleton :lines="4" />
    </div>
    <ErrorState v-else-if="error" desc="用量数据暂时拉取失败。" @retry="load" />
    <div v-else-if="summary" class="space-y-4">
      <div class="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <div class="card p-4">
          <span class="grid h-8 w-8 place-items-center rounded-lg bg-brand/[0.07]">
            <Fuel class="h-4 w-4 text-brand" aria-hidden="true" />
          </span>
          <p class="mt-2.5 font-display text-3xl font-medium tabular-nums text-ink">
            {{ summary.totals.units.toLocaleString('zh-CN') }}
          </p>
          <p class="text-[15px] text-ink-soft">月度 AF 消耗</p>
        </div>
        <div class="card p-4">
          <span class="grid h-8 w-8 place-items-center rounded-lg bg-math/[0.07]">
            <Hash class="h-4 w-4 text-math" aria-hidden="true" />
          </span>
          <p class="mt-2.5 font-display text-3xl font-medium tabular-nums text-ink">
            {{ summary.totals.calls.toLocaleString('zh-CN') }}
          </p>
          <p class="text-[15px] text-ink-soft">AI 调用次数</p>
        </div>
        <div class="card p-4">
          <span class="grid h-8 w-8 place-items-center rounded-lg bg-ink/[0.05]">
            <Fuel class="h-4 w-4 text-ink-soft" aria-hidden="true" />
          </span>
          <p class="mt-2.5 font-display text-xl font-medium text-ink-faint">暂不提供</p>
          <p class="text-[15px] text-ink-soft">AF 池余量</p>
          <p class="mt-1 text-2xs text-ink-faint">后端 /admin/usage/summary 未提供全局池/成本数据</p>
        </div>
      </div>

      <div class="card p-4 md:p-5">
        <h2 class="font-display text-lg font-medium text-ink">按端点分布</h2>
        <EmptyState v-if="summary.byEndpoint.length === 0" title="本月暂无调用" desc="有 AI 调用后，这里会显示各端点的 AF 消耗分布。" />
        <ul v-else class="mt-4 space-y-4">
          <li v-for="ep in summary.byEndpoint" :key="ep.endpoint">
            <div class="flex items-baseline justify-between gap-3">
              <span class="min-w-0 truncate font-mono text-xs text-ink-soft">{{ ep.endpoint }}</span>
              <span class="shrink-0 tabular-nums text-sm text-ink">
                {{ ep.units.toLocaleString('zh-CN') }} AF
                <span class="text-2xs text-ink-faint">（{{ ep.calls.toLocaleString('zh-CN') }} 次）</span>
              </span>
            </div>
            <div class="mt-1.5 h-1.5 overflow-hidden rounded-full bg-ink/[0.06]">
              <div class="h-full rounded-full bg-brand" :style="{ width: `${endpointShare(ep.units)}%` }" />
            </div>
          </li>
        </ul>
      </div>

      <div class="card p-4 md:p-5">
        <h2 class="font-display text-lg font-medium text-ink">用户排行</h2>
        <EmptyState v-if="summary.topUsers.length === 0" title="本月暂无活跃用户" />
        <div v-else class="mt-4">
          <AdminDataTable
            :columns="userColumns"
            :rows="summary.topUsers"
            :row-key="userRowKey"
            label="用户用量排行"
          >
            <template #cell-username="{ row }">
              <span class="font-medium text-ink">{{ row.username }}</span>
            </template>
            <template #cell-calls="{ row }">
              <span class="tabular-nums text-ink-soft">{{ row.calls.toLocaleString('zh-CN') }}</span>
            </template>
            <template #cell-af="{ row }">
              <span class="tabular-nums font-medium text-ink">{{ row.units.toLocaleString('zh-CN') }}</span>
            </template>
          </AdminDataTable>
        </div>
      </div>
    </div>
    </Transition>
  </div>
</template>
