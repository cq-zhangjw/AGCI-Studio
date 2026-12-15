<script setup lang="ts">
import { ref } from 'vue'
import { api, assetUrl } from '@/api/client'
import { useTaskStore } from '@/stores/task'
import ParamNumberField from '@/components/ParamNumberField.vue'
import FileDropUpload from '@/components/FileDropUpload.vue'
import HistoryGallery from '@/components/HistoryGallery.vue'
import FieldGroup from '@/components/FieldGroup.vue'
import Badge from '@/components/Badge.vue'
import { useMicRecorder } from '@/composables/useMicRecorder'
import type { OutputRun } from '@/types'

const store = useTaskStore()

const LANGS = [
  { value: 'chinese', label: '中文' },
  { value: 'english', label: '英语' },
  { value: 'japanese', label: '日语' },
  { value: 'korean', label: '韩语' },
  { value: 'german', label: '德语' },
  { value: 'french', label: '法语' },
  { value: 'italian', label: '意大利语' },
  { value: 'portuguese', label: '葡萄牙语' },
  { value: 'spanish', label: '西班牙语' },
  { value: 'russian', label: '俄语' },
]

const prompt = ref('你好，这是一条克隆参考音色合成的语音。')
const refText = ref('')
const lang = ref('chinese')
const temp = ref(0.7)
const topK = ref(50)
const topP = ref(1.0)
const repPen = ref(1.05)
const seed = ref(Math.floor(Date.now() / 1000))
const busy = ref(false)
const error = ref('')
const showSampling = ref(false) // 采样参数折叠（默认折叠）

const refFile = ref<File | null>(null)
const refPreview = ref('')

const sourceMode = ref<'upload' | 'mic'>('upload')
const {
  recording: micRecording,
  elapsed: micElapsed,
  file: micFile,
  previewUrl: micPreview,
  error: micError,
  start: micStart,
  stop: micStop,
  clear: micClear,
} = useMicRecorder()

function switchSource(mode: 'upload' | 'mic') {
  if (sourceMode.value === mode) return
  sourceMode.value = mode
  clearRef()
  micClear()
}

