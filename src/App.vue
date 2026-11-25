<script setup lang="ts">
import { RouterView, useRouter } from 'vue-router'
import { installPageTransition, pageTransitionName } from '@/layouts/pageTransition'

installPageTransition(useRouter())
</script>

<template>
  <RouterView v-slot="{ Component }">
    <Transition :name="pageTransitionName" mode="out-in">
      <component :is="Component" />
    </Transition>
  </RouterView>
</template>
