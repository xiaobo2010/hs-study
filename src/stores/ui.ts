import { defineStore } from 'pinia'

const SIDEBAR_STORAGE_KEY = 'hs-study-sidebar-collapsed'

function readSidebarCollapsed() {
  try {
    return window.localStorage.getItem(SIDEBAR_STORAGE_KEY) === 'true'
  } catch {
    return false
  }
}

export const useUiStore = defineStore('ui', {
  state: () => ({ sidebarCollapsed: readSidebarCollapsed() }),
  actions: {
    toggleSidebar() {
      this.sidebarCollapsed = !this.sidebarCollapsed
      try {
        window.localStorage.setItem(SIDEBAR_STORAGE_KEY, String(this.sidebarCollapsed))
      } catch {}
    },
  },
})
