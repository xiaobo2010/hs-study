<script setup lang="ts">
import OcrInput from '@/components/OcrInput.vue'
import ChineseOvenLoader from './ChineseOvenLoader.vue'
</script>

<template>
  <OcrInput>
    <template #pending><ChineseOvenLoader compact /></template>
  </OcrInput>
</template>
