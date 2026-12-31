<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api } from '@/api/client'
import { useTaskStore } from '@/stores/task'
import ParamNumberField from '@/components/ParamNumberField.vue'
import HistoryGallery from '@/components/HistoryGallery.vue'
import FieldGroup from '@/components/FieldGroup.vue'
import Badge from '@/components/Badge.vue'
import type { OutputRun, VoiceProfile } from '@/types'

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

const SPEAKERS = [
  { value: 'ono_anna', label: 'ono_anna（女声·默认）' },
  { value: 'serena', label: 'serena（女声）' },
  { value: 'vivian', label: 'vivian（英文女声）' },
  { value: 'uncle_fu', label: 'uncle_fu（男声）' },
  { value: 'ryan', label: 'ryan（男声）' },
  { value: 'aiden', label: 'aiden（男声）' },
  { value: 'sohee', label: 'sohee（韩系女声）' },
  { value: 'eric', label: 'eric（四川话）' },
  { value: 'dylan', label: 'dylan（北京话）' },
]

const prompt = ref('你好，欢迎使用音频创作平台，这是一条文本朗读示例。')
const lang = ref('chinese')
const speaker = ref('ono_anna')
const voiceMode = ref<'preset' | 'library'>('preset')
const voiceId = ref('')
const voices = ref<VoiceProfile[]>([])
const temp = ref(0.7)
const topK = ref(50)
const topP = ref(1.0)
const repPen = ref(1.05)
const seed = ref(Math.floor(Date.now() / 1000))
const busy = ref(false)
const error = ref('')
const showSampling = ref(false) // 采样参数折叠（默认折叠）

const latestTask = ref<any>(null)

const historyRef = ref<InstanceType<typeof HistoryGallery> | null>(null)
const historyInitDone = ref(false)

function onHistoryLoaded(runs: OutputRun[]) {
  if (!historyInitDone.value) {
    historyInitDone.value = true
    return
  }
  if (!store.lastResult?.outputs?.length) {
    const first = runs.find((r) => r.images.length)
    if (first) historyRef.value?.selectRun(first.stamp)
  }
}

function fillParams(params?: Record<string, any> | null) {
  if (!params) return
  if (params.prompt) prompt.value = String(params.prompt)
  if (params.lang) lang.value = String(params.lang)
  if (params.speaker) speaker.value = String(params.speaker)
  if (params.voice_id) {
    voiceId.value = String(params.voice_id)
    voiceMode.value = 'library'
  }
  if (params.temp != null) temp.value = Number(params.temp)
  if (params.seed != null) seed.value = Number(params.seed)
  if (params.top_k != null) topK.value = Number(params.top_k)
  if (params.top_p != null) topP.value = Number(params.top_p)
  if (params.rep_pen != null) repPen.value = Number(params.rep_pen)
}

function onHistorySelect(p: {
  params?: Record<string, any> | null
}) {
  fillParams(p.params)
}

function onHistoryDeleted(e: { stamp: string; image: string; remaining: number }) {
  if (e.remaining > 0) historyRef.value?.selectRun(e.stamp)
}

async function loadVoices() {
  try {
    const res = await api.listVoices()
    voices.value = res.voices || []
  } catch {
    voices.value = []
  }
}

onMounted(loadVoices)

function randomSeed() {
  seed.value = Math.floor(100000 + Math.random() * 900000)
}

async function generate() {
  if (!prompt.value.trim()) {
    error.value = '请输入朗读文本'
    return
  }
  const useLibrary = voiceMode.value === 'library'
  if (useLibrary && !voiceId.value) {
    error.value = '请选择我的音色'
    return
  }
  error.value = ''
  busy.value = true
  try {
    const res = await api.submitTextToSpeech({
      prompt: prompt.value,
      lang: lang.value,
      speaker: useLibrary ? null : speaker.value,
      voice_id: useLibrary ? voiceId.value : null,
      temp: temp.value,
      seed: seed.value || null,
      top_k: topK.value,
      top_p: topP.value,
      rep_pen: repPen.value,
    })
    store.track(res.task_id, 'text-to-speech')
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
        文本朗读
        <Badge type="brand" :dot="false">Qwen3-TTS</Badge>
      </h2>

      <FieldGroup title="朗读文本">
        <textarea
          v-model="prompt"
          rows="5"
          maxlength="2000"
          placeholder="输入要朗读的文本（单次 ≤200 字效果最佳，长文本请使用小说配音）"
        />
      </FieldGroup>

      <FieldGroup title="语言与音色">
        <div class="fields-grid">
          <div class="field">
            <label>语言</label>
            <select v-model="lang" class="select mono">
              <option v-for="l in LANGS" :key="l.value" :value="l.value">{{ l.label }}</option>
            </select>
          </div>
          <div class="field">
            <label>音色来源</label>
            <div class="voice-mode-btns">
              <button type="button" class="cat-btn" :class="{ on: voiceMode === 'preset' }" @click="voiceMode = 'preset'">预设音色</button>
              <button type="button" class="cat-btn" :class="{ on: voiceMode === 'library' }" @click="voiceMode = 'library'">我的音色</button>
            </div>
          </div>
          <div v-if="voiceMode === 'preset'" class="field">
            <label>预设音色</label>
            <select v-model="speaker" class="select mono">
              <option v-for="s in SPEAKERS" :key="s.value" :value="s.value">{{ s.label }}</option>
            </select>
          </div>
          <div v-else class="field">
            <label>我的音色</label>
            <select v-model="voiceId" class="select mono">
              <option value="" disabled>请选择已保存的音色</option>
              <option v-for="v in voices" :key="v.id" :value="v.id">{{ v.name }}</option>
            </select>
            <div v-if="voices.length === 0" class="voice-empty">还没有保存音色，可先到「音色设计」生成并保存。</div>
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
          type="text-to-speech"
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
.voice-mode-btns {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.voice-empty {
  margin-top: 6px;
  font-size: 12px;
  color: var(--text-faint);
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
