<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useWenshuLibrary } from './wenshuApi'
import WenshuState from './WenshuState.vue'

const { state: lib, ensure, reload } = useWenshuLibrary()
const open = ref<Set<number>>(new Set([0]))

onMounted(() => { void ensure() })

function toggle(i: number): void {
  const next = new Set(open.value)
  if (next.has(i)) next.delete(i)
  else next.add(i)
  open.value = next
}
</script>

<template>
  <div class="min-w-0">
    <WenshuState
      :loading="lib.loading && !lib.loaded"
      :error="lib.error && !lib.loaded ? lib.error : ''"
      :empty="lib.loaded && !lib.data?.cognition"
      empty-title="高分认知还没有内容"
      empty-text="这份拆解来自对考场高分范文的反向分析，内容导入完成后即可查看。"
      @retry="reload"
    />

    <template v-if="lib.data?.cognition">
      <section class="card min-w-0 p-5 sm:p-6">
        <h2 class="font-display text-xl font-medium text-ink">高分作文的解剖图</h2>
        <p class="mt-2 break-words text-sm leading-7 text-ink-soft">{{ lib.data.cognition.intro }}</p>
      </section>

      <section class="card mt-4 min-w-0 p-5 sm:p-6" aria-label="评分模型">
        <h2 class="font-display text-xl font-medium text-ink">评分模型</h2>
        <div class="mt-4 space-y-4">
          <div v-for="row in lib.data.cognition.score_model" :key="row.name" class="rounded-xl bg-ink/[0.03] p-4">
            <div class="flex items-baseline gap-2">
              <b class="font-display text-lg font-medium text-ink">{{ row.name }}</b>
              <span class="chip border border-chinese/25 text-chinese">{{ row.score }} 分</span>
            </div>
            <ul class="mt-2 space-y-1">
              <li v-for="item in row.items" :key="item" class="break-words text-sm leading-7 text-ink-soft">· {{ item }}</li>
            </ul>
          </div>
        </div>
      </section>

      <section class="mt-4" aria-label="七个可以练的动作">
        <h2 class="font-display text-xl font-medium text-ink">可以练的动作</h2>
        <p class="mt-1 text-sm leading-6 text-ink-soft">按考场上的顺序排。点开每一条看证据与做法。</p>
        <div class="mt-3 space-y-2.5">
          <div
            v-for="(d, i) in lib.data.cognition.dimensions"
            :key="d.name"
            class="card min-w-0"
            :class="open.has(i) ? 'border-chinese/25' : ''"
          >
            <button type="button" class="flex min-h-11 w-full items-center gap-2.5 px-4 py-3 text-left" :aria-expanded="open.has(i)" @click="toggle(i)">
              <span class="grid h-6 w-6 shrink-0 place-items-center rounded-full border border-chinese/40 text-xs font-medium text-chinese">{{ i + 1 }}</span>
              <b class="min-w-0 break-words font-display text-lg font-medium text-ink">{{ d.name }}</b>
              <span class="ml-auto shrink-0 text-ink-faint transition-transform" :class="open.has(i) ? 'rotate-90' : ''">▸</span>
            </button>
            <div v-if="open.has(i)" class="space-y-3 border-t border-line px-4 py-4">
              <p class="break-words text-[15px] leading-7 text-ink">{{ d.claim }}</p>
              <div>
                <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">范文证据</p>
                <p class="mt-1.5 break-words whitespace-pre-wrap rounded-xl bg-ink/[0.03] p-3.5 text-sm leading-7 text-ink-soft">{{ d.evidence }}</p>
              </div>
              <div>
                <p class="text-xs font-medium tracking-[0.12em] text-ink-faint">怎么做</p>
                <ul class="mt-1.5 space-y-1">
                  <li v-for="x in d.howto" :key="x" class="break-words text-sm leading-7 text-ink-soft">· {{ x }}</li>
                </ul>
              </div>
              <p class="break-words rounded-xl bg-warn/[0.05] px-3.5 py-2.5 text-sm leading-6 text-warn">易错：{{ d.trap }}</p>
            </div>
          </div>
        </div>
      </section>

      <section class="mt-6" aria-label="素材经营">
        <h2 class="font-display text-xl font-medium text-ink">素材经营</h2>
        <p class="mt-1 text-sm leading-6 text-ink-soft">同样的素材，不同的人写出来是两个分数，差别在这几件事上。</p>
        <div class="mt-3 grid gap-3 sm:grid-cols-2">
          <div v-for="(t, i) in lib.data.cognition.material_craft" :key="i" class="card min-w-0 p-4">
            <p class="break-words text-sm leading-7 text-ink-soft">{{ t }}</p>
          </div>
        </div>
      </section>

      <section class="mt-6" aria-label="真实失分点">
        <h2 class="font-display text-xl font-medium text-ink">真实失分点</h2>
        <p class="mt-1 text-sm leading-6 text-ink-soft">全部来自对上万字段点评的归纳，是考场卷子上真的扣了分的地方。</p>
        <div class="mt-3 grid gap-3 sm:grid-cols-2">
          <div v-for="d in lib.data.cognition.deductions" :key="d.name" class="card min-w-0 border-l-2 border-danger p-4">
            <b class="break-words font-display text-lg font-medium text-danger">{{ d.name }}</b>
            <p class="mt-2 break-words text-sm leading-7 text-ink-soft">卷面：{{ d.case }}</p>
            <p class="mt-1.5 break-words text-sm leading-7 text-ink-soft">改法：{{ d.fix }}</p>
          </div>
        </div>
      </section>

      <section class="card mt-6 min-w-0 p-5 sm:p-6" aria-label="提分路径">
        <h2 class="font-display text-xl font-medium text-ink">提分路径</h2>
        <p class="mt-1 text-sm leading-6 text-ink-soft">按分数段对症，不跳级，每一步都有明确动作。</p>
        <div class="mt-4 space-y-3">
          <div v-for="s in lib.data.cognition.upgrade_path" :key="s.stage" class="flex flex-col items-start gap-1.5 sm:flex-row sm:gap-4">
            <span class="chip shrink-0 border border-chinese/25 text-chinese">{{ s.stage }}</span>
            <p class="min-w-0 break-words text-sm leading-7 text-ink-soft">{{ s.action }}</p>
          </div>
        </div>
      </section>
    </template>
  </div>
</template>
