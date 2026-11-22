<script setup lang="ts">
import StudyWorkspaceHeader from '@/components/workspace/StudyWorkspaceHeader.vue'

defineProps<{
  kind: 'diagnose' | 'daily'
  eyebrow: string
  title: string
  description: string
}>()
</script>

<template>
  <StudyWorkspaceHeader
    subject="math"
    :data-kind="kind"
    :eyebrow="eyebrow"
    :title="title"
    :description="description"
    :artwork="`/workspace-art/${kind}.webp`"
  >
    <slot />
  </StudyWorkspaceHeader>
</template>
