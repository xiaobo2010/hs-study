import { reactive } from 'vue'

// 真实模式下某学习域函数抛出 not_wired 后置位，由 DemoBanner 统一展示「未接入」状态
export const unwired = reactive<{ active: boolean }>({ active: false })

export function markUnwired(): void {
  if (!unwired.active) unwired.active = true
}
