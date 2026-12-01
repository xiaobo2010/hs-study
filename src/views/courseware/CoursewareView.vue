<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { ArrowLeft, ArrowRight, ChevronLeft, FileWarning, RotateCcw, SkipForward, Sparkles } from '@lucide/vue'
import { EmptyState, StatusChip } from 'xiaobo-ui'
import CoursewareTutor, { type CoursewareAnswer } from '@/components/courseware/CoursewareTutor.vue'
import TeachingBlackboard, { type BlackboardPointer, type TeachingBoard } from '@/components/courseware/TeachingBlackboard.vue'
import type { CoursewareLocalPreview, CoursewarePagePreview } from '@/components/courseware/CoursewareUpload.vue'
import type { CoursewareMeta, CoursewareOutlineEntry } from '@/api/courseware'
import { prefersReducedMotion } from '@/components/courseware/writingReveal'
import { useMock } from '@/lib/mode'
import { fetchCourseware, fetchCoursewareOutline, fetchCoursewarePage } from '@/api/courseware'

type FormatMode = 'source' | 'read'
type FontScale = 'sm' | 'md' | 'lg'

const FONT_SCALE_RATIO: Record<FontScale, number> = { sm: 0.88, md: 1, lg: 1.16 }
const FORMAT_MODE_KEY = 'stairs-courseware-format-mode'
const FONT_SCALE_KEY = 'stairs-courseware-font-scale'
const DRAW_TOTAL_MS = 2400

const route = useRoute()
const doc = ref<CoursewareLocalPreview | null>(null)
const meta = ref<CoursewareMeta | null>(null)
const outline = ref<CoursewareOutlineEntry[]>([])
const loading = ref(true)
const loadError = ref('')
const page = ref(1)
const board = ref<TeachingBoard | null>(null)
const activePointer = ref<BlackboardPointer | null>(null)
const aiOpen = ref(false)
const mobileTab = ref<'deck' | 'ai'>('deck')
const reducedMotion = ref(prefersReducedMotion())
const drawOn = ref(false)
const drawPlaying = ref(false)
const drawKey = ref(0)
let drawTimer = 0
let loadTicket = 0

const current = computed(() => doc.value?.pages[page.value - 1] ?? null)
const isLocal = computed(() => String(route.params.id).startsWith('local-'))
const pageCount = computed(() => doc.value?.pages.length ?? 0)
const outlineRows = computed<CoursewareOutlineEntry[]>(() => (
  outline.value.length
    ? outline.value
    : (doc.value?.pages ?? []).map((item) => ({ page: item.number, title: item.title, headings: item.headings }))
))

function readPref(key: string) {
  try {
    return window.localStorage.getItem(key)
  } catch {
    return null
  }
}

function writePref(key: string, value: string) {
  try {
    window.localStorage.setItem(key, value)
  } catch {
  }
}

const storedMode = readPref(FORMAT_MODE_KEY)
const formatMode = ref<FormatMode>(storedMode === 'source' || storedMode === 'read' ? storedMode : 'read')
const modePinned = storedMode === 'source' || storedMode === 'read'
const storedScale = readPref(FONT_SCALE_KEY)
const fontScale = ref<FontScale>(storedScale === 'sm' || storedScale === 'lg' ? storedScale : 'md')

function setFormatMode(mode: FormatMode) {
  formatMode.value = mode
  writePref(FORMAT_MODE_KEY, mode)
}

function setFontScale(scale: FontScale) {
  fontScale.value = scale
  writePref(FONT_SCALE_KEY, scale)
}

function cssColor(name: 'surface' | 'ink' | 'line') {
  const value = getComputedStyle(window.document.documentElement).getPropertyValue(`--c-${name}`).trim()
  if (value.startsWith('#')) {
    const hex = value.length === 4 ? value.slice(1).split('').map((char) => char + char).join('') : value.slice(1)
    const [r, g, b] = [0, 2, 4].map((offset) => parseInt(hex.slice(offset, offset + 2), 16))
    return `rgb(${r} ${g} ${b})`
  }
  return `rgb(${value})`
}

function safeFamilies(families: string[] | undefined) {
  const cleaned = (families ?? [])
    .map((family) => family.replace(/[^0-9A-Za-z\u4e00-\u9fa5 _-]/g, '').trim())
    .filter(Boolean)
    .slice(0, 6)
    .map((family) => `'${family}'`)
  return cleaned.length ? `${cleaned.join(',')},Georgia,'Songti SC',STSong,SimSun,serif` : ''
}

