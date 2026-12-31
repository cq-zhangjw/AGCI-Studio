<script setup lang="ts">
import { ref } from 'vue'
import { api } from '@/api/client'
import { useTaskStore } from '@/stores/task'
import ParamNumberField from '@/components/ParamNumberField.vue'
import HistoryGallery from '@/components/HistoryGallery.vue'
import FieldGroup from '@/components/FieldGroup.vue'
import Badge from '@/components/Badge.vue'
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

const prompt = ref('你好，这是一条按描述音色合成的语音。')
const instruct = ref('年轻女性，中高音域，温柔亲切，语速稍慢，音色清亮通透。')
const lang = ref('chinese')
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
  if (params.instruct) instruct.value = String(params.instruct)
  if (params.lang) lang.value = String(params.lang)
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

// ---- 保存音色到我的音色库 ----
const voiceDialog = ref<{
  open: boolean
  name: string
  stamp: string
  image: string
  instruct: string
  sourceText: string
  lang: string
  saving: boolean
}>({ open: false, name: '', stamp: '', image: '', instruct: '', sourceText: '', lang: 'chinese', saving: false })
const notice = ref('')

function onSaveVoice(p: { stamp: string; image: string; prompt: string; params?: Record<string, any> | null }) {
  const instructText = String(p.params?.instruct || '').trim()
  const sourceText = String(p.prompt || '').trim()
  const desc = instructText || sourceText
  voiceDialog.value = {
    open: true,
    name: desc.slice(0, 20),
    stamp: p.stamp,
    image: p.image,
    instruct: instructText,
    sourceText,
    lang: String(p.params?.lang || 'chinese'),
    saving: false,
  }
}

function closeVoiceDialog() {
  if (!voiceDialog.value.saving) voiceDialog.value.open = false
}

async function confirmSaveVoice() {
  const name = voiceDialog.value.name.trim()
  if (!name) {
    error.value = '请输入音色名称'
    return
  }
  voiceDialog.value.saving = true
  try {
    await api.saveVoice({
      name,
      source_stamp: voiceDialog.value.stamp,
      source_file: voiceDialog.value.image,
      instruct: voiceDialog.value.instruct || null,
      source_text: voiceDialog.value.sourceText || null,
      lang: voiceDialog.value.lang,
    })
    voiceDialog.value.open = false
    error.value = ''
    notice.value = `已保存音色「${name}」，可在文本朗读的「我的音色」中选用`
    window.setTimeout(() => {
      notice.value = ''
    }, 4000)
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    voiceDialog.value.saving = false
  }
}

function randomSeed() {
  seed.value = Math.floor(100000 + Math.random() * 900000)
}

async function generate() {
  if (!prompt.value.trim()) {
    error.value = '请输入朗读文本'
    return
  }
  if (!instruct.value.trim()) {
    error.value = '请填写音色描述'
    return
  }
  error.value = ''
  busy.value = true
  try {
    const res = await api.submitVoiceDesign({
      prompt: prompt.value,
      lang: lang.value,
      instruct: instruct.value,
      temp: temp.value,
      seed: seed.value || null,
      top_k: topK.value,
      top_p: topP.value,
      rep_pen: repPen.value,
    })
    store.track(res.task_id, 'voice-design')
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
        音色设计
        <Badge type="brand" :dot="false">VoiceDesign</Badge>
      </h2>

      <FieldGroup title="朗读文本">
        <textarea
          v-model="prompt"
          rows="4"
          maxlength="2000"
          placeholder="输入要朗读的文本"
        />
      </FieldGroup>

      <FieldGroup title="音色描述（instruct）">
        <textarea
          v-model="instruct"
          rows="3"
          maxlength="500"
          placeholder="按「性别年龄 + 音高 + 语速 + 情绪气质」描述，如：年轻女性，中高音域，温柔亲切，语速稍慢"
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

      <div v-if="notice" class="notice">{{ notice }}</div>
      <div class="history-area">
        <HistoryGallery
          ref="historyRef"
          type="voice-design"
          @select="onHistorySelect"
          @loaded="onHistoryLoaded"
          @deleted="onHistoryDeleted"
          @save-voice="onSaveVoice"
        />
      </div>
    </section>

    <div v-if="voiceDialog.open" class="modal-mask" @click.self="closeVoiceDialog">
      <div class="modal-card">
        <h3 class="modal-title">保存音色</h3>
        <p class="modal-desc">为这条设计音色命名，保存后可在「文本朗读 → 我的音色」中选用。</p>
        <label class="modal-label">音色名称</label>
        <input
          v-model="voiceDialog.name"
          class="modal-input"
          maxlength="40"
          placeholder="如：温柔女声·旁白"
          @keyup.enter="confirmSaveVoice"
        />
        <div v-if="voiceDialog.instruct" class="modal-ref">描述：{{ voiceDialog.instruct }}</div>
        <div v-if="voiceDialog.sourceText" class="modal-ref">朗读文本：{{ voiceDialog.sourceText }}</div>
        <div class="modal-actions">
          <button class="btn btn-secondary" :disabled="voiceDialog.saving" @click="closeVoiceDialog">取消</button>
          <button class="btn generate" :disabled="voiceDialog.saving" @click="confirmSaveVoice">
            {{ voiceDialog.saving ? '保存中…' : '保存音色' }}
          </button>
        </div>
      </div>
    </div>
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
.notice {
  font-size: 12px;
  color: var(--success);
  background: rgba(34, 197, 94, 0.1);
  border: 1px solid rgba(34, 197, 94, 0.3);
  border-radius: var(--radius);
  padding: 8px 10px;
}
.modal-mask {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.6);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 100;
}
.modal-card {
  width: 380px;
  max-width: calc(100vw - 32px);
  background: var(--panel);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-lg);
  padding: 18px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.modal-title {
  margin: 0;
  font-size: 15px;
}
.modal-desc {
  margin: 0;
  font-size: 12px;
  color: var(--text-faint);
}
.modal-label {
  font-size: 12px;
  color: var(--text-faint);
}
.modal-input {
  background: transparent;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius);
  color: var(--text);
  padding: 8px 10px;
  font-size: 13px;
}
.modal-ref {
  font-size: 12px;
  color: var(--text-faint);
  line-height: 1.5;
}
.modal-actions {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  margin-top: 4px;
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
