import type { LocationQuery, LocationQueryRaw } from 'vue-router'

/**
 * 写作复盘的 query 契约（只扩展 ?w=recap 深链，不新增路由）：
 *
 * - `/chinese/composition?w=recap`                    复盘任务首页
 * - `/chinese/composition?w=recap&task=review`        输入原文、生成 AI 复盘（含会话历史）
 * - `/chinese/composition?w=recap&task=language`      语言诊断、修改稿与采纳
 * - `/chinese/composition?w=recap&task=structure`     结构导图与 AI 点评
 * - `/chinese/composition?w=recap&task=materials`     素材核对
 * - `/chinese/composition?w=recap&task=save`          摘句、存入语段/素材库/范文库
 *
 * `from` 继续表示复盘来源（pass:/question:/practice:/langup: 等），进入任务页和
 * 返回复盘首页都必须原样保留。未知 task 按复盘首页处理，不做猜测跳转。
 */

export const RECAP_ENTRY_PATH = '/chinese/composition'
export const RECAP_TASK_QUERY_KEY = 'task'

export type RecapTaskKey = 'review' | 'language' | 'structure' | 'materials' | 'save'
export type RecapTaskIcon = 'sparkles' | 'scan' | 'blocks' | 'library' | 'bookmark'

export interface RecapTask {
  key: RecapTaskKey
  title: string
  desc: string
  icon: RecapTaskIcon
}

export const RECAP_TASKS: readonly RecapTask[] = [
  {
    key: 'review',
    title: 'AI 复盘',
    desc: '输入或带入原文，生成结构＋语言复盘；会话历史也在这里。',
    icon: 'sparkles',
  },
  {
    key: 'language',
    title: '语言诊断',
    desc: '看句式、用词、衔接与语病；修改稿确认后才采纳。',
    icon: 'scan',
  },
  {
    key: 'structure',
    title: '结构导图',
    desc: '按文章实际结构拆解，逐节点请 AI 点评。',
    icon: 'blocks',
  },
  {
    key: 'materials',
    title: '素材核对',
    desc: '核对素材与段落匹配；只作参考，不会自动入库。',
    icon: 'library',
  },
  {
    key: 'save',
    title: '摘句与入库',
    desc: '保存金句到语段或素材库，也可存入我的范文库。',
    icon: 'bookmark',
  },
]

const RECAP_TASK_ALIASES: Record<string, RecapTaskKey> = {
  ai: 'review',
  full: 'review',
  overview: 'review',
  diagnosis: 'language',
  diagnose: 'language',
  revision: 'language',
  revise: 'language',
  rewrite: 'language',
  outline: 'structure',
  mindmap: 'structure',
  framework: 'structure',
  parse: 'structure',
  material: 'materials',
  quote: 'save',
  quotes: 'save',
  library: 'save',
  essay: 'save',
  archive: 'save',
}

export function normalizeRecapTask(value: unknown): RecapTaskKey | null {
  if (typeof value !== 'string') return null
  const key = value.trim().toLowerCase()
  if (!key) return null
  if (RECAP_TASKS.some((task) => task.key === key)) return key as RecapTaskKey
  return Object.prototype.hasOwnProperty.call(RECAP_TASK_ALIASES, key) ? RECAP_TASK_ALIASES[key] : null
}

export function recapTaskFromQuery(query: LocationQuery | Record<string, unknown> | null | undefined): RecapTaskKey | null {
  if (!query) return null
  return normalizeRecapTask((query as Record<string, unknown>)[RECAP_TASK_QUERY_KEY])
}

export function findRecapTask(value: unknown): RecapTask | null {
  const key = normalizeRecapTask(value)
  return key ? RECAP_TASKS.find((task) => task.key === key) ?? null : null
}

export function recapTaskTitle(value: unknown): string {
  return findRecapTask(value)?.title ?? '写作复盘'
}

/** 生成任务页深链；传入当前 query 时会保留 from 等来源信息。 */
export function recapTaskHref(
  task: RecapTaskKey | null | undefined,
  extra: LocationQuery | LocationQueryRaw | null | undefined = {},
): { path: string; query: LocationQueryRaw } {
  const query: LocationQueryRaw = { ...(extra ?? {}) }
  delete query[RECAP_TASK_QUERY_KEY]
  query.w = 'recap'
  if (task) query[RECAP_TASK_QUERY_KEY] = task
  return { path: RECAP_ENTRY_PATH, query }
}

/** 返回复盘任务首页：只去掉 task，保留 w=recap 与 from。 */
export function recapEntryHref(
  extra: LocationQuery | LocationQueryRaw | null | undefined = {},
): { path: string; query: LocationQueryRaw } {
  return recapTaskHref(null, extra)
}

/** 全局壳层返回按钮可直接复用：task 页回到复盘首页，其余 query 原样保留。 */
export function recapBackTarget(
  query: LocationQuery | Record<string, unknown> | null | undefined,
): { path: string; query: LocationQueryRaw } {
  const out: LocationQueryRaw = {}
  for (const [key, value] of Object.entries(query ?? {})) {
    if (key === 'w' || key === RECAP_TASK_QUERY_KEY) continue
    out[key] = value as LocationQueryRaw[string]
  }
  out.w = 'recap'
  return { path: RECAP_ENTRY_PATH, query: out }
}

export const RECAP_BACK_LABEL = '返回写作复盘'

export function isRecapTaskQuery(query: LocationQuery | Record<string, unknown> | null | undefined): boolean {
  return recapTaskFromQuery(query) !== null
}
