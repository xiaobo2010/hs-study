<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { ArrowLeft } from '@lucide/vue'
import { fetchLibraryItem, type LibraryDetail } from '@/api/library'
import MaterialItemPanel from '@/views/library/MaterialItemPanel.vue'
import { sessionKey } from '@/views/library/sessionIdentity'
import ChineseOvenLoader from './ChineseOvenLoader.vue'

const props = defineProps<{ materialId: string }>()
const item = shallowRef<LibraryDetail | null>(null)
const loading = ref(true)
const error = ref('')
const retry = ref(0)

const panelRef = ref<{ dirty: boolean; busy: boolean } | null>(null)
const dirty = computed(() => !!panelRef.value?.dirty)
const busy = computed(() => !!panelRef.value?.busy)

defineExpose({ dirty, busy })

watch([() => props.materialId, sessionKey, retry], async ([id], _, onCleanup) => {
  let current = true
  onCleanup(() => { current = false })
  item.value = null
  error.value = ''
  loading.value = true
  try {
    const detail = await fetchLibraryItem(`writing_material:${id}`)
    if (current) item.value = detail
  } catch (cause) {
    if (current) error.value = cause instanceof Error ? cause.message : '素材暂时无法打开'
  } finally {
    if (current) loading.value = false
  }
}, { immediate: true })
</script>

<template>
  <section class="card space-y-4 p-4 sm:p-6" aria-label="个人素材详情">
    <RouterLink to="/chinese/materials?tab=mine" class="btn-ghost">
      <ArrowLeft class="h-4 w-4" aria-hidden="true" />返回个人素材
    </RouterLink>
    <Transition name="study-load" mode="out-in">
      <ChineseOvenLoader v-if="loading" />
      <div v-else-if="error" class="space-y-2" role="alert">
        <p>{{ error }}</p>
        <button type="button" class="btn-ghost" @click="retry++">重试</button>
      </div>
      <div v-else-if="item">
        <MaterialItemPanel
          ref="panelRef"
          :key="item.id"
          :item="item"
          @updated="item = $event"
          @deleted="$router.replace('/chinese/materials?tab=mine')"
        />
      </div>
    </Transition>
  </section>
</template>
