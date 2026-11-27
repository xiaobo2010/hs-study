<script setup lang="ts">
import { computed, ref } from 'vue'
import { ExternalLink } from 'lucide-vue-next'
import type { CoachWebSourcesArtifact } from '@/types/coach'
import { safeWebUrl } from '@/api/web-search'
import { DEFAULT_MATERIAL_KIND, isSourceSaved, saveSource, type SourceSaveItem, type SourceSaveTarget } from './sourceSave'

const props = defineProps<{ artifact: CoachWebSourcesArtifact }>()

const saving = ref('')
const hint = ref('')

const rows = computed(() =>
  props.artifact.results.map((result) => ({ result, url: safeWebUrl(result.url) })),
)

function itemFor(result: CoachWebSourcesArtifact['results'][number], url: string): SourceSaveItem {
  return {
    title: result.title,
    url,
    content: result.content,
    query: props.artifact.query,
    provider: props.artifact.provider,
    searchedAt: props.artifact.searchedAt,
    fetchedAt: props.artifact.fetchedAt,
    requestId: props.artifact.requestId,
    truncated: result.truncated,
  }
}

function hasBody(result: CoachWebSourcesArtifact['results'][number]): boolean {
  return result.content.trim() !== ''
}

function savedState(result: CoachWebSourcesArtifact['results'][number], url: string | null, target: SourceSaveTarget): boolean {
  return url ? isSourceSaved(target, itemFor(result, url), DEFAULT_MATERIAL_KIND) : false
}

function hostOf(url: string): string {
  try {
    return new URL(url).hostname
  } catch {
    return ''
  }
}

async function save(index: number, target: SourceSaveTarget): Promise<void> {
  const row = rows.value[index]
  if (!row || !row.url || !hasBody(row.result) || saving.value) return
  saving.value = `${target}:${index}`
  hint.value = ''
  try {
    await saveSource(target, itemFor(row.result, row.url), DEFAULT_MATERIAL_KIND)
  } catch {
    hint.value = '保存失败，草稿还在'
  } finally {
    saving.value = ''
  }
}
</script>

<template>
  <div class="p-3">
    <p class="text-2xs text-ink-faint">
      查询：{{ artifact.query }}
      <span v-if="artifact.truncated" class="chip ml-1 border border-warn/30 text-warn">已截断</span>
    </p>
    <ul class="mt-2 space-y-2">
      <li v-for="(row, index) in rows" :key="row.result.url" class="rounded-lg bg-surface/70 p-2.5">
        <div class="flex flex-wrap items-baseline gap-2">
          <a
            v-if="row.url"
            class="min-w-0 break-words text-sm font-medium text-ink underline-offset-4 hover:underline"
            :href="row.url"
            target="_blank"
            rel="noopener noreferrer"
          >{{ row.result.title }}<ExternalLink class="ml-1 inline h-3 w-3" aria-hidden="true" /></a>
          <b v-else class="min-w-0 break-words text-sm font-medium text-ink">{{ row.result.title }}</b>
          <span class="chip shrink-0 border border-warn/30 text-warn">待核实</span>
          <span v-if="row.result.truncated" class="chip shrink-0 border border-warn/30 text-warn">已截断</span>
        </div>
        <p v-if="row.url" class="mt-0.5 break-all text-2xs text-ink-faint">{{ hostOf(row.url) }}</p>
        <p v-if="row.result.publishedDate" class="mt-0.5 text-2xs text-ink-faint">{{ row.result.publishedDate }}</p>
        <p class="mt-1 break-words text-xs leading-6 text-ink-soft">{{ row.result.content.slice(0, 160) }}</p>
        <div class="mt-1.5 flex flex-wrap gap-2">
          <button
            type="button"
            class="btn-ghost h-8 disabled:opacity-40"
            :disabled="!row.url || !hasBody(row.result) || saving !== '' || savedState(row.result, row.url, 'library')"
            @click="save(index, 'library')"
          >{{ savedState(row.result, row.url, 'library') ? '已存' : '存个人空间' }}</button>
          <button
            type="button"
            class="btn-ghost h-8 disabled:opacity-40"
            :disabled="!row.url || !hasBody(row.result) || saving !== '' || savedState(row.result, row.url, 'material')"
            @click="save(index, 'material')"
          >{{ savedState(row.result, row.url, 'material') ? '已存' : '存素材库' }}</button>
        </div>
      </li>
    </ul>
    <p v-if="hint" class="mt-2 text-xs leading-6 text-warn" role="status">{{ hint }}</p>
  </div>
</template>