function drawCss() {
  const blocks = [
    '@keyframes cw-write{from{opacity:0;clip-path:inset(0 100% 0 0)}to{opacity:1;clip-path:inset(0 0 0 0)}}',
    '@keyframes cw-line{from{background-size:0 2px}to{background-size:100% 2px}}',
    'body.cw-draw>*{--d:.06s;animation:cw-write .5s cubic-bezier(.23,1,.32,1) both;animation-delay:var(--d)}',
  ]
  for (let index = 2; index <= 12; index += 1) {
    blocks.push(`body.cw-draw>*:nth-child(${index}){--d:${(0.06 + (index - 1) * 0.09).toFixed(2)}s}`)
  }
  blocks.push('body.cw-draw>*:nth-child(n+13){--d:1.05s}')
  blocks.push('body.cw-draw>h1,body.cw-draw>h2,body.cw-draw>h3{background-image:linear-gradient(currentColor 0 0);background-repeat:no-repeat;background-position:0 100%;animation:cw-write .5s cubic-bezier(.23,1,.32,1) both,cw-line .55s cubic-bezier(.23,1,.32,1) both;animation-delay:var(--d),calc(var(--d) + .28s)}')
  blocks.push('@media (prefers-reduced-motion:reduce){body.cw-draw>*,body.cw-draw>h1,body.cw-draw>h2,body.cw-draw>h3{animation:none;background:none;opacity:1;clip-path:none}}')
  return blocks.join('')
}

const frameSrc = computed(() => {
  void drawKey.value
  if (!current.value) return '<!doctype html><html lang="zh-CN"><body></body></html>'
  const surface = cssColor('surface')
  const ink = cssColor('ink')
  const line = cssColor('line')
  const scale = FONT_SCALE_RATIO[fontScale.value]
  const draw = drawCss()
  const bodyClass = drawOn.value ? ' class="cw-draw"' : ''
  const pageHtml = formatMode.value === 'read'
    ? (current.value.readingHtml || current.value.html)
    : current.value.html
  const readCss = `body{margin:0;padding:clamp(20px,5vw,56px);background:${surface};color:${ink};font-family:ui-sans-serif,-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;font-size:${18 * scale}px;line-height:1.8}h1,h2,h3{font-family:Georgia,'Noto Serif SC','Songti SC',serif;font-weight:500;line-height:1.4}h1{font-size:${32 * scale}px}h2{font-size:${26 * scale}px}img{max-width:100%;height:auto}pre{white-space:pre-wrap;overflow-wrap:anywhere}table{max-width:100%;border-collapse:collapse}td,th{border:1px solid ${line};padding:8px}`
  const families = safeFamilies(current.value.fontFamilies)
  const sourceCss = `body{margin:0;padding:clamp(14px,3.5vw,40px);background:${surface};color:${ink};zoom:${scale};${families ? `font-family:${families};` : ''}}img{max-width:100%;height:auto}pre{white-space:pre-wrap;overflow-wrap:anywhere}table{max-width:100%}`
  const css = formatMode.value === 'read' ? readCss : sourceCss
  return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src data:; connect-src 'none'; media-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; navigate-to 'none'"><style>${css}${draw}</style></head><body${bodyClass}>${pageHtml}</body></html>`
})

function startDraw() {
  if (drawTimer) window.clearTimeout(drawTimer)
  if (reducedMotion.value) {
    drawOn.value = false
    drawPlaying.value = false
    return
  }
  drawOn.value = true
  drawPlaying.value = true
  drawTimer = window.setTimeout(() => {
    drawPlaying.value = false
  }, DRAW_TOTAL_MS)
}

function skipDraw() {
  if (drawTimer) window.clearTimeout(drawTimer)
  drawOn.value = false
  drawPlaying.value = false
  drawKey.value += 1
}

function replayDraw() {
  if (reducedMotion.value) return
  drawKey.value += 1
  startDraw()
}

watch(page, () => {
  activePointer.value = null
  startDraw()
})

watch(() => route.params.id, () => {
  board.value = null
  activePointer.value = null
  void load()
})

function toggleAi() {
  aiOpen.value = !aiOpen.value
  if (aiOpen.value) mobileTab.value = 'ai'
  else mobileTab.value = 'deck'
}

