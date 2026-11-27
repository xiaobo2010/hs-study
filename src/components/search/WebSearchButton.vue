<script setup lang="ts">
import { ref } from 'vue'
import { Globe } from 'lucide-vue-next'
import WebSearchDialog from './WebSearchDialog.vue'
import type { SourceSaveTarget } from './sourceSave'

withDefaults(defineProps<{
  attachable?: boolean
  defaultTarget?: SourceSaveTarget
  compact?: boolean
}>(), {
  attachable: false,
  defaultTarget: 'library',
  compact: false,
})

const emit = defineEmits<{ attach: [text: string, accept: (ok: boolean) => void] }>()

const open = ref(false)

function onAttach(text: string, accept: (ok: boolean) => void): void {
  emit('attach', text, accept)
}
</script>

<template>
  <button
    v-if="compact"
    type="button"
    class="grid h-10 w-10 shrink-0 place-items-center rounded-lg border border-line bg-surface text-ink-soft transition-colors hover:bg-ink/[0.04] hover:text-ink"
    aria-label="联网搜索"
    title="联网搜索"
    @click="open = true"
  >
    <Globe class="h-5 w-5" aria-hidden="true" />
  </button>
  <button v-else type="button" class="btn-ghost h-10" @click="open = true">
    <Globe class="h-4 w-4" aria-hidden="true" />联网搜索
  </button>
  <WebSearchDialog
    v-if="open"
    :attachable="attachable"
    :default-target="defaultTarget"
    @close="open = false"
    @attach="onAttach"
  />
</template>
