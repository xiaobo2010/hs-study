<script setup lang="ts">
import { computed } from 'vue'
import { useWenshuMe } from '@/views/chinese/wenshuStore'
import { legacyWritable } from './writingSpaces'

const props = withDefaults(defineProps<{ compact?: boolean }>(), { compact: false })

const { state: me, ensure, overwriteWithLocal, useRemoteDiscardLocal } = useWenshuMe()

const writable = computed(() => legacyWritable(me))

const statusText = computed(() => {
  if (me.conflict) return ''
  if (!me.loaded) return me.loading ? '正在读取旧版练习档案…' : ''
  if (me.saving || me.dirty) return '改动正在保存到旧版档案…'
  if (me.error) return ''
  return props.compact ? '已保存' : '改动已保存到旧版档案（自动保存）'
})

defineExpose({ writable })
</script>

<template>
  <div class="min-w-0">
    <p v-if="me.conflict" class="rounded-xl border-l-2 border-warn bg-warn/[0.04] p-3.5 text-sm leading-6 text-ink-soft" role="alert">
      旧版练习档案在别处更新过，保存被拦下，本地改动都还在。可以先导出备份，再决定以哪边为准：
      <span class="mt-2 flex flex-wrap gap-2">
        <button type="button" class="btn-ink h-8" @click="overwriteWithLocal">以本地为准覆盖远端</button>
        <button type="button" class="btn-ghost h-8" @click="useRemoteDiscardLocal">放弃本地改用远端</button>
      </span>
    </p>
    <template v-else>
      <p v-if="!me.loaded && me.error" class="rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger" role="alert">
        旧版练习档案读取失败：{{ me.error }}
        <button type="button" class="btn-ghost ml-2 h-8" @click="ensure()">重试</button>
      </p>
      <p v-else-if="me.loaded && me.error" class="rounded-xl border-l-2 border-danger bg-danger/[0.03] p-3.5 text-sm leading-6 text-danger" role="alert">
        旧版练习档案保存失败：{{ me.error }}。本地改动还在，修正后会继续尝试保存。
      </p>
      <p v-if="statusText" class="text-xs leading-6" :class="me.saving || me.dirty ? 'text-ink-faint' : 'text-success'" role="status">{{ statusText }}</p>
    </template>
  </div>
</template>
