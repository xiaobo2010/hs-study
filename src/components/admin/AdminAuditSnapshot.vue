<script setup lang="ts">
import { computed, ref } from 'vue'
import type { JsonValue } from '@/types/adminResources'
import { jsonText } from './adminResourceSupport'

const props = defineProps<{ label: string; value: JsonValue }>()
const expanded = ref(false)
const text = computed(() => props.value == null ? '' : jsonText(props.value))
const preview = computed(() => text.value.split('\n', 15).slice(0, 14).join('\n').slice(0, 1200))
const shortened = computed(() => preview.value.length < text.value.length)
</script>

<template>
  <section class="min-w-0 space-y-2">
    <h3 class="font-display text-lg text-ink">{{ label }}</h3>
    <p v-if="value == null" class="rounded-xl border border-line bg-paper p-3 text-sm text-ink-faint">—</p>
    <template v-else>
      <pre class="max-h-80 overflow-auto whitespace-pre-wrap break-all rounded-xl border border-line bg-paper p-3 font-mono text-xs text-ink-soft" tabindex="0" :aria-label="`${label} JSON`">{{ expanded || !shortened ? text : `${preview}\n…` }}</pre>
      <button v-if="shortened" type="button" class="btn-ghost" :aria-expanded="expanded" @click="expanded = !expanded">
        {{ expanded ? '收起' : '展开完整 JSON' }}<span class="sr-only">（{{ label }}）</span>
      </button>
    </template>
  </section>
</template>
