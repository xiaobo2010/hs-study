export interface DiffChar {
  char: string
  kind: 'ok' | 'wrong' | 'miss' | 'extra'
  expected?: string
}

// 逐字 LCS 对比：不匹配段内按位配对（错字），配不上的答案侧记漏字、作答侧记多字，
// 与 backend/app/core/text.py 的 lcs_diff/_pair_block 语义一致
export function diffChars(answer: string, input: string): DiffChar[] {
  const n = answer.length
  const m = input.length
  const dp: number[][] = Array.from({ length: n + 1 }, () => new Array(m + 1).fill(0))
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      dp[i][j] = answer[i] === input[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1])
    }
  }
  const out: DiffChar[] = []
  let pendingAnswer: string[] = []
  let pendingInput: string[] = []
  const flush = () => {
    const len = Math.max(pendingAnswer.length, pendingInput.length)
    for (let k = 0; k < len; k++) {
      if (k < pendingAnswer.length && k < pendingInput.length) {
        out.push({ char: pendingInput[k], kind: 'wrong', expected: pendingAnswer[k] })
      } else if (k < pendingAnswer.length) {
        out.push({ char: pendingAnswer[k], kind: 'miss' })
      } else {
        out.push({ char: pendingInput[k], kind: 'extra' })
      }
    }
    pendingAnswer = []
    pendingInput = []
  }
  let i = 0
  let j = 0
  while (i < n && j < m) {
    if (answer[i] === input[j]) {
      flush()
      out.push({ char: input[j], kind: 'ok' })
      i++
      j++
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      pendingAnswer.push(answer[i])
      i++
    } else {
      pendingInput.push(input[j])
      j++
    }
  }
  while (i < n) {
    pendingAnswer.push(answer[i])
    i++
  }
  while (j < m) {
    pendingInput.push(input[j])
    j++
  }
  flush()
  return out
}

export function countDiffKinds(diff: DiffChar[]) {
  let wrong = 0
  let miss = 0
  let extra = 0
  for (const d of diff) {
    if (d.kind === 'wrong') wrong++
    if (d.kind === 'miss') miss++
    if (d.kind === 'extra') extra++
  }
  return { wrong, miss, extra }
}
