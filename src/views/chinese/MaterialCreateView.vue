<script setup lang="ts">
import { reactive, ref } from 'vue'
import { isNavigationFailure, useRouter } from 'vue-router'
import { BookmarkPlus } from 'lucide-vue-next'
import { createWritingMaterial } from '@/api/chinese'
import OcrInput from '@/components/OcrInput.vue'
import WebSearchButton from '@/components/search/WebSearchButton.vue'
import CompositionExitHeader from './CompositionExitHeader.vue'
import WritingMasthead from './WritingMasthead.vue'
import { materialKinds, splitMaterialTags } from './materialForm'
import { appendRecognizedText, useWritingLeaveGuard, writingErrorText } from './writingDraft'

const router = useRouter()
const form = reactive({ kind: 'person', title: '', content: '', themes: '', angles: '', source: '', note: '' })
const initial = JSON.stringify(form)
const saving = ref(false)
const saved = ref(false)
const error = ref('')

useWritingLeaveGuard(() => !saved.value && JSON.stringify(form) !== initial, '素材还没有保存，确定离开吗？', () => saving.value)

function appendOcr(recognized: string) {
  if (!saving.value && !saved.value) form.content = appendRecognizedText(form.content, recognized)
}

async function saveMaterial() {
  if (saving.value || saved.value) return
  error.value = ''
  if (!form.title.trim() || !form.content.trim()) {
    error.value = '请填写标题和正文。'
    return
  }
  saving.value = true
  try {
    await createWritingMaterial({
      kind: form.kind,
      title: form.title.trim(),
      content: form.content.trim(),
      themes: splitMaterialTags(form.themes),
      angles: splitMaterialTags(form.angles),
      source: form.source.trim() || null,
      note: form.note.trim() || null,
    })
    saved.value = true
  } catch (err) {
    error.value = `保存失败：${writingErrorText(err)}`
  } finally {
    saving.value = false
  }
  if (!saved.value) return

  try {
    const failure = await router.push('/chinese/materials')
    if (isNavigationFailure(failure)) error.value = '素材已保存，点右上角「退出」返回素材库。'
  } catch {
    error.value = '素材已保存，点右上角「退出」返回素材库。'
  }
}
</script>

<template>
  <div class="min-w-0">
    <CompositionExitHeader title="录入写作素材" to="/chinese/materials" />
    <WritingMasthead
      class="mt-4"
      title="录入写作素材"
      description="记下正文和出处，下次写作直接用。"
      artwork="material"
    />

    <div class="mb-3 flex justify-end">
      <WebSearchButton default-target="material" />
    </div>

    <form class="card min-w-0 p-4 sm:p-6" novalidate @submit.prevent="saveMaterial">
      <div class="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(15rem,0.48fr)]">
        <div class="min-w-0 space-y-4">
          <div class="grid gap-4 sm:grid-cols-[minmax(0,1fr)_minmax(8rem,0.43fr)]">
            <div>
              <label class="label" for="material-title">标题</label>
              <input id="material-title" v-model="form.title" class="input" placeholder="给素材起个好找的标题" required :disabled="saving || saved" />
            </div>
            <div>
              <label class="label" for="material-kind">类型</label>
              <select id="material-kind" v-model="form.kind" class="input" :disabled="saving || saved">
                <option v-for="kind in materialKinds" :key="kind.key" :value="kind.key">{{ kind.label }}</option>
              </select>
            </div>
          </div>
          <div>
            <label class="label" for="material-content">素材正文</label>
            <textarea
              id="material-content"
              v-model="form.content"
              rows="7"
              class="input block resize-y !text-base sm:min-h-[17rem]"
              placeholder="输入、粘贴或拍照识别一段想留存的内容。"
              aria-describedby="material-ocr-hint"
              required
              :disabled="saving || saved"
            />
          </div>
          <div class="space-y-2">
            <OcrInput :disabled="saving || saved" @recognized="appendOcr" />
            <p id="material-ocr-hint" class="text-xs leading-5 text-ink-faint">识别文字追加到文末，保存前可校对。</p>
          </div>
        </div>

        <section class="min-w-0 space-y-3.5 rounded-xl border border-line bg-sand/20 p-4" aria-label="归类与出处">
          <h2 class="font-display text-lg font-medium text-ink">归类与出处 <span class="text-xs text-ink-faint">（可选）</span></h2>
          <div>
            <label class="label" for="material-source">来源</label>
            <input id="material-source" v-model="form.source" class="input" placeholder="人物、出处或机构" :disabled="saving || saved" />
          </div>
          <div>
            <label class="label" for="material-themes">适用主题</label>
            <input id="material-themes" v-model="form.themes" class="input" placeholder="如：边界，自律" :disabled="saving || saved" />
          </div>
          <div>
            <label class="label" for="material-angles">适用角度</label>
            <input id="material-angles" v-model="form.angles" class="input" placeholder="如：心理边界" :disabled="saving || saved" />
            <p class="mt-1 text-xs leading-5 text-ink-faint">多个主题或角度用逗号分隔。</p>
          </div>
          <div>
            <label class="label" for="material-note">备注</label>
            <input id="material-note" v-model="form.note" class="input" placeholder="记下引用思路或个人批注" :disabled="saving || saved" />
          </div>
        </section>
      </div>

      <div class="mt-5 flex flex-wrap items-center gap-3 border-t border-line pt-4">
        <button type="submit" class="btn-ink" :disabled="saving || saved">
          <BookmarkPlus class="h-4 w-4" aria-hidden="true" />{{ saving ? '保存中…' : '保存素材' }}
        </button>
        <p v-if="error" class="text-sm text-danger" role="alert">{{ error }}</p>
      </div>
    </form>
  </div>
</template>
