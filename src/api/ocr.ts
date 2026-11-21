import { useMock } from '@/lib/mode'
import { delay, requestJson } from './client'

const ASSETS_PATH = '/api/v1/assets'

export interface OcrAsset {
  id: number
  ocrStatus: string
}

interface OcrWire {
  status: string
  text: string | null
}

let mockAssetId = 0

export async function uploadOcrImage(file: File, signal: AbortSignal): Promise<OcrAsset> {
  if (useMock) {
    await delay()
    signal.throwIfAborted()
    return { id: ++mockAssetId, ocrStatus: 'none' }
  }

  const body = new FormData()
  body.append('file', file)
  return requestJson<OcrAsset>(ASSETS_PATH, { method: 'POST', body, signal })
}

export async function readStoredOcr(id: number, signal: AbortSignal): Promise<string> {
  if (useMock) return ''
  const result = await requestJson<OcrWire>(`${ASSETS_PATH}/${id}/ocr`, { signal })
  return result?.status === 'done' ? (result.text?.trim() ?? '') : ''
}

export async function recognizeOcrImage(
  id: number,
  idempotencyKey: string,
  signal: AbortSignal,
): Promise<string> {
  if (useMock) {
    await delay(450)
    signal.throwIfAborted()
    return '【演示识别】在日常生活中积累观察，把抽象的感受写成具体的细节。'
  }

  const result = await requestJson<OcrWire>(`${ASSETS_PATH}/${id}/ocr`, {
    method: 'POST',
    headers: { 'Idempotency-Key': idempotencyKey },
    signal,
  })
  return result?.text?.trim() ?? ''
}
