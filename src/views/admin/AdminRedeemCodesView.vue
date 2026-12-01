<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import type { AdminRedeemCode, PlanKey } from '@/types/admin'
import { createRedeemCode, fetchRedeemCodes, updateRedeemCode } from '@/api/admin'
import { ApiError } from '@/api/client'
import { EmptyState, ErrorState, PageHeader, Skeleton, StatusChip } from 'xiaobo-ui'
import AdminDataTable from '@/components/admin/AdminDataTable.vue'
import OneTimeCodeDialog from '@/components/admin/OneTimeCodeDialog.vue'
import type { AdminTableColumn } from '@/components/admin/table'
import { formatDate, inputText, isExpired } from '@/components/admin/format'
import { grantsLabel } from '@/components/admin/plan'
import { pushToast } from '@/components/admin/toast'
import { useCursorList } from '@/components/admin/useCursorList'

const columns: AdminTableColumn[] = [
  { key: 'codeHint', label: '码（提示段）' },
  { key: 'grants', label: '授予' },
  { key: 'used', label: '用量', class: 'w-24' },
  { key: 'status', label: '状态', class: 'w-40' },
  { key: 'note', label: '备注', class: 'min-w-[6.5rem]' },
]

const list = useCursorList<AdminRedeemCode>((p) => fetchRedeemCodes(p))
const { rows, loading, loadingMore, loadError, moreError, hasMore, reload, loadMore } = list

const rowKey = (r: AdminRedeemCode) => String(r.id)

onMounted(() => {
  void reload()
})

function failToast(e: unknown) {
  const code = e instanceof ApiError ? `（${e.code}）` : ''
  pushToast(`操作未能完成，请稍后重试${code}`, 'error')
}

const afAmount = ref('')
const planSel = ref<PlanKey | ''>('')
const planDays = ref('')
const maxUses = ref('1')
const expiresInDays = ref('')
const note = ref('')
const minting = ref(false)

const afRaw = computed(() => inputText(afAmount.value))
const planDaysRaw = computed(() => inputText(planDays.value))
const usesRaw = computed(() => inputText(maxUses.value))
const expiryRaw = computed(() => inputText(expiresInDays.value))

const afNum = computed(() => Number(afRaw.value))
const hasAf = computed(() => afRaw.value.trim() !== '' && Number.isInteger(afNum.value) && afNum.value > 0)
const hasPlan = computed(() => planSel.value !== '')
const planDaysNum = computed(() => Number(planDaysRaw.value))
const hasPlanDays = computed(
  () => planDaysRaw.value.trim() !== '' && Number.isInteger(planDaysNum.value) && planDaysNum.value > 0,
)
const usesNum = computed(() => Number(usesRaw.value))
const usesOk = computed(() => usesRaw.value.trim() !== '' && Number.isInteger(usesNum.value) && usesNum.value >= 1)
const expiryNum = computed(() => Number(expiryRaw.value))
const expiryInvalid = computed(() => expiryRaw.value.trim() !== '' && !(Number.isInteger(expiryNum.value) && expiryNum.value > 0))
const afInvalid = computed(() => afRaw.value.trim() !== '' && !hasAf.value)
const planDaysInvalid = computed(
  () => hasPlan.value && planDaysRaw.value.trim() !== '' && !hasPlanDays.value,
)

const formInvalid = computed(
  () =>
    !((hasAf.value || hasPlan.value) && usesOk.value) ||
    afInvalid.value ||
    planDaysInvalid.value ||
    expiryInvalid.value,
)

const mintHint = computed(() => {
  if (afInvalid.value) return 'AF 需为正整数，请修正后再铸码'
  if (planDaysInvalid.value) return '档位时长需为正整数，请修正后再铸码'
  if (expiryInvalid.value) return '有效期需为正整数（天），请修正后再铸码'
  if (!usesOk.value) return '可用次数需为不小于 1 的整数'
  return 'AF 与档位至少填一项授予'
})

const minted = ref<{ code: string; item: AdminRedeemCode } | null>(null)
const mintedSummary = computed(() => (minted.value ? grantsLabel(minted.value.item.grants) : ''))

function resetForm() {
  afAmount.value = ''
  planSel.value = ''
  planDays.value = ''
  maxUses.value = '1'
  expiresInDays.value = ''
  note.value = ''
}

async function mint() {
  if (formInvalid.value || minting.value) return
  minting.value = true
  try {
    const created = await createRedeemCode({
      ...(hasAf.value ? { af: afNum.value } : {}),
      ...(planSel.value !== ''
        ? { plan: planSel.value, ...(hasPlanDays.value ? { planDays: planDaysNum.value } : {}) }
        : {}),
      maxUses: usesNum.value,
      ...(expiryRaw.value.trim() !== '' && !expiryInvalid.value ? { expiresInDays: expiryNum.value } : {}),
      ...(note.value.trim() !== '' ? { note: note.value.trim() } : {}),
    })
    minted.value = created
    resetForm()
    await reload()
  } catch (e) {
    failToast(e)
  } finally {
    minting.value = false
  }
}

function closeMinted() {
  minted.value = null
}

const togglingId = ref<number | null>(null)

function rowExpired(row: AdminRedeemCode) {
  return isExpired(row.expiresAt)
}

function statusChip(row: AdminRedeemCode): { tone: 'neutral' | 'success' | 'warn' | 'danger'; label: string } {
  if (rowExpired(row)) return { tone: 'neutral', label: '已过期' }
  if (!row.enabled) return { tone: 'neutral', label: '已停用' }
  if (row.usedCount >= row.maxUses) return { tone: 'warn', label: '已用尽' }
  return { tone: 'success', label: '启用中' }
}

