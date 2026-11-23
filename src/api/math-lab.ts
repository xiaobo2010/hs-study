import { ApiError, delay, requestJson } from './client'
import { useMock } from '@/lib/mode'
import type { AngleMode, PlotState } from '@/lib/math-lab'

export const MATH_LAB_PATH = '/api/v1/math/lab/ask'

export type MathLabMode = 'plot' | 'calculator'

export interface MathLabCalculatorState {
  expression: string
  angleMode: AngleMode
}

export type MathLabState = PlotState | MathLabCalculatorState

export interface MathLabAskInput {
  mode: MathLabMode
  question: string
  state: MathLabState
}

export interface MathLabAnswer {
  answer: string
  proposal?: MathLabState
}

export interface MathLabRequestOptions {
  signal?: AbortSignal
  idempotencyKey?: string
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export function validateMathLabAnswer(value: unknown): MathLabAnswer {
  if (!isRecord(value) || typeof value.answer !== 'string' || !value.answer.trim()) {
    throw new ApiError('math_lab_invalid_response', '数学实验助手返回内容不完整', 0)
  }
  if (value.proposal !== undefined && value.proposal !== null && !isRecord(value.proposal)) {
    throw new ApiError('math_lab_invalid_response', '数学实验助手建议格式不正确', 0)
  }
  return {
    answer: value.answer,
    ...(isRecord(value.proposal) ? { proposal: value.proposal as unknown as MathLabState } : {}),
  }
}

export async function askMathLab(
  input: MathLabAskInput,
  options: MathLabRequestOptions = {},
): Promise<MathLabAnswer> {
  const question = input.question.trim()
  if (!question) throw new ApiError('validation_error', '请输入要问的问题', 422)
  if (useMock) {
    await delay(420)
    if (options.signal?.aborted) throw new ApiError('aborted', '已中止', 0)
    return {
      answer:
        input.mode === 'plot'
          ? '演示模式：这是根据当前画板状态生成的示例建议，应用后只会修改本地画板。'
          : '演示模式：这是根据当前算式生成的示例解释，应用后只会修改本地计算器。',
      proposal: input.state,
    }
  }
  const response = await requestJson<unknown>(MATH_LAB_PATH, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      ...(options.idempotencyKey ? { 'Idempotency-Key': options.idempotencyKey } : {}),
    },
    signal: options.signal,
    body: JSON.stringify({ mode: input.mode, question, state: input.state }),
  })
  return validateMathLabAnswer(response)
}
