<script setup lang="ts">
import { useRouter } from 'vue-router'
import { Home, PenLine } from '@lucide/vue'
import { goW } from './wenshuNav'
import OvenLoader from './OvenLoader.vue'

defineProps<{
  loading?: boolean
  error?: string
  empty?: boolean
  emptyTitle?: string
  emptyText?: string
}>()

defineEmits<{ retry: [] }>()

const router = useRouter()
</script>

<template>
  <div v-if="loading" class="card p-4">
    <OvenLoader label="正在加载作文书库…" />
  </div>
  <div v-else-if="error" class="card border-danger/30 p-5" role="alert">
    <p class="font-display text-lg font-medium text-ink">作文书库暂时连不上</p>
    <p class="mt-1.5 text-sm leading-6 text-ink-soft">书库加载失败，批改、大纲、片段修改仍可用</p>
    <div class="mt-3.5 flex flex-wrap gap-2">
      <button type="button" class="btn-ink h-9" @click="$emit('retry')">重试</button>
      <button type="button" class="btn-ghost h-9" @click="goW(router, 'home')"><Home class="h-4 w-4" aria-hidden="true" />返回工作台</button>
      <RouterLink to="/chinese/composition/essay" class="btn-ghost h-9"><PenLine class="h-4 w-4" aria-hidden="true" />去写作文</RouterLink>
    </div>
    <details class="mt-3 text-xs leading-6 text-ink-faint">
      <summary class="cursor-pointer">诊断详情</summary>
      <p class="mt-1.5 break-words">作文书库加载失败：{{ error }}</p>
    </details>
  </div>
  <div v-else-if="empty" class="card p-8 text-center">
    <p class="font-display text-lg text-ink">{{ emptyTitle || '这里还是空的' }}</p>
    <p v-if="emptyText" class="mx-auto mt-2 max-w-md break-words text-sm leading-6 text-ink-faint">{{ emptyText }}</p>
    <div class="mt-4 flex flex-wrap justify-center gap-2">
      <slot name="actions" />
      <button type="button" class="btn-ghost h-9" @click="goW(router, 'home')">返回工作台</button>
    </div>
  </div>
</template>
