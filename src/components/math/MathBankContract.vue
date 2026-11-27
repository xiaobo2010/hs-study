<script setup lang="ts">
import { ref } from 'vue'
import { BookOpenText, ChevronDown, ScrollText } from 'lucide-vue-next'
import { CONTRACT_SECTIONS, ROLE_NOTES, RULE_LIST, WORKFLOW_STEPS } from './MathBankContract'

const open = ref(false)
const openSection = ref<string | null>(CONTRACT_SECTIONS[0]?.id ?? null)

function toggleSection(id: string) {
  openSection.value = openSection.value === id ? null : id
}
</script>

<template>
  <section class="card p-4 sm:p-5" aria-label="收录契约与操作流程">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div class="min-w-0">
        <p class="flex items-center gap-2 text-sm font-medium text-math">
          <ScrollText class="h-4 w-4" aria-hidden="true" /> 收录契约与操作流程
        </p>
        <p class="mt-1 text-xs leading-5 text-ink-soft">五步流程 · 六条约定：怎么找题、怎么进题库、哪些事不会做。</p>
      </div>
      <button
        type="button"
        class="btn-ghost min-h-9 shrink-0 px-3 text-xs"
        :aria-expanded="open"
        aria-label="展开或收起收录契约"
        @click="open = !open"
      >
        {{ open ? '收起' : '展开' }}
        <ChevronDown class="h-4 w-4 transition-transform" :class="{ 'rotate-180': open }" aria-hidden="true" />
      </button>
    </div>

    <ol class="mt-3 flex flex-wrap gap-2" aria-label="操作流程">
      <li
        v-for="step in WORKFLOW_STEPS"
        :key="step.id"
        class="rounded-full border border-line bg-sand/40 px-3 py-1 text-2xs text-ink-soft"
        :title="step.hint"
      >
        <span class="font-medium text-ink">{{ step.title }}</span>
        <span class="ml-1.5 hidden sm:inline">{{ step.hint }}</span>
      </li>
    </ol>

    <div class="grid transition-[grid-template-rows] duration-300 ease-out" :style="{ gridTemplateRows: open ? '1fr' : '0fr' }">
      <div class="overflow-hidden">
        <div class="pt-4">
          <ul class="space-y-1.5 rounded-xl bg-sand/40 px-4 py-3">
            <li v-for="rule in RULE_LIST" :key="rule" class="flex items-baseline gap-2 text-sm leading-6 text-ink">
              <span class="h-1.5 w-1.5 shrink-0 translate-y-[-0.15em] rounded-full bg-math" aria-hidden="true" />
              {{ rule }}
            </li>
          </ul>

          <ul class="mt-3 space-y-1">
            <li v-for="note in ROLE_NOTES" :key="note" class="text-xs leading-5 text-ink-faint">{{ note }}</li>
          </ul>

          <div class="mt-4 divide-y divide-line rounded-xl border border-line">
            <div v-for="section in CONTRACT_SECTIONS" :key="section.id">
              <button
                type="button"
                class="flex w-full items-center justify-between gap-3 px-4 py-3 text-left"
                :aria-expanded="openSection === section.id"
                @click="toggleSection(section.id)"
              >
                <span class="flex min-w-0 items-center gap-2 text-sm font-medium text-ink">
                  <BookOpenText class="h-4 w-4 shrink-0 text-math" aria-hidden="true" />
                  {{ section.title }}
                </span>
                <ChevronDown
                  class="h-4 w-4 shrink-0 text-ink-soft transition-transform"
                  :class="{ 'rotate-180': openSection === section.id }"
                  aria-hidden="true"
                />
              </button>
              <div class="grid transition-[grid-template-rows] duration-300 ease-out" :style="{ gridTemplateRows: openSection === section.id ? '1fr' : '0fr' }">
                <div class="overflow-hidden">
                  <div class="px-4 pb-4 pl-10">
                    <p class="text-sm leading-7 text-ink-soft">{{ section.body }}</p>
                    <ul class="mt-2 space-y-1">
                      <li v-for="point in section.points" :key="point" class="text-xs leading-5 text-ink-faint">· {{ point }}</li>
                    </ul>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </section>
</template>
