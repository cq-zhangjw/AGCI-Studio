<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api, assetUrl } from '@/api/client'
import { downloadImage } from '@/utils/download'
import { useTaskStore } from '@/stores/task'
import ParamNumberField from '@/components/ParamNumberField.vue'
import RatioSelector from '@/components/RatioSelector.vue'
import HistoryGallery from '@/components/HistoryGallery.vue'
import FileDropUpload from '@/components/FileDropUpload.vue'
import FieldGroup from '@/components/FieldGroup.vue'
import Badge from '@/components/Badge.vue'
import PromptOptimizerModal from '@/components/PromptOptimizerModal.vue'
import type { OutputRun } from '@/types'

const store = useTaskStore()

const FPS = 24
const MIN_SECONDS = 8 / FPS
const MAX_SECONDS = 345 / FPS

const prompt = ref('参考图中的茶壶缓缓转动，蒸汽从壶嘴飘出，光线柔和自然。')
const promptEn = ref('')
const translating = ref(false)
const ratio = ref('16:9')
// 时长以「秒」为输入；帧数 = round(秒 × fps)，约束 8~345 帧
const seconds = ref(56 / FPS)
const steps = ref(50)
const seed = ref(Math.floor(Date.now() / 1000))
const busy = ref(false)
const error = ref('')
const showAdvanced = ref(false) // 步数/种子等高级参数折叠（默认折叠）

const frameCount = computed(() =>
  Math.max(8, Math.min(345, Math.round((Number(seconds.value) || 0) * FPS))),
)

const firstFile = ref<File | null>(null)
const lastFile = ref<File | null>(null)
// 历史回看回填的参考帧预览 URL（服务端快照 _input_original*.png）
const firstPreview = ref('')
const lastPreview = ref('')

const RATIOS = [
  { value: '16:9', label: '16:9' },
  { value: '9:16', label: '9:16' },
  { value: '1:1', label: '1:1' },
  { value: '4:3', label: '4:3' },
  { value: '3:4', label: '3:4' },
  { value: 'custom', label: '自定义' },
]

const DIMS: Record<string, [number, number]> = {
  '16:9': [640, 384],
  '9:16': [384, 640],
  '1:1': [512, 512],
  '4:3': [640, 480],
  '3:4': [480, 640],
}

const customW = ref(DIMS['16:9'][0])
const customH = ref(DIMS['16:9'][1])
const dimHint = ref('')

function onRatioChange() {
  if (ratio.value !== 'custom' && DIMS[ratio.value]) {
    customW.value = DIMS[ratio.value][0]
    customH.value = DIMS[ratio.value][1]
    dimHint.value = ''
  }
}
function onCustomInput() {
  if (ratio.value !== 'custom') ratio.value = 'custom'
}
function normalizeDim(v: number): number {
  if (!Number.isFinite(v) || v <= 0) return v
  let n = Math.round(v)
  if (n > 1280) n = 1280
  const r = n % 32
  if (r !== 0) {
    const down = n - r
    const up = n + (32 - r)
    n = n - down <= up - n ? down : up
  }
  return n
}
let dimHintTimer: ReturnType<typeof setTimeout> | null = null
function onBlurDim(which: 'w' | 'h') {
  const cur = which === 'w' ? customW.value : customH.value
  if (!cur || cur <= 0) return
  const raw = Math.round(cur)
  const fixed = normalizeDim(raw)
  const name = which === 'w' ? '宽度' : '高度'
  if (fixed !== raw) {
    if (which === 'w') customW.value = fixed
    else customH.value = fixed
    dimHint.value = `${name} ${raw} 不符合规范，已自动修正为 ${fixed}（32 的倍数，≤1280）`
  }
  if (dimHintTimer) clearTimeout(dimHintTimer)
  dimHintTimer = setTimeout(() => (dimHint.value = ''), 4000)
}

function randomSeed() {
  seed.value = Math.floor(100000 + Math.random() * 900000)
}

const latestTask = ref<any>(null)

