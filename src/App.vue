<script setup lang="ts">
import { RouterView, useRouter } from 'vue-router'
import { installPageTransition, pageLoading } from '@/layouts/pageTransition'
import { LoaderCircle } from '@lucide/vue'
import ChineseOvenLoader from '@/views/chinese/ChineseOvenLoader.vue'

installPageTransition(useRouter())
</script>

<template>
  <div class="study-route-content" :inert="pageLoading !== null" :data-loading="pageLoading !== null">
    <RouterView />
  </div>
  <div v-if="pageLoading" class="study-route-loading">
    <ChineseOvenLoader v-if="pageLoading === 'chinese'" />
    <p v-else class="flex items-center gap-2 text-sm text-ink-soft" role="status">
      <LoaderCircle class="size-5 motion-safe:animate-spin" aria-hidden="true" />正在加载页面…
    </p>
  </div>
</template>
