/* 拾级前端静态资源缓存：构建产物走 cache-first，导航走 network-first，接口不落缓存 */
const VERSION = 'hs-study-static-v2'
const STATIC_CACHE = `${VERSION}-static`
const PRECACHE = ['/offline.html', '/favicon-32.png', '/apple-touch-icon.png', '/icon.svg']

const STATIC_SUFFIX = /\.(?:js|mjs|css|woff2?|ttf|otf|eot|png|jpe?g|webp|gif|svg|ico)$/i
const STATIC_PREFIX = ['/assets/', '/workspace-art/', '/icon', '/favicon', '/apple-touch-icon']

self.addEventListener('install', (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(STATIC_CACHE)
      await Promise.allSettled(
        PRECACHE.map((path) => cache.add(new Request(path, { cache: 'reload' }))),
      )
      await self.skipWaiting()
    })(),
  )
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      const names = await caches.keys()
      await Promise.all(names.filter((name) => !name.startsWith(VERSION)).map((name) => caches.delete(name)))
      await self.clients.claim()
    })(),
  )
})

self.addEventListener('message', (event) => {
  if (event.data === 'SKIP_WAITING') self.skipWaiting()
})

function isStaticAsset(url) {
  if (STATIC_PREFIX.some((prefix) => url.pathname.startsWith(prefix))) return true
  return STATIC_SUFFIX.test(url.pathname)
}

async function cacheFirst(request) {
  const cached = await caches.match(request)
  if (cached) return cached
  const response = await fetch(request)
  if (response && response.ok && response.type === 'basic') {
    const cache = await caches.open(STATIC_CACHE)
    await cache.put(request, response.clone())
  }
  return response
}

async function networkFirst(request) {
  try {
    return await fetch(request)
  } catch {
    const cached = await caches.match(request)
    if (cached) return cached
    const fallback = await caches.match('/offline.html')
    if (fallback) return fallback
    return new Response('离线且没有缓存内容', { status: 503, headers: { 'Content-Type': 'text/plain; charset=utf-8' } })
  }
}

self.addEventListener('fetch', (event) => {
  const request = event.request
  if (request.method !== 'GET') return
  const url = new URL(request.url)
  if (url.origin !== self.location.origin) return
  if (url.pathname === '/sw.js') return
  if (url.pathname.startsWith('/api/')) return
  if (request.mode === 'navigate') {
    event.respondWith(networkFirst(request))
    return
  }
  if (isStaticAsset(url)) {
    event.respondWith(cacheFirst(request))
    return
  }
  event.respondWith(networkFirst(request))
})