function fmtClock(sec: number): string {
  const m = Math.floor(sec / 60)
  const s = sec % 60
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

const latestTask = ref<any>(null)

const historyRef = ref<InstanceType<typeof HistoryGallery> | null>(null)

function onHistoryLoaded(_runs: OutputRun[]) {
  // 克隆页进入时不主动回填历史参考音频，上传区保持为空，由用户手动上传或点选历史
}

function clearRef() {
  refFile.value = null
  refPreview.value = ''
}

function fillParams(params?: Record<string, any> | null) {
  if (!params) return
  if (params.prompt) prompt.value = String(params.prompt)
  if (params.ref_text) refText.value = String(params.ref_text)
  if (params.lang) lang.value = String(params.lang)
  if (params.temp != null) temp.value = Number(params.temp)
  if (params.seed != null) seed.value = Number(params.seed)
  if (params.top_k != null) topK.value = Number(params.top_k)
  if (params.top_p != null) topP.value = Number(params.top_p)
  if (params.rep_pen != null) repPen.value = Number(params.rep_pen)
}

function onHistorySelect(p: {
  stamp: string
  path: string
  source?: string
  sources?: string[]
  params?: Record<string, any> | null
}) {
  fillParams(p.params)
  // 历史回看回填参考音频快照
  const refSrc = p.source ?? p.sources?.[0]
  refPreview.value = refSrc ? assetUrl(`${p.path}/${refSrc}`) : ''
  refFile.value = null
  sourceMode.value = 'upload'
  micClear()
}

function onHistoryDeleted(_e: { stamp: string; image: string; remaining: number }) {
  // 删除历史后不自动回填参考音频
}

function randomSeed() {
  seed.value = Math.floor(100000 + Math.random() * 900000)
}

async function generate() {
  if (!prompt.value.trim()) {
    error.value = '请输入朗读文本'
    return
  }
  const activeFile = micFile.value ?? refFile.value
  if (!activeFile && !refPreview.value) {
    error.value = '请上传或录制参考音频'
    return
  }
  error.value = ''
  busy.value = true
  try {
    const form = new FormData()
    form.append('prompt', prompt.value)
    if (activeFile) form.append('ref_wav', activeFile)
    if (refText.value.trim()) form.append('ref_text', refText.value.trim())
    form.append('lang', lang.value)
    form.append('temp', String(temp.value))
    form.append('seed', String(seed.value || -1))
    form.append('top_k', String(topK.value))
    form.append('top_p', String(topP.value))
    form.append('rep_pen', String(repPen.value))
    const res = await api.submitVoiceClone(form)
    store.track(res.task_id, 'voice-clone')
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
        音色克隆
        <Badge type="brand" :dot="false">Base · Ref-Wav</Badge>
      </h2>

      <FieldGroup title="参考音频（必填）">
        <div class="source-mode-btns">
          <button
            type="button"
            class="cat-btn"
            :class="{ on: sourceMode === 'upload' }"
            @click="switchSource('upload')"
          >
            📁 上传文件
          </button>
          <button
            type="button"
            class="cat-btn"
            :class="{ on: sourceMode === 'mic' }"
            @click="switchSource('mic')"
          >
            🎤 麦克风录音
          </button>
        </div>

        <FileDropUpload
          v-if="sourceMode === 'upload'"
          kind="audio"
          :preview-url="refPreview"
          @file="(f: File) => { refFile = f; refPreview = '' }"
          @clear="clearRef"
        />

        <div v-else class="mic-panel">
          <div v-if="micError" class="error">{{ micError }}</div>
          <audio v-if="micPreview" :src="micPreview" controls class="mic-preview" />
          <div class="mic-actions">
            <template v-if="!micRecording && !micFile">
              <button type="button" class="btn generate" @click="micStart">开始录音</button>
            </template>
            <template v-else-if="micRecording">
              <button type="button" class="btn btn-secondary" @click="micStop">停止录音</button>
              <span class="mic-timer recording">● {{ fmtClock(micElapsed) }}</span>
            </template>
            <template v-else>
              <button type="button" class="btn btn-secondary" @click="micStart">重新录制</button>
              <button type="button" class="btn btn-secondary" @click="micClear">清除</button>
              <span class="mic-timer">{{ fmtClock(micElapsed) }}</span>
            </template>
          </div>
          <div class="mic-hint">对着麦克风朗读一段清晰语音，建议 5~15 秒；录音将转成 16kHz 单声道 WAV 用于克隆。</div>
        </div>
      </FieldGroup>

      <FieldGroup title="朗读文本">
        <textarea
          v-model="prompt"
          rows="4"
          maxlength="2000"
          placeholder="输入要朗读的文本"
        />
      </FieldGroup>

      <FieldGroup title="参考逐字稿（可选）">
        <textarea
          v-model="refText"
          rows="2"
          maxlength="2000"
          placeholder="参考音频对应的文字内容，填写后可提升克隆一致性"
        />
      </FieldGroup>

      <FieldGroup title="语言">
        <div class="fields-grid">
          <div class="field">
            <label>语言</label>
            <select v-model="lang" class="select mono">
              <option v-for="l in LANGS" :key="l.value" :value="l.value">{{ l.label }}</option>
            </select>
          </div>
        </div>
      </FieldGroup>

      <FieldGroup title="采样参数">
        <button class="sampling-toggle" type="button" @click="showSampling = !showSampling">
          <span>采样参数</span>
          <span class="sampling-chev" :class="{ open: showSampling }">▾</span>
        </button>
        <div v-show="showSampling" class="sampling-body">
          <div class="fields-grid">
            <ParamNumberField v-model="temp" :min="0" :max="2" :step="0.1" label="温度" />
            <div class="seed-wrap">
              <div class="seed-field">
                <label>种子</label>
                <input v-model.number="seed" class="seed-input mono" type="number" :min="0" :max="9999999999" />
              </div>
              <button class="seed-random" type="button" title="随机 6 位种子" @click="randomSeed">🎲</button>
            </div>
            <div class="two-col">
              <ParamNumberField v-model="topK" :min="0" :max="100" :step="1" label="Top-K" />
              <ParamNumberField v-model="topP" :min="0" :max="1" :step="0.05" label="Top-P" />
            </div>
            <ParamNumberField v-model="repPen" :min="0.5" :max="2" :step="0.05" label="重复惩罚" />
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

      <div class="history-area">
        <HistoryGallery
          ref="historyRef"
          type="voice-clone"
          @select="onHistorySelect"
          @loaded="onHistoryLoaded"
          @deleted="onHistoryDeleted"
        />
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
.fields-grid {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.two-col {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}
.field label {
  display: block;
  margin-bottom: 6px;
  font-size: 12px;
  color: var(--text-dim);
}
.select {
  width: 100%;
  padding: 7px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elev);
  color: var(--text);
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
.cat-btn {
  padding: 6px 12px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: transparent;
  color: var(--text-dim);
  font-size: 12px;
  cursor: pointer;
  transition: all 0.15s;
}
.cat-btn:hover {
  color: var(--text);
  border-color: var(--glass-border);
}
.cat-btn.on {
  color: #fff;
  background: var(--gradient-brand);
  border-color: transparent;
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
.history-area {
  height: calc(100vh - 210px);
  min-height: 420px;
}
.source-mode-btns {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.mic-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  border: 1px dashed var(--border-strong);
  border-radius: var(--radius);
  background: var(--bg-elev);
}
.mic-preview {
  width: 100%;
}
.mic-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.mic-timer {
  font-size: 13px;
  font-family: var(--font-mono);
  color: var(--text-dim);
}
.mic-timer.recording {
  color: var(--danger);
}
.mic-hint {
  font-size: 12px;
  color: var(--text-faint);
  line-height: 1.5;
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
