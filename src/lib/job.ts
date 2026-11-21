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

export async function fetchJob(jobId: number): Promise<JobWire> {
  return requestJson<JobWire>(`/api/v1/jobs/${jobId}`)
}

const DEFAULT_INTERVAL_MS = 1500
const DEFAULT_TIMEOUT_MS = 120_000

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
  const deadline = Date.now() + (options.timeoutMs ?? DEFAULT_TIMEOUT_MS)
  for (;;) {
    if (options.signal?.aborted) throw new ApiError('aborted', '已中止', 0)
    const job = await fetchJob(jobId)
    if (job.status === 'done') return job
    if (job.status === 'failed') throw jobError(job)
    if (Date.now() > deadline) throw new ApiError('job_timeout', `任务 ${jobId} 等待超时`, 0)
    await new Promise<void>((resolve, reject) => {
      const timer = setTimeout(resolve, intervalMs)
      options.signal?.addEventListener(
        'abort',
        () => {
          clearTimeout(timer)
          reject(new ApiError('aborted', '已中止', 0))
        },
        { once: true },
      )
    })
  }
}
