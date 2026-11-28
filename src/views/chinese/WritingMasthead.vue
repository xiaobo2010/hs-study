<script setup lang="ts">
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'

defineProps<{
  backTo?: string
  backLabel?: string
  title: string
  description: string
  artwork: 'essay' | 'outline' | 'material'
}>()
</script>

<template>
  <StudyWorkspaceHeader
    class="mb-5"
    subject="chinese"
    :title="title"
    :description="description"
    :artwork="`/workspace-art/${artwork}.webp`"
    :back-to="backTo"
    :back-label="backLabel"
  >
    <slot />
  </StudyWorkspaceHeader>
</template>
