<script setup lang="ts">
import { computed } from 'vue'
import { ThumbsDown, ThumbsUp, Undo2 } from '@lucide/vue'
import {
  canVoteOnModel,
  canWithdrawModelRating,
  ratingReasonText,
} from './coachModelRating'
import type { CoachModelOption } from './coachControls'
import type { ModelRatingValue } from '@/types/coach'

const props = defineProps<{
  model: CoachModelOption
  busy: boolean
  error: string
}>()

const emit = defineEmits<{
  rate: [value: ModelRatingValue]
  withdraw: []
}>()

const rating = computed(() => props.model.rating)
const canVote = computed(() => canVoteOnModel(props.model))
const canWithdraw = computed(() => canWithdrawModelRating(props.model))
const reason = computed(() => ratingReasonText(rating.value?.reason ?? null))
const channel = computed(() => props.model.providerName || '未登记渠道')

function vote(value: ModelRatingValue): void {
  if (!canVote.value || props.busy) return
  emit('rate', value)
}

function withdraw(): void {
  if (!canWithdraw.value || props.busy) return
  emit('withdraw')
}
</script>

<template>
  <div class="mt-1.5 flex min-w-0 flex-wrap items-center gap-1.5 border-t border-line/70 pt-1.5 text-2xs text-ink-faint">
    <span class="max-w-[9rem] truncate" :title="`评价渠道：${channel}`">渠道 {{ channel }}</span>
    <button
      type="button"
      class="inline-flex h-7 items-center gap-1 rounded-md border px-1.5 transition-colors disabled:cursor-not-allowed disabled:opacity-50"
      :class="rating?.myRating === 'like' ? 'border-brand/40 bg-brand/[0.08] text-brand' : 'border-line text-ink-soft hover:bg-ink/[0.04]'"
      :disabled="busy || !canVote"
      :aria-pressed="rating?.myRating === 'like'"
      :aria-label="`有用，当前 ${rating?.likes ?? 0} 票`"
      :title="canVote ? '觉得这个渠道有用' : reason || '暂不可评价'"
      @click="vote('like')"
    >
      <ThumbsUp class="h-3.5 w-3.5" aria-hidden="true" />
      <span>{{ rating?.likes ?? 0 }}</span>
    </button>
    <button
      type="button"
      class="inline-flex h-7 items-center gap-1 rounded-md border px-1.5 transition-colors disabled:cursor-not-allowed disabled:opacity-50"
      :class="rating?.myRating === 'dislike' ? 'border-danger/40 bg-danger/[0.08] text-danger' : 'border-line text-ink-soft hover:bg-ink/[0.04]'"
      :disabled="busy || !canVote"
      :aria-pressed="rating?.myRating === 'dislike'"
      :aria-label="`没用，当前 ${rating?.dislikes ?? 0} 票`"
      :title="canVote ? '觉得这个渠道不好用' : reason || '暂不可评价'"
      @click="vote('dislike')"
    >
      <ThumbsDown class="h-3.5 w-3.5" aria-hidden="true" />
      <span>{{ rating?.dislikes ?? 0 }}</span>
    </button>
    <button
      v-if="canWithdraw"
      type="button"
      class="inline-flex h-7 items-center gap-1 rounded-md border border-line px-1.5 text-ink-soft transition-colors hover:bg-ink/[0.04] disabled:cursor-not-allowed disabled:opacity-50"
      :disabled="busy"
      aria-label="撤回评价"
      @click="withdraw"
    >
      <Undo2 class="h-3.5 w-3.5" aria-hidden="true" />
      <span>撤回</span>
    </button>
    <span v-if="busy" class="text-ink-faint">提交中…</span>
    <span v-else-if="error" role="alert" class="min-w-0 break-words text-danger">{{ error }}</span>
    <span v-else-if="reason" class="min-w-0 break-words" :title="reason">{{ reason }}</span>
  </div>
</template>
