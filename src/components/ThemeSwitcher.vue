<script setup lang="ts">
import { computed, ref } from 'vue'
import { Moon, Sun, SunMoon } from 'lucide-vue-next'
import { useThemeStore } from '@/stores/theme'

const theme = useThemeStore()
const announcement = ref('')
const options = [
  { value: 'light', label: '亮色', icon: Sun },
  { value: 'dark', label: '暗色', icon: Moon },
  { value: 'auto', label: '自动', icon: SunMoon },
] as const
const currentIndex = computed(() => options.findIndex((option) => option.value === theme.preference))
const current = computed(() => options[currentIndex.value]!)
const next = computed(() => options[(currentIndex.value + 1) % options.length]!)
const description = computed(() => `外观：${current.value.label}；点击切换为${next.value.label}。自动模式按此设备时间，07:00–18:00 为亮色。设置保存在此设备。`)

function cycle() {
  theme.setPreference(next.value.value)
  announcement.value = `已切换为${current.value.label}外观，保存在此设备`
}
</script>

<template>
  <div class="flex shrink-0 items-center">
    <button
      type="button"
      class="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-surface text-ink-soft shadow-pop transition-[background-color,color,box-shadow] hover:bg-sand/60 hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus motion-reduce:transition-none"
      :aria-label="description"
      :title="description"
      @click="cycle"
    >
      <component :is="current.icon" class="h-[18px] w-[18px]" aria-hidden="true" />
    </button>
    <span class="sr-only" role="status">{{ announcement }}</span>
  </div>
</template>
