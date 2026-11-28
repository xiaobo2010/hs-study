import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'
import { fileURLToPath, URL } from 'node:url'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd())
  if (mode === 'production' && env.VITE_USE_MOCK !== 'false') {
    throw new Error(
      '[hs-study] 生产构建禁止 mock 模式，请设 VITE_USE_MOCK=false（如 .env.production 或构建环境变量）',
    )
  }
  return {
    plugins: [vue(), tailwindcss()],
    resolve: {
      alias: {
        '@': fileURLToPath(new URL('./src', import.meta.url)),
      },
    },
    server: {
      proxy: {
        '/api': {
          target: 'http://127.0.0.1:8310',
          changeOrigin: true,
        },
      },
    },
  }
})