interface PreviewState {
  url: string
  stamp: string
  name: string
  prompt: string
  pinned: boolean
  params?: Record<string, any> | null
}
const preview = ref<PreviewState | null>(null)

const previewUrl = computed(() => {
  if (preview.value?.url) return preview.value.url
  if (store.lastResult?.outputs?.length) return assetUrl(store.lastResult.outputs[0])
  return ''
})

const historyRef = ref<InstanceType<typeof HistoryGallery> | null>(null)
const historyRuns = ref<OutputRun[]>([])
const historyInitDone = ref(false)

function onHistoryLoaded(runs: OutputRun[]) {
  historyRuns.value = runs
  if (!historyInitDone.value) {
    historyInitDone.value = true
    return
  }
  if (!preview.value && !store.lastResult?.outputs?.length) {
    const first = runs.find((r) => r.images.length)
    if (first) historyRef.value?.selectRun(first.stamp)
  }
}

function fillParams(params?: Record<string, any> | null) {
  if (!params) return
  if (params.prompt) prompt.value = String(params.prompt)
  if (params.prompt_en) promptEn.value = String(params.prompt_en)
  if (params.width && params.height) {
    const hit = Object.entries(DIMS).find(([, [w, h]]) => w === Number(params.width) && h === Number(params.height))
    if (hit) {
      ratio.value = hit[0]
      customW.value = DIMS[hit[0]][0]
      customH.value = DIMS[hit[0]][1]
    } else {
      ratio.value = 'custom'
      customW.value = Number(params.width)
      customH.value = Number(params.height)
    }
  }
  if (params.steps) steps.value = Number(params.steps)
  if (params.seed != null) seed.value = Number(params.seed)
  if (params.seconds != null) seconds.value = Number(params.seconds)
  else if (params.frames) seconds.value = Math.round((Number(params.frames) / FPS) * 100) / 100
}

function onHistorySelect(p: {
  url: string
  stamp: string
  path: string
  image: string
  prompt: string
  pinned: boolean
  source?: string
  sources?: string[]
  params?: Record<string, any> | null
}) {
  if (p.url) {
    preview.value = { url: p.url, stamp: p.stamp, name: p.image, prompt: p.prompt, pinned: p.pinned, params: p.params }
  }
  fillParams(p.params)
  // 历史回看回填参考帧快照（服务端 _input_original*.png）
  firstPreview.value = p.source ? assetUrl(`${p.path}/${p.source}`) : ''
  lastPreview.value = p.sources?.[1] ? assetUrl(`${p.path}/${p.sources[1]}`) : ''
}

function onHistoryDeleted(e: { stamp: string; image: string; remaining: number }) {
  const cur = preview.value
  if (!cur || cur.stamp !== e.stamp) return
  if (e.remaining > 0) historyRef.value?.selectRun(e.stamp)
  else preview.value = null
}

function previewMeta(p?: Record<string, any> | null): string[] {
  if (!p) return []
  const parts: string[] = []
  if (p.output_size) parts.push(p.output_size)
  const dur = p.duration ?? p.seconds
  if (dur != null) parts.push(`${dur}s`)
  if (p.frames) parts.push(`${p.frames} 帧`)
  if (p.seed != null) parts.push(`seed ${p.seed}`)
  return parts
}

async function translateToEn() {
  if (!prompt.value.trim()) {
    error.value = '请先输入中文描述'
    return
  }
  translating.value = true
  try {
    const res = await api.translatePrompt({ prompt: prompt.value })
    promptEn.value = res.translated.trim()
    error.value = ''
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    translating.value = false
  }
}

