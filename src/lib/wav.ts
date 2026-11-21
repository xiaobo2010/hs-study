export const STT_SAMPLE_RATE = 16000
export const STT_MAX_SECONDS = 60
export const STT_MIN_SECONDS = 0.3

export function resampleTo16k(input: Float32Array, fromRate: number): Float32Array {
  if (input.length === 0 || fromRate === STT_SAMPLE_RATE) return input
  const step = fromRate / STT_SAMPLE_RATE
  const outLength = Math.max(1, Math.floor(input.length / step))
  const out = new Float32Array(outLength)
  for (let i = 0; i < outLength; i++) {
    const srcPos = i * step
    const i0 = Math.floor(srcPos)
    const i1 = Math.min(i0 + 1, input.length - 1)
    const frac = srcPos - i0
    out[i] = input[i0] * (1 - frac) + input[i1] * frac
  }
  return out
}

export function mergeChunks(chunks: Float32Array[], totalSamples: number): Float32Array {
  const merged = new Float32Array(totalSamples)
  let offset = 0
  for (const chunk of chunks) {
    merged.set(chunk, offset)
    offset += chunk.length
  }
  return merged
}

export function encodeWav16kMono(
  chunks: Float32Array[],
  totalSamples: number,
  fromRate: number,
  maxSeconds: number = STT_MAX_SECONDS,
): Blob {
  let merged = mergeChunks(chunks, totalSamples)
  const capSamples = Math.floor(fromRate * Math.max(0, maxSeconds))
  if (merged.length > capSamples) merged = merged.subarray(0, capSamples)
  const resampled = resampleTo16k(merged, fromRate)
  const bytesPerSample = 2
  const dataSize = resampled.length * bytesPerSample
  const buffer = new ArrayBuffer(44 + dataSize)
  const view = new DataView(buffer)
  const writeAscii = (offset: number, text: string) => {
    for (let i = 0; i < text.length; i++) view.setUint8(offset + i, text.charCodeAt(i))
  }
  writeAscii(0, 'RIFF')
  view.setUint32(4, 36 + dataSize, true)
  writeAscii(8, 'WAVE')
  writeAscii(12, 'fmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true)
  view.setUint16(22, 1, true)
  view.setUint32(24, STT_SAMPLE_RATE, true)
  view.setUint32(28, STT_SAMPLE_RATE * bytesPerSample, true)
  view.setUint16(32, bytesPerSample, true)
  view.setUint16(34, 16, true)
  writeAscii(36, 'data')
  view.setUint32(40, dataSize, true)
  let offset = 44
  for (let i = 0; i < resampled.length; i++, offset += bytesPerSample) {
    const s = Math.max(-1, Math.min(1, resampled[i]))
    view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true)
  }
  return new Blob([buffer], { type: 'audio/wav' })
}
