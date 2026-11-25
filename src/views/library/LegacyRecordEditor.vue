<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { Plus, Save, Trash2, X } from 'lucide-vue-next'
import { useWenshuMe } from '@/views/chinese/wenshuStore'
import type { WenshuEssay, WenshuMaterial, WenshuMyPassage } from '@/views/chinese/wenshuTypes'
import LegacyStatus from './LegacyStatus.vue'
import { sameSession, sessionKey } from './sessionIdentity'
import {
  fmtLegacyTime,
  joinTags,
  legacyKindLabels,
  legacyRecord,
  legacyWritable,
  removeLegacyCard,
  removeLegacyEssay,
  removeLegacyPassage,
  splitTags,
  updateLegacyCard,
  updateLegacyEssay,
  updateLegacyPassage,
  type LegacyKind,
} from './writingSpaces'

const props = defineProps<{ kind: LegacyKind; id: string }>()

const emit = defineEmits<{ deleted: [kind: LegacyKind, id: string] }>()

const { state: meState, me, ensure } = useWenshuMe()

const record = computed<WenshuMaterial | WenshuEssay | WenshuMyPassage | null>(() => legacyRecord(me, props.kind, props.id))
const writable = computed(() => legacyWritable(meState) && record.value !== null)

const form = reactive({
  title: '',
  text: '',
  quote: '',
  usage: '',
  themes: '',
  source: '',
  frame: '',
  hint: '',
  paras: [] as string[],
})

const seededKey = ref('')
const seededOwner = ref('')
const busy = ref(false)
const error = ref('')
const deleteArmed = ref(false)
let alive = true

onBeforeUnmount(() => {
  alive = false
})

function guardWrite(): boolean {
  if (!alive) return false
  if (!seededOwner.value) seededOwner.value = sessionKey()
  if (!sameSession(seededOwner.value)) {
    error.value = '账号已切换，这条档案的改动没有写入，请重新打开。'
    return false
  }
  return true
}

function seed() {
  const key = `${props.kind}:${props.id}`
  if (seededKey.value === key) return
  const rec = record.value
  if (!rec) return
  seededKey.value = key
  seededOwner.value = sessionKey()
  error.value = ''
  deleteArmed.value = false
  if (props.kind === 'card') {
    const card = rec as WenshuMaterial
    form.title = card.title || ''
    form.text = card.text || ''
    form.quote = card.quote || ''
    form.usage = card.usage || ''
    form.themes = joinTags(card.themes)
    form.source = card.source || ''
  } else if (props.kind === 'essay') {
    const essay = rec as WenshuEssay
    form.title = essay.title || ''
    form.paras = [...(essay.paras ?? [])]
  } else {
    const passage = rec as WenshuMyPassage
    form.text = passage.text || ''
    form.source = passage.source || ''
    form.frame = passage.frame === '（待整理）' ? '' : passage.frame || ''
    form.hint = passage.hint || ''
    form.themes = joinTags(passage.themes)
  }
}

watch([record, () => props.kind, () => props.id], seed, { immediate: true })

const passageAt = computed<number | null>(() => {
  const rec = record.value
  return rec && 'at' in rec ? rec.at : null
})

const essay = computed<WenshuEssay | null>(() => (props.kind === 'essay' ? (record.value as WenshuEssay | null) : null))

const dirty = computed(() => {
  const rec = record.value
  if (!rec) return false
  if (props.kind === 'card') {
    const card = rec as WenshuMaterial
    return form.title.trim() !== (card.title || '')
      || form.text.trim() !== (card.text || '')
      || form.quote.trim() !== (card.quote || '')
      || form.usage.trim() !== (card.usage || '')
      || form.source.trim() !== (card.source || '')
      || joinTags(splitTags(form.themes)) !== joinTags(card.themes)
  }
  if (props.kind === 'essay') {
    const essay = rec as WenshuEssay
    return form.title.trim() !== (essay.title || '')
      || form.paras.length !== (essay.paras ?? []).length
      || form.paras.some((p, i) => p !== (essay.paras ?? [])[i])
  }
  const passage = rec as WenshuMyPassage
  return form.text.trim() !== (passage.text || '')
    || form.source.trim() !== (passage.source || '')
    || form.frame.trim() !== (passage.frame === '（待整理）' ? '' : passage.frame || '')
    || form.hint.trim() !== (passage.hint || '')
    || joinTags(splitTags(form.themes)) !== joinTags(passage.themes)
})