function demoDocument(): CoursewareLocalPreview {
  return {
    id: 'demo-course', title: '函数与变化率 · 演示课件', sourceType: 'html', createdAt: new Date().toISOString(),
    pages: [
      { number: 1, title: '从平均变化率开始', text: '平均变化率描述区间内函数值随自变量变化的快慢。', html: '<h1>从平均变化率开始</h1><p>在区间 <strong>[x₁, x₂]</strong> 上，平均变化率为：</p><p style="font-family:Georgia,serif;font-size:26px">Δy / Δx = [f(x₂) − f(x₁)] / (x₂ − x₁)</p><p>它对应图像上两点连线的斜率。</p>' },
      { number: 2, title: '让区间逐渐缩小', text: '当第二个点不断靠近第一个点，割线逐渐接近切线。', html: '<h1>让区间逐渐缩小</h1><p>保持第一个点不动，让 x₂ 逐渐接近 x₁。</p><h2>观察什么？</h2><ul><li>Δx 越来越接近 0</li><li>割线方向趋于稳定</li><li>平均变化率趋近瞬时变化率</li></ul>' },
      { number: 3, title: '导数与切线', text: '导数表示函数在某一点的瞬时变化率，也是该点切线的斜率。', html: '<h1>导数与切线</h1><p>如果极限存在，瞬时变化率就是函数在该点的导数。</p><p><strong>几何意义：</strong>导数值等于图像在该点处切线的斜率。</p><p>判断时既要看代数极限，也要结合图像是否光滑。</p>' },
    ],
  }
}

async function load() {
  const ticket = ++loadTicket
  loading.value = true
  loadError.value = ''
  meta.value = null
  outline.value = []
  const id = String(route.params.id)
  if (id === 'demo-course' && useMock) {
    doc.value = demoDocument()
  } else if (id.startsWith('local-')) {
    try {
      const raw = sessionStorage.getItem(`stairs-courseware-${id}`)
      if (!raw) throw new Error('missing')
      doc.value = JSON.parse(raw) as CoursewareLocalPreview
      if (!Array.isArray(doc.value.pages) || !doc.value.pages.length) throw new Error('invalid')
    } catch {
      loadError.value = '这份本机预览不存在或已过期，请回到课件页重新解析。'
    }
  } else {
    try {
      const info = await fetchCourseware(id)
      if (ticket !== loadTicket) return
      meta.value = info
      if (info.status !== 'ready' || info.pageCount < 1) throw new Error(info.errorCode || '课件尚未转码完成，请稍后重试。')
      const pages = await Promise.all(Array.from({ length: info.pageCount }, (_, index) => fetchCoursewarePage(id, index + 1)))
      if (ticket !== loadTicket) return
      doc.value = {
        id: info.id,
        title: info.title,
        sourceType: 'html',
        createdAt: info.createdAt,
        pages: pages.map((item): CoursewarePagePreview => ({
          number: item.number,
          title: item.title,
          text: item.text,
          html: item.html,
          readingHtml: item.readingHtml,
          fontFamilies: item.fontFamilies,
          headings: item.headings,
        })),
      }
      fetchCoursewareOutline(id)
        .then((result) => {
          if (ticket !== loadTicket) return
          if (Array.isArray(result.pages) && result.pages.length) outline.value = result.pages
        })
        .catch(() => undefined)
    } catch (cause) {
      if (ticket !== loadTicket) return
      loadError.value = cause instanceof Error ? cause.message : '课件读取失败，请重试。'
    }
  }
  if (ticket !== loadTicket) return
  if (!modePinned && !loadError.value) {
    const preserved = meta.value?.formatPreserved ?? isLocal.value
    formatMode.value = preserved ? 'source' : 'read'
  }
  page.value = 1
  loading.value = false
  startDraw()
}

function locate(pointer: BlackboardPointer) {
  if (!doc.value || pointer.page < 1 || pointer.page > doc.value.pages.length) return
  page.value = pointer.page
  activePointer.value = pointer
  requestAnimationFrame(() => window.document.getElementById('courseware-frame-title')?.focus())
}

function onAnswer(answer: CoursewareAnswer) {
  board.value = answer.blackboard
}

function toggleAiFromMobileTab(tab: 'deck' | 'ai') {
  mobileTab.value = tab
  if (tab === 'ai') aiOpen.value = true
}

function onKeydown(event: KeyboardEvent) {
  const target = event.target as HTMLElement | null
  const tag = target?.tagName
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target?.isContentEditable) return
  if (event.key === 'Escape' && aiOpen.value) {
    event.preventDefault()
    toggleAi()
  } else if (event.key === 'ArrowLeft' && page.value > 1) {
    page.value -= 1
  } else if (event.key === 'ArrowRight' && page.value < pageCount.value) {
    page.value += 1
  }
}

