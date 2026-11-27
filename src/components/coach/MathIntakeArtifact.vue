<script setup lang="ts">
import { computed } from 'vue'
import { Download, ExternalLink, FileText, ImageOff, ScanText } from 'lucide-vue-next'
import { RouterLink } from 'vue-router'
import { intakeDownloadPath } from '@/api/mathIntake'
import { draftStatusLabel } from '@/views/math/mathIntake'
import type { CoachMathBankDraftArtifact, CoachWebCaptureArtifact } from '@/types/coach'

const props = defineProps<{ artifact: CoachWebCaptureArtifact | CoachMathBankDraftArtifact }>()

const isCapture = computed(() => props.artifact.type === 'web_capture')

const captureStatusText = computed(() => {
  if (props.artifact.type !== 'web_capture') return ''
  if (props.artifact.extractionStatus === 'ready') return '文字已提取'
  if (props.artifact.extractionStatus === 'needs_ocr') return '需要识别才能出文字，现在没有文字内容'
  return '无法提取文字，只保存了原文件'
})

const captureHint = computed(() => {
  if (props.artifact.type !== 'web_capture' || props.artifact.extractionStatus !== 'needs_ocr') return ''
  return props.artifact.mime.startsWith('image/')
    ? '图片可在工作台点「识别图片文字」提取内容。'
    : '扫描版 PDF 不做整本识别：请把需要的页截图后作为图片上传，再识别文字。'
})
</script>

<template>
  <div class="px-3 py-2.5">
    <template v-if="isCapture && artifact.type === 'web_capture'">
      <p class="flex items-center gap-1.5 text-2xs text-ink-faint">
        <ImageOff v-if="artifact.extractionStatus !== 'ready'" class="h-3 w-3 shrink-0 text-warn" aria-hidden="true" />
        <ScanText v-else class="h-3 w-3 shrink-0 text-math" aria-hidden="true" />
        {{ captureStatusText }}
      </p>
      <p class="mt-1 break-all text-2xs text-ink-faint">
        {{ artifact.mime }} · 文字 {{ artifact.textLength }} 字符{{ artifact.truncated ? ' · 已截断' : '' }} · 指纹 {{ (artifact.sha256 || '').slice(0, 12) || '（缺）' }}
      </p>
      <p v-if="captureHint" class="mt-1 text-2xs leading-5 text-warn">{{ captureHint }}</p>
      <p v-if="artifact.url" class="mt-1 break-all text-2xs text-ink-soft">{{ artifact.url }}</p>
      <div class="mt-2 flex flex-wrap items-center gap-2">
        <a
          class="inline-flex min-h-9 items-center gap-1 rounded-full border border-line px-3 text-2xs text-ink transition-colors hover:border-math/40"
          :href="intakeDownloadPath(artifact.captureId)"
          download
        >
          <Download class="h-3 w-3" aria-hidden="true" /> 下载原文件（私有）
        </a>
        <RouterLink
          class="inline-flex min-h-9 items-center gap-1 rounded-full border border-line px-3 text-2xs text-ink transition-colors hover:border-math/40"
          :to="{ path: '/math/bank/intake', query: { captureId: String(artifact.captureId) } }"
        >
          <ExternalLink class="h-3 w-3" aria-hidden="true" /> 在工作台打开
        </RouterLink>
      </div>
    </template>

    <template v-else-if="artifact.type === 'math_bank_draft'">
      <p class="flex flex-wrap items-center gap-2 text-2xs text-ink-faint">
        <FileText class="h-3 w-3 shrink-0 text-math" aria-hidden="true" />
        {{ artifact.recordCount }} 题
        <span class="rounded-full border border-line px-2 py-0.5">{{ draftStatusLabel(artifact.status) }}</span>
      </p>
      <p class="mt-1 text-2xs leading-5 text-warn">候选草稿，还没有进题库；答案、分值未知的一律留空。</p>
      <div class="mt-2">
        <RouterLink
          class="btn-ghost inline-flex min-h-9 items-center gap-1 px-3 text-xs"
          :to="{ path: '/math/bank/intake', query: { draftId: String(artifact.draftId) } }"
        >
          查看与复核
        </RouterLink>
      </div>
    </template>
  </div>
</template>