function save() {
  if (busy.value || !writable.value || !dirty.value) return
  if (!guardWrite()) return
  error.value = ''
  let hit = false
  if (props.kind === 'card') {
    const text = form.text.trim()
    if (!text) {
      error.value = '素材表述不能为空。'
      return
    }
    hit = updateLegacyCard(props.id, {
      title: form.title.trim() || '未命名素材',
      text,
      quote: form.quote.trim() || undefined,
      usage: form.usage.trim() || undefined,
      source: form.source.trim() || undefined,
      themes: splitTags(form.themes),
    })
  } else if (props.kind === 'essay') {
    const paras = form.paras.map((p) => p.trim()).filter(Boolean)
    if (!paras.length) {
      error.value = '习作正文不能为空。'
      return
    }
    hit = updateLegacyEssay(props.id, { title: form.title.trim() || '未命名习作', paras })
  } else {
    const text = form.text.trim()
    if (!text) {
      error.value = '语段正文不能为空。'
      return
    }
    hit = updateLegacyPassage(props.id, {
      text,
      source: form.source.trim() || '我写的',
      frame: form.frame.trim() || '（待整理）',
      hint: form.hint.trim() || '这是我自己的语段，骨架和「为什么好」可以慢慢补。',
      themes: splitTags(form.themes),
    })
  }
  if (!hit) {
    error.value = '这条记录已经不在档案里了，可能刚被删掉。'
    return
  }
  seededKey.value = ''
  seed()
}

function remove() {
  if (!writable.value) return
  if (!guardWrite()) return
  if (!deleteArmed.value) {
    deleteArmed.value = true
    return
  }
  error.value = ''
  const hit = props.kind === 'card'
    ? removeLegacyCard(props.id)
    : props.kind === 'essay'
      ? removeLegacyEssay(props.id)
      : removeLegacyPassage(props.id)
  if (!hit) {
    error.value = '这条记录已经不在档案里了。'
    deleteArmed.value = false
    return
  }
  emit('deleted', props.kind, props.id)
}

function addPara() {
  form.paras.push('')
}

function dropPara(index: number) {
  form.paras.splice(index, 1)
}
</script>

