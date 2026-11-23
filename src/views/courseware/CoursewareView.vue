<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { ArrowLeft, ArrowRight, BookOpen, ChevronLeft, FileWarning, ShieldCheck } from 'lucide-vue-next'
import { EmptyState, StatusChip } from 'xiaobo-ui'
import CoursewareTutor, { type CoursewareAnswer } from '@/components/courseware/CoursewareTutor.vue'
import TeachingBlackboard, { type BlackboardPointer, type TeachingBoard } from '@/components/courseware/TeachingBlackboard.vue'
import type { CoursewareLocalPreview } from '@/components/courseware/CoursewareUpload.vue'
import { useMock } from '@/lib/mode'
import { fetchCourseware, fetchCoursewarePage } from '@/api/courseware'

const route = useRoute()
const document = ref<CoursewareLocalPreview | null>(null)
const loading = ref(true)
const loadError = ref('')
const page = ref(1)
const board = ref<TeachingBoard | null>(null)
const activePointer = ref<BlackboardPointer | null>(null)
const current = computed(() => document.value?.pages[page.value - 1] ?? null)
const isLocal = computed(() => String(route.params.id).startsWith('local-'))
function cssColor(name: 'surface' | 'ink' | 'line') {
  const channels = getComputedStyle(window.document.documentElement).getPropertyValue(`--c-${name}`).trim()
  return `rgb(${channels})`
}

const frameSrc = computed(() => {
  if (!current.value) return '<!doctype html><html lang="zh-CN"><body></body></html>'
  return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src data:; connect-src 'none'; media-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'; navigate-to 'none'"><style>body{margin:0;padding:clamp(20px,5vw,56px);background:${cssColor('surface')};color:${cssColor('ink')};font-family:ui-sans-serif,-apple-system,'PingFang SC','Microsoft YaHei',sans-serif;font-size:18px;line-height:1.8}h1,h2,h3{font-family:Georgia,'Noto Serif SC','Songti SC',serif;font-weight:500;line-height:1.4}h1{font-size:32px}h2{font-size:26px}img{max-width:100%;height:auto}pre{white-space:pre-wrap;overflow-wrap:anywhere}table{max-width:100%;border-collapse:collapse}td,th{border:1px solid ${cssColor('line')};padding:8px}</style></head><body>${current.value.html}</body></html>`
})

watch(page, () => {
  activePointer.value = null
})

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
  loading.value = true
  loadError.value = ''
  const id = String(route.params.id)
  if (id === 'demo-course' && useMock) {
    document.value = demoDocument()
  } else if (id.startsWith('local-')) {
    try {
      const raw = sessionStorage.getItem(`stairs-courseware-${id}`)
      if (!raw) throw new Error('missing')
      document.value = JSON.parse(raw) as CoursewareLocalPreview
      if (!Array.isArray(document.value.pages) || !document.value.pages.length) throw new Error('invalid')
    } catch {
      loadError.value = '这份本机预览不存在或已过期，请回到课件页重新解析。'
    }
  } else {
    try {
      const meta = await fetchCourseware(id)
      if (meta.status !== 'ready' || meta.pageCount < 1) throw new Error(meta.errorCode || '课件尚未转码完成，请稍后重试。')
      const pages = await Promise.all(Array.from({ length: meta.pageCount }, (_, index) => fetchCoursewarePage(id, index + 1)))
      document.value = { id: meta.id, title: meta.title, sourceType: 'html', pages, createdAt: meta.createdAt }
    } catch (cause) {
      loadError.value = cause instanceof Error ? cause.message : '课件读取失败，请重试。'
    }
  }
  page.value = 1
  loading.value = false
}

function locate(pointer: BlackboardPointer) {
  if (!document.value || pointer.page < 1 || pointer.page > document.value.pages.length) return
  page.value = pointer.page
  activePointer.value = pointer
  requestAnimationFrame(() => window.document.getElementById('courseware-frame-title')?.focus())
}

function onAnswer(answer: CoursewareAnswer) {
  board.value = answer.blackboard
}

onMounted(load)
</script>

