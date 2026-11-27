import { useCoachStore } from '@/stores/coach'
import { AI_PROMPT_LIMIT, planCoachPrompt } from './wenshuAi'
import { showToast } from './wenshuStore'

export const COACH_INPUT_MAX = AI_PROMPT_LIMIT

export interface CoachAskResult {
  sent: boolean
  truncated: boolean
  chars: number
  referenceTruncated?: boolean
}

interface BoundedAsk {
  title: string
  source: string
  context: string
  instruction: string
  bodyLabel: string
  body: string
  reference?: string
  referenceLabel?: string
  overLimitAdvice: string
}

function open(payload: { title: string; source: string; content: string; prompt: string }): void {
  void useCoachStore().openWithContext(
    { subject: 'chinese', title: payload.title.slice(0, 80), source: payload.source, content: payload.content.slice(0, 2000) },
    payload.prompt,
  )
}

function sendBounded(ask: BoundedAsk): CoachAskResult {
  const body = ask.body.trim()
  const chars = body.length
  const plan = planCoachPrompt({
    instruction: ask.instruction,
    bodyLabel: ask.bodyLabel,
    body,
    reference: ask.reference,
    referenceLabel: ask.referenceLabel,
  })
  if (plan.needsConfirm) {
    const ok = window.confirm(
      `${ask.bodyLabel}共 ${chars} 字，超过 AI 对话单条 ${COACH_INPUT_MAX} 字上限。\n\n`
      + `${ask.overLimitAdvice}\n\n`
      + `若仍要在对话里发，只发送前 ${plan.bodySent} 字（后段不含，AI 不会看到）。`
      + `${plan.referenceTruncated ? '机器参考也会按上限截短，并在消息里注明省略部分。' : ''}\n\n`
      + `确认发送前 ${plan.bodySent} 字？取消则先精简内容。`,
    )
    if (!ok) return { sent: false, truncated: false, chars }
  }
  const sentBody = body.slice(0, plan.bodySent)
  open({
    title: ask.title,
    source: ask.source,
    content: `${ask.bodyLabel}：\n${sentBody}`,
    prompt: plan.prompt,
  })
  if (plan.bodyTruncated) showToast(`已发送前 ${plan.bodySent} 字（全文 ${chars} 字），后段未包含`)
  else if (plan.referenceTruncated) showToast(`机器参考已按上限截短（${plan.referenceSent}/${plan.referenceTotal} 字），原文完整`)
  return { sent: true, truncated: plan.bodyTruncated, chars, referenceTruncated: plan.referenceTruncated }
}

export function askCoachCompose(claim: string, cardSummary: string, filled: string, gaps: string[], source: string): CoachAskResult {
  return sendBounded({
    title: '配段补写',
    source,
    context: `${claim}\n${cardSummary}`,
    instruction: `我在写一个高中议论文的议论段，围绕观点—论据—分析展开。缺这几环：${gaps.join('、') || '不缺环，请整体润色'}。请直接写出缺环的完整句子，风格与已有句子一致、能接上素材内容，不要编造素材里没有的事实。写完把整段连起来给我一遍。`,
    bodyLabel: '分论点·素材·已成句',
    body: `分论点：${claim}\n素材内容：${cardSummary}\n已有句子：${filled || '（暂无）'}`,
    overLimitAdvice: '素材内容过长会挤掉你自己的句子：可以只留与分论点相关的部分再试。',
  })
}

export function askCoachStructure(text: string, source: string): CoachAskResult {
  return sendBounded({
    title: '结构点评',
    source,
    context: text,
    instruction: '请仅按高中议论文标准点评，围绕观点—论据—分析展开，不要按记叙文标准要求。直接给出完整点评，不要分步引导。请检查这篇的结构（开头、分论点层次、辩证、收束各承担了什么）、段落功能是否重复或缺失，并给出可执行的调整顺序，控制在 200 字内。',
    bodyLabel: '待点评文稿',
    body: text,
    overLimitAdvice: '全文结构点评建议走「送去作文批改」：那里按全文逐段批改和评分，不受这条字数限制。若只想看局部结构，请自己截取相关几段再来。',
  })
}

export function askCoachImitate(passageText: string, frame: string, draft: string, source: string): CoachAskResult {
  return sendBounded({
    title: '语段仿写批改',
    source,
    context: `${passageText}\n${draft}`,
    instruction: '我按骨架仿写了一段高中议论文。请直接给出完整批改，不要分步引导：先指出我的仿写在论据与观点的证明关系、条件交代或概念界定上的一个差距，再给我一版更好的仿写（保留我自己的观点与材料，不要换成原段的人物），150 字内。不把句式对仗当作质量要求。',
    bodyLabel: '原段·骨架·我的仿写',
    body: `原段：${passageText}\n骨架：${frame}\n我的仿写：\n${draft}`,
    overLimitAdvice: '原段加仿写过长：可以只留骨架和你的仿写，或先精简仿写。',
  })
}

export function askCoachEssay(topicText: string, text: string, source: string): CoachAskResult {
  return sendBounded({
    title: '作文构思与修改',
    source,
    context: `${topicText}\n${text}`,
    instruction: '请仅按高中议论文标准，围绕观点—论据—分析检查这篇的构思，不要按记叙文标准要求；先给一个可以自己修改的方向，不用逐段精批（全文逐段批改请走「作文批改」）。',
    bodyLabel: '题目与习作草稿',
    body: `作文题目与要求：${topicText.trim() || '未填写'}\n习作草稿：\n${text}`,
    overLimitAdvice: '全文构思检查建议走「送去作文批改」：那里按全文逐段批改和评分，不受这条字数限制。',
  })
}

export function askCoachPolish(topicText: string, text: string, source: string): CoachAskResult {
  return sendBounded({
    title: '全文润色',
    source,
    context: `${topicText}\n${text}`,
    instruction: '请仅按高中议论文标准润色这篇习作，直接给出润色后的成品，不要只给修改建议、不要分步引导。注意：如果下面带「只发送前 N 字」的截断说明，说明你看到的只是片段——那就做局部润色，只改这段，成品前先注明「局部润色稿（只覆盖发送部分）」，不要声称是全文成品；没有截断说明才按完整全文交付。要求：保留我的中心论点、分论点层次、材料与段落结构，不新增我没有写过的事实；只做表达层提升——删口语和套话、拆长句、修搭配不当与成分残缺、让句间衔接顺一些，判断保持准确，不必刻意对举。成品之后用不超过 3 条短句说明主要改动。',
    bodyLabel: '题目与习作草稿',
    body: `作文题目与要求：${topicText.trim() || '未填写'}\n习作草稿：\n${text}`,
    overLimitAdvice: '全文润色建议一次 2000 字以内：更长的全文请走「AI 点评」按全文逐段批改（不受这条限制），或精简后再润色。截断发送时教练只能做局部润色。',
  })
}
