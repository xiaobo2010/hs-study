import { ApiError, requestJson } from '@/api/client'

export type JobStatus = 'pending' | 'running' | 'done' | 'failed'

export interface JobWire {
  id: number
  kind: string
  status: JobStatus
  result?: Record<string, unknown> | null
  promptVersion?: string | null
  createdAt?: string
  updatedAt?: string
}

export interface JobAcceptedWire {
  jobId: number
  status: JobStatus
}

export interface PollJobOptions {
  intervalMs?: number
  timeoutMs?: number
  signal?: AbortSignal
}

export async function fetchJob(jobId: number, options: { signal?: AbortSignal } = {}): Promise<JobWire> {
  return requestJson<JobWire>(`/api/v1/jobs/${jobId}`, options.signal ? { signal: options.signal } : undefined)
}

const DEFAULT_INTERVAL_MS = 1500
const DEFAULT_TIMEOUT_MS = 120_000

function abortedError(): ApiError {
  return new ApiError('aborted', '已中止', 0)
}

function timeoutError(jobId: number): ApiError {
  return new ApiError('job_timeout', `任务 ${jobId} 等待已超时，任务可能仍在后台执行，请勿重复提交`, 0)
}

function sleep(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise<void>((resolve, reject) => {
    if (signal?.aborted) {
      reject(abortedError())
      return
    }
    const onAbort = (): void => {
      clearTimeout(timer)
      reject(abortedError())
    }
    const timer = setTimeout(() => {
      signal?.removeEventListener('abort', onAbort)
      resolve()
    }, ms)
    signal?.addEventListener('abort', onAbort, { once: true })
  })
}

export function jobError(job: JobWire): ApiError {
  const raw = (job.result ?? {})['error']
  let code = `job_failed_${job.kind}`
  let message = `任务 ${job.id} 失败（${job.kind}）`
  if (typeof raw === 'string') {
    code = raw
  } else if (raw && typeof raw === 'object') {
    const err = raw as Record<string, unknown>
    if (typeof err['code'] === 'string' && err['code'] !== '') code = err['code']
    if (typeof err['message'] === 'string' && err['message'] !== '') message = err['message']
  }
  return new ApiError(code, message, 0)
}

export async function pollJob(jobId: number, options: PollJobOptions = {}): Promise<JobWire> {
  const intervalMs = options.intervalMs ?? DEFAULT_INTERVAL_MS
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS
  const signal = options.signal
  const deadline = Date.now() + timeoutMs
  for (;;) {
    if (signal?.aborted) throw abortedError()
    const remaining = deadline - Date.now()
    if (remaining <= 0) throw timeoutError(jobId)
    const controller = new AbortController()
    let deadlineHit = false
    const onExternalAbort = (): void => controller.abort()
    signal?.addEventListener('abort', onExternalAbort)
    const timer = setTimeout(() => {
      deadlineHit = true
      controller.abort()
    }, remaining)
    let rejectGuard: ((error: unknown) => void) | null = null
    const guard = new Promise<JobWire>((_resolve, reject) => {
      rejectGuard = reject
    })
    const onGuardAbort = (): void => {
      const reject = rejectGuard
      rejectGuard = null
      if (reject === null) return
      if (signal?.aborted) reject(abortedError())
      else if (deadlineHit) reject(timeoutError(jobId))
      else reject(abortedError())
    }
    controller.signal.addEventListener('abort', onGuardAbort)
    let job: JobWire
    try {
      job = await Promise.race([fetchJob(jobId, { signal: controller.signal }), guard])
    } catch (error) {
      if (error instanceof ApiError) throw error
      if (signal?.aborted) throw abortedError()
      if (deadlineHit || Date.now() >= deadline) throw timeoutError(jobId)
      throw error
    } finally {
      clearTimeout(timer)
      controller.signal.removeEventListener('abort', onGuardAbort)
      signal?.removeEventListener('abort', onExternalAbort)
    }
    if (job.status === 'done') return job
    if (job.status === 'failed') throw jobError(job)
    const waitMs = Math.min(intervalMs, deadline - Date.now())
    if (waitMs <= 0) throw timeoutError(jobId)
    await sleep(waitMs, signal)
  }
}