<template>
  <div class="mx-auto max-w-[96rem]" data-od-id="courseware-reader">
    <header class="mb-4 flex flex-wrap items-start justify-between gap-3">
      <div class="min-w-0">
        <RouterLink to="/courseware" class="btn-ghost -ml-2 min-h-10 px-2 text-xs"><ArrowLeft class="size-4" aria-hidden="true" />返回课件</RouterLink>
        <div class="mt-1 flex flex-wrap items-center gap-2"><h1 class="break-words font-display text-[26px] font-medium leading-[1.4] text-ink md:text-3xl">{{ document?.title ?? '课件阅读' }}</h1><StatusChip v-if="route.params.id === 'demo-course'" label="演示课件" tone="neutral" /><StatusChip v-if="isLocal" label="仅本机预览" tone="neutral" /></div>
      </div>
      <RouterLink to="/library" class="btn-ghost min-h-10">个人空间</RouterLink>
    </header>

    <p v-if="isLocal" class="mb-4 rounded-xl border border-warn/30 bg-warn/[0.05] px-4 py-3 text-sm leading-7 text-ink-soft" role="note">这份课件只保存在当前标签页，尚未上传或计入个人空间。关闭标签页后可能无法再次打开。</p>
    <p v-if="loadError" class="card flex items-start gap-3 p-5 text-sm leading-7 text-danger" role="alert"><FileWarning class="mt-1 size-5 shrink-0" aria-hidden="true" />{{ loadError }} <RouterLink to="/courseware" class="ml-auto shrink-0 font-medium underline underline-offset-4">返回</RouterLink></p>
    <EmptyState v-else-if="loading" title="正在打开课件" desc="正在准备隔离阅读环境。" />
    <template v-else-if="document && current">
      <div class="grid min-w-0 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
        <section class="card min-w-0 overflow-hidden" aria-labelledby="courseware-frame-title">
          <div class="flex flex-wrap items-center justify-between gap-3 border-b border-line px-3 py-2.5 sm:px-4">
            <div class="flex min-w-0 items-center gap-2"><BookOpen class="size-4 shrink-0 text-ink-faint" aria-hidden="true" /><h2 id="courseware-frame-title" tabindex="-1" class="truncate text-sm font-medium text-ink focus:outline-none">{{ current.title }}</h2></div>
            <span class="shrink-0 text-xs tabular-nums text-ink-faint">{{ page }} / {{ document.pages.length }}</span>
          </div>
          <div class="flex gap-2 overflow-x-auto border-b border-line bg-paper p-2" role="tablist" aria-label="课件页码">
            <button v-for="item in document.pages" :key="item.number" type="button" role="tab" class="min-h-9 shrink-0 rounded-lg border px-3 text-xs" :class="page === item.number ? 'border-brand/30 bg-brand/[0.06] font-medium text-brand' : 'border-transparent text-ink-soft hover:bg-sand/50'" :aria-selected="page === item.number" @click="page = item.number">{{ item.number }}. {{ item.title }}</button>
          </div>
          <div v-if="activePointer" class="border-b border-brand/20 bg-brand/[0.04] px-4 py-2 text-xs leading-6 text-ink-soft" role="status">AI 指示：请在本页找到“{{ activePointer.quote }}”</div>
          <iframe
            :key="`${document.id}-${page}`"
            :srcdoc="frameSrc"
            :title="`第 ${page} 页：${current.title}`"
            class="block h-[58vh] min-h-[26rem] w-full bg-surface"
            sandbox=""
            referrerpolicy="no-referrer"
            allow=""
          />
          <div class="flex items-center justify-between gap-3 border-t border-line px-3 py-2.5 sm:px-4">
            <button type="button" class="btn-ghost min-h-10" :disabled="page <= 1" @click="page--"><ChevronLeft class="size-4" aria-hidden="true" />上一页</button>
            <p class="hidden items-center gap-1.5 text-2xs text-ink-faint sm:flex"><ShieldCheck class="size-3.5" aria-hidden="true" />无脚本 · 无表单 · 无外链导航</p>
            <button type="button" class="btn-ghost min-h-10" :disabled="page >= document.pages.length" @click="page++">下一页<ArrowRight class="size-4" aria-hidden="true" /></button>
          </div>
        </section>
        <CoursewareTutor :page="page" :page-text="current.text" :course-title="document.title" :courseware-id="document.id" @answer="onAnswer" />
      </div>
      <TeachingBlackboard v-if="board" class="mt-4" :board="board" @locate="locate" />
    </template>
  </div>
</template>
