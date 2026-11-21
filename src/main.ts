import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
import { ApiError } from './api/client'
import { markUnwired } from './lib/unwired'
import './style.css'

const app = createApp(App)

app.config.errorHandler = (err, _instance, info) => {
  if (err instanceof ApiError && err.code === 'not_wired') {
    markUnwired()
    return
  }
  console.error(`Unhandled error in ${info}:`, err)
}

app.use(createPinia()).use(router).mount('#app')
