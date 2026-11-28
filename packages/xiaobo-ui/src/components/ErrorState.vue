<script setup lang="ts">
withDefaults(
  defineProps<{
    title?: string
    desc?: string
    code?: string
    retryable?: boolean
    retryText?: string
  }>(),
  { title: '出了点问题', retryable: true, retryText: '重试' },
)

const emit = defineEmits<{ retry: [] }>()
</script>

<template>
  <div role="alert" class="flex flex-col items-center justify-center px-6 py-12 text-center">
    <span class="grid h-12 w-12 place-items-center rounded-full bg-danger/[0.08]">
      <slot name="icon">
        <span class="text-lg font-semibold text-danger">!</span>
      </slot>
    </span>
    <p class="mt-4 text-lg font-medium text-ink">{{ title }}</p>
    <p v-if="desc" class="mt-1.5 max-w-sm text-sm leading-6 text-ink-soft">{{ desc }}</p>
    <code
      v-if="code"
      class="mt-2.5 rounded-sm bg-ink/[0.05] px-1.5 py-0.5 font-mono text-2xs text-ink-soft"
    >{{ code }}</code>
    <button v-if="retryable" class="btn-ghost mt-5" @click="emit('retry')">
      {{ retryText }}
    </button>
  </div>
</template>