async function toggle(row: AdminRedeemCode) {
  if (rowExpired(row)) return
  togglingId.value = row.id
  try {
    await updateRedeemCode(row.id, { enabled: !row.enabled })
    row.enabled = !row.enabled
    pushToast(row.enabled ? '兑换码已启用' : '兑换码已停用，已兑出的不受影响')
  } catch (e) {
    failToast(e)
  } finally {
    togglingId.value = null
  }
}
</script>

<template>
  <div>
    <PageHeader
      eyebrow="运营台"
      title="兑换码"
      desc="铸出的码哈希入库，明文只出现一次；支持 AF 充值、档位提升或两者同时。"
    />

    <div class="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,360px)_minmax(0,1fr)]">
      <form class="card h-fit p-4 md:p-5" @submit.prevent="mint">
        <h2 class="font-display text-lg font-medium text-ink">铸码</h2>
        <p class="mt-1 text-2xs leading-5 text-ink-faint">至少填一项授予；码格式 STAIRS-XXXXXXXX-XXXXXXXX。</p>

        <div class="mt-4 space-y-4">
          <div>
            <label class="label" for="mint-af">AF 充值（当月加成，可选）</label>
            <input id="mint-af" v-model="afAmount" class="input" type="number" min="1" step="1" inputmode="numeric" placeholder="如 50">
          </div>

          <div>
            <label class="label" for="mint-plan">档位提升（可选）</label>
            <select id="mint-plan" v-model="planSel" class="input">
              <option value="">不提升档位</option>
              <option value="premium">Plus</option>
              <option value="ultra">Pro</option>
            </select>
          </div>

          <div v-if="planSel">
            <label class="label" for="mint-plan-days">档位时长（天，留空为长期）</label>
            <input id="mint-plan-days" v-model="planDays" class="input" type="number" min="1" step="1" inputmode="numeric" placeholder="如 30">
          </div>

          <div>
            <label class="label" for="mint-uses">可用次数</label>
            <input id="mint-uses" v-model="maxUses" class="input" type="number" min="1" step="1" inputmode="numeric">
          </div>

          <div>
            <label class="label" for="mint-expiry">码有效期（天，留空为永不过期）</label>
            <input id="mint-expiry" v-model="expiresInDays" class="input" type="number" min="1" step="1" inputmode="numeric" placeholder="如 14">
          </div>

          <div>
            <label class="label" for="mint-note">备注（可选）</label>
            <input id="mint-note" v-model="note" class="input" type="text" maxlength="80" placeholder="如：线下市集 · 3 月">
          </div>
        </div>

        <button type="submit" class="btn-ink mt-5 min-h-11 w-full" :disabled="minting || formInvalid">
          {{ minting ? '铸码中…' : '铸出兑换码' }}
        </button>
        <p v-if="formInvalid" class="mt-2 text-2xs text-warn">{{ mintHint }}</p>
      </form>

      <div class="card min-w-0 p-4 md:p-5">
        <div class="flex items-baseline justify-between gap-3">
          <h2 class="font-display text-lg font-medium text-ink">码列表</h2>
          <p class="text-2xs text-ink-faint">按提示段辨认，明文不可再查</p>
        </div>
        <div class="mt-4">
          <Transition name="study-load" mode="out-in">
          <Skeleton v-if="loading" :lines="4" />
          <ErrorState v-else-if="loadError" desc="兑换码列表暂时拉取失败。" @retry="reload" />
          <EmptyState v-else-if="rows.length === 0" title="还没有兑换码" desc="在左侧铸出第一张码，明文会在弹窗里出现一次。" />
          <AdminDataTable
            v-else
            :columns="columns"
            :rows="rows"
            :row-key="rowKey"
            label="兑换码列表"
            :has-more="hasMore"
            :loading-more="loadingMore"
            @load-more="loadMore"
          >
            <template #cell-codeHint="{ row }">
              <div class="min-w-0">
                <p class="whitespace-nowrap font-mono text-2xs tabular-nums text-ink-soft">{{ row.codeHint }}</p>
                <p class="mt-0.5 whitespace-nowrap text-2xs text-ink-faint">
                  {{ row.expiresAt ? `至 ${formatDate(row.expiresAt)}` : '长期有效' }}
                </p>
                <p class="whitespace-nowrap text-2xs text-ink-faint">铸于 {{ formatDate(row.createdAt) }}</p>
              </div>
            </template>
            <template #cell-grants="{ row }">
              <span class="text-sm text-ink">{{ grantsLabel(row.grants) }}</span>
            </template>
            <template #cell-used="{ row }">
              <span class="tabular-nums text-ink-soft">{{ row.usedCount }} / {{ row.maxUses }}</span>
            </template>
            <template #cell-status="{ row }">
              <div class="flex flex-nowrap items-center gap-2 whitespace-nowrap">
                <StatusChip :tone="statusChip(row).tone" :label="statusChip(row).label" dot />
                <button
                  v-if="!rowExpired(row)"
                  class="btn-ghost min-h-11 whitespace-nowrap px-3"
                  :disabled="togglingId === row.id"
                  @click="toggle(row)"
                >
                  {{ togglingId === row.id ? '…' : row.enabled ? '停用' : '启用' }}
                </button>
              </div>
            </template>
            <template #cell-note="{ row }">
              <span class="text-ink-soft">{{ row.note || '—' }}</span>
            </template>
          </AdminDataTable>
          </Transition>
          <p v-if="moreError" class="mt-3 text-center text-xs text-danger">加载下一页失败，可再点一次「加载更多」</p>
        </div>
      </div>
    </div>

    <OneTimeCodeDialog
      :code="minted?.code ?? ''"
      :summary="mintedSummary"
      @close="closeMinted"
    />
  </div>
</template>
