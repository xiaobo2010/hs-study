import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
import { installRoutePreload } from './router/route-preload'
import { ApiError } from './api/client'
import { markUnwired } from './lib/unwired'
import { useThemeStore } from './stores/theme'
import './style.css'

const app = createApp(App)
const pinia = createPinia()
app.use(pinia)
useThemeStore(pinia)

app.config.errorHandler = (err, _instance, info) => {
  if (err instanceof ApiError && err.code === 'not_wired') {
    markUnwired()
    return
  }
  console.error(`Unhandled error in ${info}:`, err)
}

app.use(router).mount('#app')
const stopRoutePreload = installRoutePreload(router)
import.meta.hot?.dispose(stopRoutePreload)

if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker
      .register('/sw.js', { scope: '/', updateViaCache: 'none' })
      .catch((error) => console.error('[sw] 注册失败:', error))
  })
}
