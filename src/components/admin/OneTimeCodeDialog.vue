<script setup lang="ts">
import { computed, ref, toRef, watch } from 'vue'
import { BadgeCheck, Copy, TriangleAlert } from 'lucide-vue-next'
import { useOverlay } from './overlay'

const props = defineProps<{
  code: string
  summary?: string
}>()

const emit = defineEmits<{ close: [] }>()

const active = toRef(props, 'code')
const panel = useOverlay(computed(() => active.value !== ''), () => emit('close'))

const copyState = ref<'idle' | 'ok' | 'fail'>('idle')

watch(active, () => {
  copyState.value = 'idle'
})

async function copyCode() {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(props.code)
    } else {
      const ta = document.createElement('textarea')
      ta.value = props.code
      ta.setAttribute('readonly', '')
      ta.style.position = 'fixed'
      ta.style.opacity = '0'
      document.body.appendChild(ta)
      ta.select()
      const ok = document.execCommand('copy')
      document.body.removeChild(ta)
      if (!ok) throw new Error('copy command failed')
    }
    copyState.value = 'ok'
  } catch {
    copyState.value = 'fail'
  }
}
</script>

<template>
  <Teleport to="body">
    <Transition name="adm-modal">
      <div v-if="code" class="fixed inset-0 z-50 grid place-items-center p-4">
        <div class="absolute inset-0 bg-ink/30" />
        <div
          ref="panel"
          tabindex="-1"
          role="alertdialog"
          aria-modal="true"
          aria-label="兑换码已生成"
          class="adm-modal-panel card relative w-full max-w-md p-6 shadow-pop outline-none"
        >
          <div class="flex items-center gap-2.5">
            <span class="grid h-9 w-9 place-items-center rounded-full bg-brand/10 text-brand">
              <BadgeCheck class="h-[18px] w-[18px]" aria-hidden="true" />
            </span>
            <h2 class="font-display text-lg font-semibold text-ink">兑换码已生成</h2>
          </div>

          <p v-if="summary" class="mt-3 text-sm text-ink-soft">授予内容：{{ summary }}</p>

          <div class="mt-4 rounded-xl border border-dashed border-warn/40 bg-warn/[0.05] p-4">
            <p class="flex items-center gap-1.5 text-2xs font-medium text-warn">
              <TriangleAlert class="h-3.5 w-3.5" aria-hidden="true" />
              明文只显示这一次，关闭后无法再查看
            </p>
            <p
              class="mt-2.5 select-all break-all font-mono text-lg font-semibold tracking-wider text-ink"
              aria-label="兑换码"
            >
              {{ code }}
            </p>
          </div>

          <div class="mt-5 space-y-3">
            <button class="btn-ink min-h-11 w-full" @click="copyCode">
              <Copy class="h-4 w-4" aria-hidden="true" />
              复制兑换码
            </button>
            <p v-if="copyState === 'ok'" class="text-center text-xs text-success">已复制，请立即分发给使用者</p>
            <p v-else-if="copyState === 'fail'" class="text-center text-xs text-danger">
              复制失败，请长按或手动选中上方文本复制
            </p>
            <p v-else class="text-center text-2xs text-ink-faint">关闭即丢弃明文，请先复制再关闭（Esc 也会关闭）</p>
            <button class="btn-ghost min-h-11 w-full" @click="emit('close')">我已保存，关闭</button>
          </div>
        </div>
      </div>
    </Transition>
  </Teleport>
</template>

<style>
.adm-modal-enter-active,
.adm-modal-leave-active {
  transition: opacity var(--dur-base) var(--ease-out);
}

.adm-modal-enter-active .adm-modal-panel,
.adm-modal-leave-active .adm-modal-panel {
  transition: transform var(--dur-base) var(--ease-out);
}

.adm-modal-enter-from,
.adm-modal-leave-to {
  opacity: 0;
}

.adm-modal-enter-from .adm-modal-panel,
.adm-modal-leave-to .adm-modal-panel {
  transform: translateY(12px) scale(0.98);
}
</style>