<template>
  <div class="space-y-5">
    <div class="flex flex-wrap items-center gap-1.5">
      <span class="chip border border-warn/30 bg-warn/[0.06] text-warn">旧版档案</span>
      <span class="chip border border-line text-ink-soft">{{ legacyKindLabels[kind] }}</span>
      <span v-if="passageAt" class="ml-auto text-2xs text-ink-faint">{{ fmtLegacyTime(passageAt) }}</span>
    </div>

    <LegacyStatus compact />

    <p v-if="!record" class="rounded-xl border-l-2 border-warn bg-warn/[0.04] p-3.5 text-sm leading-6 text-ink-soft" role="alert">
      这条记录不在旧版档案里了，可能已被删除。
    </p>

    <template v-else>
      <p v-if="!writable" class="rounded-xl bg-ink/[0.04] p-3 text-xs leading-6 text-ink-faint" role="status">
        旧版档案{{ meState.loaded ? '有冲突待处理' : '还没读进来' }}，先处理好上面的提示再改。
        <button v-if="!meState.loaded && !meState.loading" type="button" class="btn-ghost ml-2 h-8" @click="ensure()">读取档案</button>
      </p>

      <template v-if="kind === 'card'">
        <div>
          <label for="legacy-card-title" class="label">标题</label>
          <input id="legacy-card-title" v-model="form.title" class="input" maxlength="80" :disabled="!writable || busy" />
        </div>
        <div>
          <label for="legacy-card-text" class="label">素材表述</label>
          <textarea id="legacy-card-text" v-model="form.text" class="input min-h-40 leading-7" :disabled="!writable || busy" />
        </div>
        <div>
          <label for="legacy-card-quote" class="label">原文金句</label>
          <textarea id="legacy-card-quote" v-model="form.quote" class="input min-h-20 leading-6" :disabled="!writable || busy" />
        </div>
        <div class="grid gap-4 sm:grid-cols-2">
          <div>
            <label for="legacy-card-themes" class="label">主题</label>
            <input id="legacy-card-themes" v-model="form.themes" class="input" placeholder="用逗号分隔" :disabled="!writable || busy" />
          </div>
          <div>
            <label for="legacy-card-usage" class="label">适用</label>
            <input id="legacy-card-usage" v-model="form.usage" class="input" :disabled="!writable || busy" />
          </div>
        </div>
        <div>
          <label for="legacy-card-source" class="label">来源</label>
          <input id="legacy-card-source" v-model="form.source" class="input" maxlength="200" :disabled="!writable || busy" />
        </div>
      </template>

      <template v-else-if="kind === 'essay'">
        <div>
          <label for="legacy-essay-title" class="label">标题</label>
          <input id="legacy-essay-title" v-model="form.title" class="input" maxlength="80" :disabled="!writable || busy" />
        </div>
        <div class="space-y-3">
          <p class="label">正文（按段落保存，删空的段落会被移除）</p>
          <div v-for="(para, index) in form.paras" :key="index" class="flex gap-2">
            <textarea v-model="form.paras[index]" class="input min-h-24 leading-7" :aria-label="`第 ${index + 1} 段`" :disabled="!writable || busy" />
            <button type="button" class="btn-ghost h-11 w-11 shrink-0 !px-0" :aria-label="`删掉第 ${index + 1} 段`" :disabled="!writable || busy" @click="dropPara(index)"><X class="size-4" /></button>
          </div>
          <button type="button" class="btn-ghost min-h-10" :disabled="!writable || busy" @click="addPara"><Plus class="size-4" />加一段</button>
        </div>
        <p v-if="essay && (essay.score || essay.exam)" class="text-xs leading-6 text-ink-faint">
          {{ essay.exam ? `考试：${essay.exam}` : '' }}
          {{ essay.score ? ` · 评价：${essay.score}` : '' }}
        </p>
      </template>

      <template v-else>
        <div>
          <label for="legacy-passage-text" class="label">语段正文</label>
          <textarea id="legacy-passage-text" v-model="form.text" class="input min-h-40 leading-7" :disabled="!writable || busy" />
        </div>
        <div class="grid gap-4 sm:grid-cols-2">
          <div>
            <label for="legacy-passage-source" class="label">来源</label>
            <input id="legacy-passage-source" v-model="form.source" class="input" maxlength="200" :disabled="!writable || busy" />
          </div>
          <div>
            <label for="legacy-passage-themes" class="label">主题</label>
            <input id="legacy-passage-themes" v-model="form.themes" class="input" placeholder="用逗号分隔" :disabled="!writable || busy" />
          </div>
        </div>
        <div>
          <label for="legacy-passage-frame" class="label">骨架</label>
          <input id="legacy-passage-frame" v-model="form.frame" class="input" :disabled="!writable || busy" />
        </div>
        <div>
          <label for="legacy-passage-hint" class="label">为什么好</label>
          <textarea id="legacy-passage-hint" v-model="form.hint" class="input min-h-20 leading-6" :disabled="!writable || busy" />
        </div>
      </template>
    </template>

    <p v-if="error" class="text-xs leading-6 text-danger" role="alert">{{ error }}</p>

    <button v-if="record" type="button" class="btn-ink min-h-11 w-full" :disabled="!writable || busy || !dirty" @click="save">
      <Save class="size-4" />{{ busy ? '保存中…' : '保存修改' }}
    </button>
    <p v-if="record && dirty && !error" class="text-xs text-ink-faint" role="status">有未保存的修改</p>

    <button v-if="record" type="button" class="btn-ghost min-h-11 w-full text-danger" :disabled="!writable || busy" @click="remove">
      <Trash2 class="size-4" />{{ deleteArmed ? '再次点击，确认删除' : `删除${legacyKindLabels[kind]}` }}
    </button>
    <p class="text-xs leading-6 text-ink-faint">旧版档案改动会自动保存到你的「我的练习」数据，保存状态见上方提示。</p>
  </div>
</template>
