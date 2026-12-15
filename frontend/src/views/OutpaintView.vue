<script setup lang="ts">
import { ref } from 'vue'
import { api } from '@/api/client'
import { useTaskStore } from '@/stores/task'
import RatioSelector from '@/components/RatioSelector.vue'
import DirectionChips from '@/components/DirectionChips.vue'
import ParamNumberField from '@/components/ParamNumberField.vue'
import ImageGallery from '@/components/ImageGallery.vue'
import FileDropUpload from '@/components/FileDropUpload.vue'
import FieldGroup from '@/components/FieldGroup.vue'
import Badge from '@/components/Badge.vue'
import { useI18n } from '@/i18n'

const { t } = useI18n()

const store = useTaskStore()

const imageFile = ref<File | null>(null)
const prompt = ref('')
const targetRatio = ref('16:9')
const direction = ref('right')
const fill = ref('edge')
const steps = ref(20)
const seed = ref(0)
const busy = ref(false)
const error = ref('')
const originalUrl = ref('')

const latestTask = ref<any>(null)

const RATIOS = [
  { value: '16:9', label: '16:9' },
  { value: '9:16', label: '9:16' },
  { value: '1:1', label: '1:1' },
  { value: '4:3', label: '4:3' },
  { value: '3:4', label: '3:4' },
]

const DIRECTIONS = [
  { value: 'right', label: '向右' },
  { value: 'left', label: '向左' },
  { value: 'up', label: '向上' },
  { value: 'down', label: '向下' },
  { value: 'all', label: '四周' },
]

const FILLS = [
  { value: 'edge', label: '边缘延伸' },
  { value: 'white', label: '白色' },
  { value: 'gray', label: '灰色' },
]

function onImage(f: File) {
  imageFile.value = f
  originalUrl.value = URL.createObjectURL(f)
}

async function submit() {
  if (!imageFile.value) {
    error.value = t('edit.requireOriginal')
    return
  }
  error.value = ''
  busy.value = true
  try {
    const form = new FormData()
    form.append('image', imageFile.value)
    form.append('prompt', prompt.value)
    form.append('target_ratio', targetRatio.value)
    form.append('direction', direction.value)
    form.append('fill', fill.value)
    form.append('num_inference_steps', String(steps.value))
    form.append('seed', seed.value ? String(seed.value) : '')
    const res = await api.submitOutpaint(form)
    store.track(res.task_id, 'outpaint')
    latestTask.value = store.tasks[res.task_id]
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="workspace">
    <section class="panel card">
      <h2 class="panel-title">
        {{ t('outpaint.title') }}
        <Badge type="brand" :dot="false">{{ t('outpaint.badge') }}</Badge>
      </h2>

      <FieldGroup :title="t('edit.srcSingle')">
        <label>{{ t('upscale.src') }}</label>
        <FileDropUpload @file="onImage" />
      </FieldGroup>

      <FieldGroup :title="t('outpaint.settings')">
        <label>{{ t('outpaint.ratio') }}</label>
        <RatioSelector v-model="targetRatio" :options="RATIOS" />

        <label>{{ t('outpaint.direction') }}</label>
        <DirectionChips v-model="direction" :options="DIRECTIONS" />

        <label>{{ t('outpaint.fill') }}</label>
        <RatioSelector v-model="fill" :options="FILLS" />

        <label>{{ t('outpaint.promptLabel') }}</label>
        <textarea v-model="prompt" rows="2" :placeholder="t('outpaint.promptPlaceholder')"></textarea>

        <div class="fields-grid">
          <ParamNumberField v-model="steps" :min="10" :max="40" :label="t('edit.steps')" />
          <ParamNumberField v-model="seed" :min="0" :max="999999999" :label="t('edit.seed')" />
        </div>
      </FieldGroup>

      <div class="execute">
        <div v-if="error" class="error">{{ error }}</div>
        <button class="btn generate" :disabled="busy || store.activeCount > 0" @click="submit">
          {{ busy ? t('edit.submitting') : t('outpaint.start') }}
        </button>
        <div v-if="store.activeCount > 0" class="queue-hint">{{ t('edit.queueHint') }}</div>
      </div>
    </section>

    <section class="panel card result-panel">
      <h2 class="panel-title">
        {{ t('edit.result') }}
        <Badge v-if="latestTask && latestTask.status === 'succeeded'" type="ok">{{ t('edit.success') }}</Badge>
        <Badge v-else-if="latestTask && (latestTask.status === 'running' || latestTask.status === 'queued')" type="warn">{{ t('edit.running') }}</Badge>
        <Badge v-else type="idle">{{ t('edit.idle') }}</Badge>
      </h2>
      <div v-if="latestTask && latestTask.status !== 'succeeded'" class="empty">
        {{ latestTask.status === 'queued' ? t('edit.queuedWait') : t('edit.processing') }}
      </div>
      <ImageGallery
        v-if="store.lastResult && store.lastResult.outputs.length"
        :images="store.lastResult.outputs"
        :compare-with="originalUrl"
        :compare-labels="{ left: t('gal.original'), right: t('outpaint.resultRight') }"
      />
      <div v-else class="empty">{{ t('outpaint.empty') }}</div>
    </section>
  </div>
</template>

<style scoped>
.workspace {
  display: grid;
  grid-template-columns: 360px 1fr;
  gap: 16px;
  align-items: start;
}
.panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.panel-title {
  margin: 0 0 4px;
  font-size: 15px;
  display: flex;
  align-items: center;
  gap: 8px;
}
.fields-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}
.execute {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-top: 12px;
  border-top: 1px solid var(--border);
}
.generate {
  background: var(--gradient-brand);
  box-shadow: 0 2px 10px rgba(99, 102, 241, 0.3);
}
.generate:hover {
  filter: brightness(1.1);
}
textarea {
  resize: vertical;
  min-height: 50px;
}
.error {
  color: var(--danger);
  font-size: 12px;
}
.queue-hint {
  font-size: 11px;
  color: var(--warn);
}
.empty {
  color: var(--text-faint);
  font-size: 13px;
  padding: 24px 0;
  text-align: center;
}

@media (max-width: 640px) {
  .workspace {
    grid-template-columns: 1fr;
    gap: 12px;
  }
  .result-split,
  .two-col,
  .fields-grid {
    grid-template-columns: 1fr;
  }
  .result-split,
  .history-area {
    height: auto;
    min-height: 0;
  }
  .preview-area {
    min-height: 280px;
  }
}
</style>