const media = typeof window !== 'undefined' && typeof window.matchMedia === 'function'
  ? window.matchMedia('(prefers-reduced-motion: reduce)')
  : null
function onMotionChange(event: MediaQueryListEvent) {
  reducedMotion.value = event.matches
  if (event.matches) skipDraw()
}

onMounted(() => {
  void load()
  window.addEventListener('keydown', onKeydown)
  media?.addEventListener('change', onMotionChange)
})

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
  media?.removeEventListener('change', onMotionChange)
  if (drawTimer) window.clearTimeout(drawTimer)
})
</script>

<template>
  <Teleport to="body">
    <div class="fixed inset-0 z-50 flex flex-col overflow-hidden bg-paper" data-page-surface data-od-id="courseware-reader" data-testid="courseware-reader" aria-label="课件全屏阅读">
      <header class="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-2 border-b border-line bg-paper/95 px-3 py-2 backdrop-blur sm:px-4">
        <RouterLink to="/courseware" class="btn-ghost min-h-9 px-2 text-xs"><ArrowLeft class="size-4" aria-hidden="true" />返回</RouterLink>
        <div class="flex min-w-0 flex-1 items-center gap-2">
          <h1 class="min-w-0 truncate font-display text-lg font-medium text-ink sm:text-xl">{{ doc?.title ?? '课件阅读' }}</h1>
          <div class="hidden shrink-0 items-center gap-2 sm:flex">
            <StatusChip v-if="route.params.id === 'demo-course'" label="演示课件" tone="neutral" />
            <StatusChip v-if="isLocal" label="仅本机预览" tone="neutral" />
          </div>
        </div>
        <div v-if="aiOpen" class="order-last flex w-full gap-1.5 lg:hidden" role="tablist" aria-label="课件与 AI 切换">
          <button type="button" role="tab" class="chip flex-1 border" :class="mobileTab === 'deck' ? 'border-brand/30 bg-brand/[0.06] text-brand' : 'border-line text-ink-soft'" :aria-selected="mobileTab === 'deck'" @click="toggleAiFromMobileTab('deck')">课件</button>
          <button type="button" role="tab" class="chip flex-1 border" :class="mobileTab === 'ai' ? 'border-brand/30 bg-brand/[0.06] text-brand' : 'border-line text-ink-soft'" :aria-selected="mobileTab === 'ai'" @click="toggleAiFromMobileTab('ai')">AI 助教</button>
        </div>
        <div class="ml-auto flex items-center gap-2">
          <span class="text-xs tabular-nums text-ink-faint">{{ page }} / {{ pageCount }}</span>
          <button type="button" class="btn-brand min-h-9 px-3 text-xs" :aria-expanded="aiOpen" aria-controls="courseware-ai-pane" @click="toggleAi">
            <Sparkles class="size-4" aria-hidden="true" />{{ aiOpen ? '收起 AI' : 'AI 助教' }}
          </button>
        </div>
      </header>

      <p v-if="isLocal" class="shrink-0 border-b border-warn/30 bg-warn/[0.05] px-4 py-2 text-xs leading-6 text-ink-soft" role="note">未上传，关闭可能丢失</p>
      <Transition name="study-load" mode="out-in">
      <p v-if="loadError" class="m-auto flex max-w-xl items-start gap-3 rounded-2xl border border-line bg-surface p-5 text-sm leading-7 text-danger" role="alert"><FileWarning class="mt-1 size-5 shrink-0" aria-hidden="true" />{{ loadError }} <RouterLink to="/courseware" class="ml-auto shrink-0 font-medium underline underline-offset-4">返回</RouterLink></p>
      <div v-else-if="loading" class="grid flex-1 place-items-center">
        <EmptyState title="正在打开课件" desc="正在准备隔离阅读环境。" />
      </div>
      <div v-else-if="doc && current" class="grid min-h-0 flex-1" :class="aiOpen ? 'lg:grid-cols-2' : ''">
        <section class="flex min-h-0 min-w-0 flex-col" :class="aiOpen && mobileTab === 'ai' ? 'max-lg:hidden' : ''" aria-labelledby="courseware-frame-title">
          <div class="flex shrink-0 gap-2 overflow-x-auto border-b border-line bg-paper p-2" role="tablist" aria-label="课件页码">
            <button v-for="item in doc.pages" :key="item.number" type="button" role="tab" class="min-h-9 shrink-0 rounded-lg border px-3 text-xs" :class="page === item.number ? 'border-brand/30 bg-brand/[0.06] font-medium text-brand' : 'border-transparent text-ink-soft hover:bg-sand/50'" :aria-selected="page === item.number" @click="page = item.number">{{ item.number }}. {{ item.title }}</button>
          </div>
          <div class="flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-line px-3 py-2 sm:px-4">
            <div class="flex min-w-0 items-center gap-2"><h2 id="courseware-frame-title" tabindex="-1" class="truncate text-sm font-medium text-ink focus:outline-hidden">{{ current.title }}</h2></div>
            <div class="flex items-center gap-1.5">
              <button v-if="!reducedMotion && drawPlaying" type="button" class="chip border border-line text-ink-soft" @click="skipDraw"><SkipForward class="size-3.5" aria-hidden="true" />跳过动画</button>
              <button v-else-if="!reducedMotion" type="button" class="chip border border-line text-ink-soft" @click="replayDraw"><RotateCcw class="size-3.5" aria-hidden="true" />重播</button>
              <div class="flex rounded-lg border border-line p-0.5" role="group" aria-label="排版方式">
                <button type="button" class="chip h-7" :class="formatMode === 'source' ? 'bg-brand/[0.08] text-brand' : 'text-ink-soft'" :aria-pressed="formatMode === 'source'" title="尽可能保留 PPT 版式与字体" @click="setFormatMode('source')">原格式</button>
                <button type="button" class="chip h-7" :class="formatMode === 'read' ? 'bg-brand/[0.08] text-brand' : 'text-ink-soft'" :aria-pressed="formatMode === 'read'" title="重排为便于阅读的版式" @click="setFormatMode('read')">阅读排版</button>
              </div>
              <div class="flex rounded-lg border border-line p-0.5" role="group" aria-label="字号">
                <button type="button" class="chip h-7" :class="fontScale === 'sm' ? 'bg-brand/[0.08] text-brand' : 'text-ink-soft'" :aria-pressed="fontScale === 'sm'" aria-label="小字号" @click="setFontScale('sm')">小</button>
                <button type="button" class="chip h-7" :class="fontScale === 'md' ? 'bg-brand/[0.08] text-brand' : 'text-ink-soft'" :aria-pressed="fontScale === 'md'" aria-label="标准字号" @click="setFontScale('md')">中</button>
                <button type="button" class="chip h-7" :class="fontScale === 'lg' ? 'bg-brand/[0.08] text-brand' : 'text-ink-soft'" :aria-pressed="fontScale === 'lg'" aria-label="大字号" @click="setFontScale('lg')">大</button>
              </div>
            </div>
          </div>
          <p v-if="activePointer" class="shrink-0 border-b border-brand/20 bg-brand/[0.04] px-4 py-2 text-xs leading-6 text-ink-soft" role="status">AI 指示：请在本页找到“{{ activePointer.quote }}”</p>
          <iframe
            :key="`${doc.id}-${page}-${drawKey}`"
            :srcdoc="frameSrc"
            :title="`第 ${page} 页：${current.title}`"
            class="block min-h-0 w-full flex-1 bg-surface"
            sandbox=""
            referrerpolicy="no-referrer"
            allow=""
          />
          <div class="flex shrink-0 items-center justify-between gap-3 border-t border-line px-3 py-2 sm:px-4">
            <button type="button" class="btn-ghost min-h-9 px-2.5 text-xs" :disabled="page <= 1" @click="page--"><ChevronLeft class="size-4" aria-hidden="true" />上一页</button>
            <p class="hidden items-center gap-1.5 text-2xs text-ink-faint lg:flex">无脚本 · 无表单 · 无外链导航 · {{ formatMode === 'source' ? '原格式呈现' : '阅读排版' }}</p>
            <button type="button" class="btn-ghost min-h-9 px-2.5 text-xs" :disabled="page >= pageCount" @click="page++">下一页<ArrowRight class="size-4" aria-hidden="true" /></button>
          </div>
        </section>
        <aside v-if="aiOpen" id="courseware-ai-pane" class="flex min-h-0 min-w-0 flex-col border-line bg-surface/40 max-lg:border-t lg:border-l" :class="mobileTab === 'deck' ? 'max-lg:hidden' : ''" aria-label="AI 助教">
          <div class="flex-1 space-y-4 overflow-y-auto p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] sm:p-4">
            <CoursewareTutor :page="page" :page-text="current.text" :course-title="doc.title" :courseware-id="doc.id" :page-count="pageCount" :outline="outlineRows" @answer="onAnswer" />
            <TeachingBlackboard v-if="board" :board="board" @locate="locate" />
          </div>
        </aside>
      </div>
      </Transition>
    </div>
  </Teleport>
</template>
