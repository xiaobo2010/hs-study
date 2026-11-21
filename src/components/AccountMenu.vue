<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, useId, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { Check, ChevronDown, KeyRound, LogOut, Settings2 } from 'lucide-vue-next'
import { authentikAccountUrl } from '@/api/auth'
import { themeOptions, type ThemePreference } from '@/lib/theme'
import { useAuthStore } from '@/stores/auth'
import { useThemeStore } from '@/stores/theme'
import { useUserStore } from '@/stores/user'

defineProps<{ subtitle?: string; badge?: string; badgeClass?: string }>()

const auth = useAuthStore()
const theme = useThemeStore()
const user = useUserStore()
const route = useRoute()
const menuId = useId()
const triggerId = useId()
const root = ref<HTMLElement | null>(null)
const trigger = ref<HTMLButtonElement | null>(null)
const menu = ref<HTMLElement | null>(null)
const open = ref(false)
const logoutError = ref(false)

const name = computed(() => user.profile.nickname.trim() || auth.user?.name || auth.user?.username || '我的账户')
const avatarUrl = computed(() => user.profile.avatarUrl.startsWith('builtin:') ? '' : user.profile.avatarUrl)
const avatar = computed(() => {
  const index = /^builtin:avatar-([1-6])$/.exec(user.profile.avatarUrl)?.[1]
  return index ? ['拾', '学', '思', '恒', '进', '星'][Number(index) - 1] : name.value.charAt(0)
})

function menuItems() {
  return Array.from(menu.value?.querySelectorAll<HTMLElement>('[role^="menuitem"]') ?? [])
}

async function openMenu(edge: 'first' | 'last' = 'first') {
  open.value = true
  await nextTick()
  const items = menuItems()
  items[edge === 'first' ? 0 : items.length - 1]?.focus()
}

function closeMenu(returnFocus = true) {
  if (!open.value) return
  open.value = false
  if (returnFocus) trigger.value?.focus()
}

function onMenuKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape') {
    event.preventDefault()
    event.stopPropagation()
    closeMenu()
    return
  }
  if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return
  event.preventDefault()
  const items = menuItems()
  const index = items.findIndex((item) => item === document.activeElement)
  const next = event.key === 'Home' ? 0 : event.key === 'End' ? items.length - 1
    : (index + (event.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length
  items[next]?.focus()
}

function onOutsideClick(event: MouseEvent) {
  if (!open.value || (root.value && event.composedPath().includes(root.value))) return
  closeMenu(!(event.target instanceof Element && event.target.closest('a, button, input, select, textarea, summary, [tabindex], [contenteditable]')))
}

function onMenuFocusout(event: FocusEvent) {
  if (event.relatedTarget instanceof Node && !menu.value?.contains(event.relatedTarget)
    && event.relatedTarget !== trigger.value) closeMenu(false)
}

function onMenuTab(event: KeyboardEvent) {
  if (event.shiftKey) {
    event.preventDefault()
    closeMenu()
  }
}

function selectTheme(value: ThemePreference) {
  theme.setPreference(value)
  closeMenu()
}

function openPreferences(event: MouseEvent, navigate: (event: MouseEvent) => Promise<unknown>) {
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
  closeMenu()
  const heading = route.path === '/profile' && route.hash === '#preferences' && document.getElementById('preferences')
  if (heading) {
    event.preventDefault()
    heading.scrollIntoView({ block: 'start' })
    heading.focus({ preventScroll: true })
  } else {
    void navigate(event)
  }
}

async function logout() {
  logoutError.value = false
  try {
    await auth.logout()
  } catch {
    logoutError.value = true
  }
}

watch(() => route.fullPath, () => closeMenu(false))
onMounted(() => document.addEventListener('click', onOutsideClick, true))
onUnmounted(() => document.removeEventListener('click', onOutsideClick, true))
</script>

<template>
  <div ref="root" class="relative shrink-0">
    <button
      :id="triggerId"
      ref="trigger"
      type="button"
      class="flex h-10 max-w-[min(48vw,14rem)] items-center gap-2 rounded-lg py-1 pl-1 pr-2.5 text-sm text-ink-soft transition-colors hover:bg-sand/60 hover:text-ink"
      aria-haspopup="menu"
      :aria-label="`${name}，账户菜单`"
      :aria-expanded="open"
      :aria-controls="open ? menuId : undefined"
      @click="open ? closeMenu() : openMenu()"
      @keydown.down.prevent="openMenu()"
      @keydown.up.prevent="openMenu('last')"
      @keydown.esc.stop="closeMenu()"
    >
      <span class="grid h-8 w-8 shrink-0 place-items-center overflow-hidden rounded-full bg-brand/10 text-xs font-medium text-brand" aria-hidden="true">
        <img v-if="avatarUrl" :src="avatarUrl" alt="" class="h-full w-full object-cover" />
        <template v-else>{{ avatar }}</template>
      </span>
      <span class="truncate">{{ name }}</span>
      <ChevronDown class="h-4 w-4 shrink-0 text-ink-faint transition-transform" :class="open ? 'rotate-180' : ''" aria-hidden="true" />
    </button>

    <div
      v-if="open"
      :id="menuId"
      ref="menu"
      class="absolute right-0 top-full mt-2 max-h-[calc(100dvh-5rem)] w-60 max-w-[calc(100vw-2rem)] overflow-y-auto rounded-2xl border border-line bg-surface p-2 shadow-pop"
      role="menu"
      :aria-labelledby="triggerId"
      @keydown="onMenuKeydown"
      @keydown.tab="onMenuTab"
      @focusout="onMenuFocusout"
    >
      <div class="mb-1 border-b border-line px-2.5 pb-2 pt-1.5" role="presentation">
        <div class="flex items-center gap-2" aria-hidden="true">
          <p class="truncate text-sm font-medium text-ink">{{ name }}</p>
          <span v-if="badge" class="chip h-6 shrink-0 px-2 text-2xs" :class="badgeClass">{{ badge }}</span>
        </div>
        <p v-if="subtitle" class="text-2xs text-ink-faint">{{ subtitle }}</p>
      </div>

      <RouterLink v-slot="{ href, navigate }" to="/profile#preferences" custom>
        <a class="account-item" :href="href" role="menuitem" tabindex="-1" @click="openPreferences($event, navigate)">
          <Settings2 class="h-4 w-4 shrink-0 text-ink-faint" aria-hidden="true" />
          个人喜好设定
        </a>
      </RouterLink>
      <a class="account-item" :href="authentikAccountUrl" role="menuitem" tabindex="-1">
        <KeyRound class="h-4 w-4 shrink-0 text-ink-faint" aria-hidden="true" />
        修改密码
      </a>

      <div class="my-1 border-y border-line py-1" role="group" aria-label="外观">
        <p class="px-2.5 pt-1 text-2xs text-ink-faint" role="presentation">外观</p>
        <button
          v-for="option in themeOptions"
          :key="option.value"
          class="account-item justify-between"
          :class="theme.preference === option.value ? 'font-medium text-brand' : ''"
          type="button"
          role="menuitemradio"
          :aria-checked="theme.preference === option.value"
          tabindex="-1"
          @click="selectTheme(option.value)"
        >
          {{ option.label }}
          <Check v-if="theme.preference === option.value" class="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      <button class="account-item text-danger" type="button" role="menuitem" tabindex="-1" :aria-disabled="auth.loggingOut" @click="logout">
        <LogOut class="h-4 w-4 shrink-0" aria-hidden="true" />
        {{ auth.loggingOut ? '正在退出…' : '退出登录' }}
      </button>
      <p v-if="logoutError" class="px-2.5 py-1 text-2xs text-danger" role="alert">退出失败，请重试。</p>
    </div>
  </div>
</template>

<style scoped>
.account-item {
  @apply flex min-h-10 w-full items-center gap-2.5 rounded-lg px-2.5 text-left text-sm transition-colors hover:bg-sand/60 focus-visible:bg-sand/60 focus-visible:outline-offset-[-2px] aria-disabled:opacity-50;
}
</style>