async function generate() {
  if (!firstFile.value) {
    error.value = '请上传首帧参考图'
    return
  }
  if (!promptEn.value.trim()) {
    error.value = '请先生成英文提示词（点击中文描述右下角「转英文」）'
    return
  }
  let w: number
  let h: number
  if (ratio.value === 'custom') {
    w = Math.round(customW.value || 0)
    h = Math.round(customH.value || 0)
    if (!w || !h) {
      error.value = '请输入自定义宽度和高度'
      return
    }
  } else {
    ;[w, h] = DIMS[ratio.value]
  }
  error.value = ''
  busy.value = true
  try {
    const form = new FormData()
    form.append('prompt', prompt.value)
    if (promptEn.value) form.append('prompt_en', promptEn.value)
    form.append('image', firstFile.value)
    if (lastFile.value) form.append('last_image', lastFile.value)
    form.append('width', String(w))
    form.append('height', String(h))
    form.append('frames', String(frameCount.value))
    form.append('seconds', String(Number(seconds.value)))
    form.append('steps', String(steps.value))
    if (seed.value) form.append('seed', String(seed.value))
    const res = await api.submitImageToVideo(form)
    store.track(res.task_id, 'image-to-video')
    latestTask.value = store.tasks[res.task_id]
    preview.value = null
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}

onMounted(() => {
  const last = store.lastResult?.outputs?.[0]
  if (last) preview.value = { url: assetUrl(last), stamp: '', name: '', prompt: '', pinned: false }
})
</script>

<template>
  <div class="workspace">
    <section class="panel card">
      <h2 class="panel-title">
        参考图生视频
        <Badge type="brand" :dot="false">MiniMax-H3</Badge>
      </h2>

      <FieldGroup title="参考帧（首帧必填，尾帧可选）">
        <div class="ref-frames">
          <div class="ref-frame">
            <label>首帧</label>
            <FileDropUpload
              :preview-url="firstPreview"
              @file="(f: File) => { firstFile = f; firstPreview = '' }"
            />
          </div>
          <div class="ref-frame">
            <label>尾帧（可选）</label>
            <FileDropUpload
              :preview-url="lastPreview"
              @file="(f: File) => { lastFile = f; lastPreview = '' }"
            />
          </div>
        </div>
      </FieldGroup>

      <FieldGroup title="中文描述（输入源）">
        <div class="prompt-head">
          <label>中文描述</label>
          <div class="prompt-actions">
            <button
              class="translate-btn"
              type="button"
              :disabled="translating"
              @click="translateToEn"
            >{{ translating ? '翻译中…' : '转英文' }}</button>
            <PromptOptimizerModal v-model="prompt" model-id="auto" :layout="false" @apply="(t: string) => (prompt = t)" />
          </div>
        </div>
        <div class="prompt-wrap">
          <textarea
            v-model="prompt"
            rows="4"
            placeholder="描述画面动作、运镜、环境与氛围；首尾帧之间的过渡会由模型补全"
          />
        </div>
      </FieldGroup>

      <FieldGroup title="英文提示词（推理使用）">
        <textarea
          v-model="promptEn"
          rows="4"
          placeholder="点击中文描述右下角「转英文」自动生成；模型实际推理使用此英文提示词"
        />
      </FieldGroup>

      <FieldGroup title="画面比例 / 自定义分辨率">
        <RatioSelector v-model="ratio" :options="RATIOS" @update:model-value="onRatioChange" />
        <div class="custom-ratio">
          <input
            v-model.number="customW"
            type="number"
            class="cr-input"
            min="32"
            step="32"
            placeholder="宽度"
            @input="onCustomInput"
            @blur="onBlurDim('w')"
          />
          <span class="cr-x">×</span>
          <input
            v-model.number="customH"
            type="number"
            class="cr-input"
            min="32"
            step="32"
            placeholder="高度"
            @input="onCustomInput"
            @blur="onBlurDim('h')"
          />
          <span class="tip-wrap">
            <span class="tip-q">?</span>
            <span class="tip-box">宽高为 32 的倍数，单边 ≤1280；帧数按 24fps 计。</span>
          </span>
        </div>
        <div v-if="dimHint" class="dim-hint">{{ dimHint }}</div>
      </FieldGroup>

      <FieldGroup title="时长">
        <div class="field seconds-field">
          <label>时长（秒）</label>
          <div class="seconds-row">
            <input
              v-model.number="seconds"
              type="number"
              class="sec-input mono"
              :min="MIN_SECONDS"
              :max="MAX_SECONDS"
              :step="0.1"
              placeholder="时长（秒）"
            />
            <span class="frame-hint">≈ {{ frameCount }} 帧 · {{ FPS }}fps</span>
          </div>
        </div>
      </FieldGroup>

      <FieldGroup title="高级参数">
        <button class="sampling-toggle" type="button" @click="showAdvanced = !showAdvanced">
          <span>高级参数</span>
          <span class="sampling-chev" :class="{ open: showAdvanced }">▾</span>
        </button>
        <div v-show="showAdvanced" class="sampling-body">
          <div class="fields-grid">
            <ParamNumberField v-model="steps" :min="1" :max="100" :step="1" label="采样步数" />
            <div class="seed-wrap">
              <div class="seed-field">
                <label>种子</label>
                <input v-model.number="seed" class="seed-input mono" type="number" :min="0" :max="9999999999" />
              </div>
              <button class="seed-random" type="button" title="随机 6 位种子" @click="randomSeed">🎲</button>
            </div>
          </div>
        </div>
      </FieldGroup>

      <div class="execute">
        <div v-if="error" class="error">{{ error }}</div>
        <button class="btn generate" :disabled="busy" @click="generate">
          {{ busy ? '提交中…' : '开始生成' }}
        </button>
        <div v-if="store.activeCount > 0" class="queue-hint">
          有 {{ store.activeCount }} 个任务在排队执行，可继续提交（单 worker 串行）
        </div>
      </div>
    </section>

    <section class="panel card result-panel">
      <h2 class="panel-title">
        结果
        <Badge v-if="latestTask && latestTask.status === 'succeeded'" type="ok">成功</Badge>
        <Badge v-else-if="latestTask && (latestTask.status === 'running' || latestTask.status === 'queued')" type="warn">进行中</Badge>
        <Badge v-else type="idle">空闲</Badge>
      </h2>

      <div class="result-split">
        <div class="preview-area">
          <template v-if="previewUrl">
            <div class="preview-media-wrap">
              <video :src="previewUrl" class="preview-media" controls preload="metadata" muted loop playsinline />
              <button
                class="dl-btn"
                title="下载视频"
                @click.stop="downloadImage(previewUrl, `video_${preview?.stamp || Date.now()}.webm`)"
              >
                ⬇
              </button>
            </div>
            <div class="preview-meta">
              <span v-if="previewMeta(preview?.params).length" class="preview-meta-parts">
                {{ previewMeta(preview?.params).join(' · ') }}
              </span>
              <span v-if="preview?.prompt" class="preview-prompt" :title="preview.prompt">{{ preview.prompt }}</span>
            </div>
          </template>
          <template v-else-if="latestTask && (latestTask.status === 'running' || latestTask.status === 'queued')">
            <div class="preview-placeholder">
              {{ latestTask.status === 'queued' ? '排队中，请稍候…' : `生成中 ${latestTask.progress?.percent ?? 0}%，完成后自动回传展示…` }}
            </div>
          </template>
          <div v-else class="preview-placeholder">上传首帧参考图并填写描述，点击「开始生成」</div>
        </div>

        <div class="history-area">
          <HistoryGallery
            ref="historyRef"
            type="image-to-video"
            @select="onHistorySelect"
            @loaded="onHistoryLoaded"
            @deleted="onHistoryDeleted"
          />
        </div>
      </div>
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
.ref-frames {
  display: flex;
  gap: 12px;
}
.ref-frame {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.ref-frame label {
  font-size: 12px;
  color: var(--text-dim);
}
.prompt-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.prompt-head label {
  margin-bottom: 0;
}
.prompt-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.prompt-wrap {
  position: relative;
}
.prompt-wrap textarea {
  width: 100%;
}
.translate-btn {
  height: 26px;
  padding: 0 10px;
  border-radius: 999px;
  border: 1px solid var(--glass-border);
  background: var(--bg-elev);
  color: var(--text-dim);
  font-size: 12px;
  transition: all 0.15s;
}
.translate-btn:hover:not(:disabled) {
  color: #fff;
  background: var(--gradient-brand);
  border-color: transparent;
}
.translate-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
.sampling-toggle {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 14px;
  background: transparent;
  border: none;
  color: var(--text-dim);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.15s, color 0.15s;
}
.sampling-toggle:hover {
  background: var(--panel);
  color: var(--text);
}
.sampling-chev {
  font-size: 11px;
  color: var(--text-faint);
  transition: transform 0.2s;
}
.sampling-chev.open {
  transform: rotate(180deg);
}
.sampling-body {
  padding: 0 14px 12px;
}
.custom-ratio {
  display: flex;
  align-items: center;
  gap: 8px;
}
.cr-input {
  width: 90px;
}
.cr-x {
  color: var(--text-faint);
}
.tip-wrap {
  position: relative;
  display: inline-flex;
}
.tip-q {
  width: 16px;
  height: 16px;
  border-radius: 50%;
  border: 1px solid var(--border-strong);
  color: var(--text-faint);
  font-size: 11px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: help;
}
.tip-box {
  position: absolute;
  left: 22px;
  top: -6px;
  width: 220px;
  padding: 8px 10px;
  border-radius: var(--radius);
  background: var(--panel-2);
  border: 1px solid var(--border);
  font-size: 11px;
  color: var(--text-dim);
  line-height: 1.5;
  display: none;
  z-index: 10;
}
.tip-wrap:hover .tip-box {
  display: block;
}
.dim-hint {
  font-size: 11px;
  color: var(--warn);
}
.fields-grid {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.seconds-field label {
  display: block;
  margin-bottom: 6px;
  font-size: 12px;
  color: var(--text-dim);
}
.seconds-row {
  display: flex;
  align-items: center;
  gap: 10px;
}
.sec-input {
  width: 110px;
  padding: 7px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elev);
  color: var(--text);
}
.frame-hint {
  font-size: 12px;
  color: var(--text-faint);
  white-space: nowrap;
}
.seed-wrap {
  display: flex;
  align-items: flex-end;
  gap: 8px;
}
.seed-field {
  flex: 1;
}
.seed-input {
  width: 100%;
}
.seed-random {
  width: 38px;
  height: 38px;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius);
  background: transparent;
  cursor: pointer;
}
.execute {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 4px;
}
.btn.generate {
  width: 100%;
}
.queue-hint {
  font-size: 12px;
  color: var(--text-faint);
}
.error {
  color: var(--danger);
  font-size: 12px;
}
.result-panel {
  min-width: 0;
}
.result-split {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(240px, 1fr);
  gap: 14px;
  height: calc(100vh - 210px);
  min-height: 420px;
}
.preview-area {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-height: 0;
  border: 1px dashed var(--border);
  border-radius: 12px;
  padding: 12px;
  background: rgba(255, 255, 255, 0.02);
  overflow: hidden;
}
.preview-media-wrap {
  flex: 1;
  min-height: 0;
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: var(--radius-lg);
  overflow: hidden;
  background: #000;
  border: 1px solid var(--border);
}
.preview-media {
  width: 100%;
  height: auto;
  max-height: 100%;
  display: block;
  object-fit: contain;
}
.dl-btn {
  position: absolute;
  right: 10px;
  top: 10px;
  width: 34px;
  height: 34px;
  border-radius: 8px;
  border: 1px solid var(--glass-border);
  background: rgba(15, 20, 25, 0.6);
  color: #fff;
  cursor: pointer;
}
.preview-meta {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.preview-meta-parts {
  font-size: 12px;
  color: var(--text-dim);
}
.preview-prompt {
  margin: 0;
  font-size: 12px;
  color: var(--text-faint);
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}
.preview-placeholder {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 220px;
  border: 1px dashed var(--border-strong);
  border-radius: var(--radius-lg);
  color: var(--text-faint);
  font-size: 13px;
  padding: 24px;
  text-align: center;
}
.history-area {
  min-height: 0;
  overflow-y: auto;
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
