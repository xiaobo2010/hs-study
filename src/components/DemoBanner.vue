<script setup lang="ts">
import { CircleAlert, FlaskConical } from 'lucide-vue-next'
import { useMock } from '@/lib/mode'
import { unwired } from '@/lib/unwired'
</script>

<template>
  <div
    v-if="useMock"
    class="mb-4 flex items-center gap-2.5 rounded-xl border border-warn/30 bg-warn/[0.08] px-4 py-3 text-[14px] leading-6 text-warn"
    role="status"
  >
    <FlaskConical class="h-4 w-4 shrink-0" />
    <p>演示数据 · 未连接后端</p>
  </div>
  <div
    v-else-if="unwired.active"
    class="mb-4 flex items-start gap-2.5 rounded-xl border border-danger/30 bg-danger/[0.06] px-4 py-3 text-[14px] leading-6 text-danger"
    role="alert"
  >
    <CircleAlert class="mt-1 h-4 w-4 shrink-0" />
    <p>部分学习模块尚未接入后端，相关内容暂不可用（未接入）。</p>
  </div>
</template>
