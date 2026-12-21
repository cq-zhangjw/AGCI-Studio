<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api, assetUrl } from '@/api/client'
import Badge from '@/components/Badge.vue'
import { useI18n } from '@/i18n'
import { useTaskStore } from '@/stores/task'
import type { OutputRun } from '@/types'

const { t } = useI18n()
const store = useTaskStore()

// 图像精修：仅开放 Qwen-Image-2.1（后端 precise_edit：原图 + 二值遮罩双参考，mask 外合成回原图）
const MODEL_ID = 'qwen-image-2.1'
const STEPS = 24
const FEATHER = 20

interface Mark {
  id: number
  /** 相对图片宽/高的归一化坐标（0~1），窗口缩放不影响标注位置 */
  nx: number
  ny: number
  text: string
}

const fileInput = ref<HTMLInputElement | null>(null)
const imageEl = ref<HTMLImageElement | null>(null)
const imageUrl = ref('')
const imageFile = ref<File | null>(null)
const dragging = ref(false)

const marks = ref<Mark[]>([])
let markSeq = 0
const promptText = ref('')
const activeMarkId = ref<number | null>(null)
const draftText = ref('')
const draftEl = ref<HTMLTextAreaElement | null>(null)

const busy = ref(false)
const error = ref('')
const pendingId = ref('')
const resultUrl = ref('')
const showResult = ref(false)
/** 历史记录带入的原图（用于结果对比） */
const histSourceUrl = ref('')

const runs = ref<OutputRun[]>([])
const loadingHistory = ref(false)
const activeRunKey = ref('')

const beforeUrl = computed(() => imageUrl.value || histSourceUrl.value)
const afterUrl = computed(() => resultUrl.value)
const canAnnotate = computed(() => !!imageUrl.value && !showResult.value && !busy.value)

const CIRCLED = ['①', '②', '③', '④', '⑤', '⑥', '⑦', '⑧', '⑨', '⑩', '⑪', '⑫', '⑬', '⑭', '⑮', '⑯', '⑰', '⑱', '⑲', '⑳']
function labelOf(i: number): string {
  return CIRCLED[i] ?? `[${i + 1}]`
}

// ---- 上传 / 清除 ----
function pickFile() {
  fileInput.value?.click()
}

function onDrop(e: DragEvent) {
  dragging.value = false
  const f = e.dataTransfer?.files?.[0]
  if (f) acceptFile(f)
}

function onFileChange(e: Event) {
  const f = (e.target as HTMLInputElement).files?.[0]
  if (f) acceptFile(f)
  ;(e.target as HTMLInputElement).value = ''
}

function acceptFile(f: File) {
  if (!f.type.startsWith('image/')) {
    error.value = t('refine.errNotImage')
    return
  }
  error.value = ''
  if (imageUrl.value) URL.revokeObjectURL(imageUrl.value)
  imageFile.value = f
  imageUrl.value = URL.createObjectURL(f)
  marks.value = []
  activeMarkId.value = null
  resultUrl.value = ''
  showResult.value = false
  histSourceUrl.value = ''
  activeRunKey.value = ''
  syncAnnotated()
  // 等图片解码后再允许标注（拿不到 naturalSize 时 mask 会画错）
  nextTick(() => {
    if (imageEl.value) imageEl.value.decode?.().catch(() => undefined)
  })
}

function clearAll() {
  if (imageUrl.value) URL.revokeObjectURL(imageUrl.value)
  imageUrl.value = ''
  imageFile.value = null
  marks.value = []
  activeMarkId.value = null
  draftText.value = ''
  resultUrl.value = ''
  showResult.value = false
  histSourceUrl.value = ''
  activeRunKey.value = ''
  error.value = ''
  syncAnnotated()
}

// ---- 标注 ----
function onCanvasClick(e: MouseEvent) {
  if (!canAnnotate.value) return
  const el = imageEl.value
  if (!el) return
  const rect = el.getBoundingClientRect()
  if (!rect.width || !rect.height) return
  const nx = Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width))
  const ny = Math.min(1, Math.max(0, (e.clientY - rect.top) / rect.height))
  const mark: Mark = { id: ++markSeq, nx, ny, text: '' }
  marks.value = [...marks.value, mark]
  openEditor(mark.id)
}

function openEditor(id: number) {
  const m = marks.value.find((x) => x.id === id)
  if (!m) return
  activeMarkId.value = id
  draftText.value = m.text
  nextTick(() => draftEl.value?.focus())
}

function closeEditor() {
  const id = activeMarkId.value
  if (id != null) {
    // 空描述的新标记：关闭即丢弃，避免留下无意义圆圈
    const m = marks.value.find((x) => x.id === id)
    if (m && !m.text.trim()) marks.value = marks.value.filter((x) => x.id !== id)
  }
  activeMarkId.value = null
  draftText.value = ''
}

function confirmMark() {
  const id = activeMarkId.value
  if (id == null) return
  const text = draftText.value.trim()
  if (!text) {
    error.value = t('refine.errMarkText')
    return
  }
  error.value = ''
  marks.value = marks.value.map((m) => (m.id === id ? { ...m, text } : m))
  activeMarkId.value = null
  draftText.value = ''
  syncAnnotated()
}

function removeMark(id: number) {
  marks.value = marks.value.filter((m) => m.id !== id)
  activeMarkId.value = null
  draftText.value = ''
  syncAnnotated()
}

function removeActive() {
  if (activeMarkId.value != null) removeMark(activeMarkId.value)
}

// 把标注描述同步进提示词：保留用户手写内容，圆圈编号行整段重建
function syncAnnotated() {
  const keep = promptText.value
    .split('\n')
    .filter((line) => {
      const s = line.trim()
      if (!s) return false
      return !/^[\u2460-\u2473]/.test(s) && !/^\[\d+\]/.test(s)
    })
  const anno: string[] = []
  marks.value.forEach((m, i) => {
    if (m.text.trim()) anno.push(`${labelOf(i)} ${m.text.trim()}`)
  })
  promptText.value = [...keep, ...anno].join('\n')
}

// ---- 遮罩合成：黑底 + 标注位置白色实心圆（与 precise_edit 的 mask 语义一致）----
async function buildMask(): Promise<Blob | null> {
  const el = imageEl.value
  const w = el?.naturalWidth || 0
  const h = el?.naturalHeight || 0
  if (!w || !h) return null
  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  const ctx = canvas.getContext('2d')
  if (!ctx) return null
  ctx.fillStyle = '#000'
  ctx.fillRect(0, 0, w, h)
  ctx.fillStyle = '#fff'
  // 标注半径按短边 7% 取，最小 16px，保证小图也能形成有效编辑区
  const r = Math.max(16, Math.round(Math.min(w, h) * 0.07))
  for (const m of marks.value) {
    ctx.beginPath()
    ctx.arc(m.nx * w, m.ny * h, r, 0, Math.PI * 2)
    ctx.fill()
  }
  return await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/png'))
}

// ---- 提交 ----
async function submit() {
  if (!imageFile.value) {
    error.value = t('refine.errNoImage')
    return
  }
  if (!promptText.value.trim()) {
    error.value = t('refine.errNoPrompt')
    return
  }
  error.value = ''
  busy.value = true
  try {
    const fd = new FormData()
    fd.append('image', imageFile.value)
    // 有标注走遮罩精确编辑；无标注退化为整图指令编辑
    if (marks.value.length) {
      const mask = await buildMask()
      if (mask) fd.append('mask', new File([mask], 'mask.png', { type: 'image/png' }), 'mask.png')
    }
    fd.append('prompt', promptText.value.trim())
    fd.append('model', MODEL_ID)
    fd.append('mode', 'refine')
    fd.append('annotation_style', 'mask')
    fd.append('composite', 'true')
    fd.append('feather', String(FEATHER))
    fd.append('num_inference_steps', String(STEPS))
    const res = await api.submitEdit(fd)
    store.track(res.task_id, 'edit')
    pendingId.value = res.task_id
    showResult.value = false
    resultUrl.value = ''
    loadHistory()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}

// 任务终态 → 回显结果并刷新历史（排队/运行中由历史卡片按进度展示）
watch(
  () => (pendingId.value ? store.tasks[pendingId.value] : null),
  (task) => {
    if (!task) return
    if (task.status === 'succeeded') {
      const out = task.outputs?.[0]
      if (out) {
        resultUrl.value = assetUrl(out)
        showResult.value = true
      }
      pendingId.value = ''
      loadHistory()
    } else if (task.status === 'failed' || task.status === 'cancelled') {
      error.value = task.error || t('refine.errTaskFailed')
      pendingId.value = ''
      loadHistory()
    }
  },
)

// ---- 历史 ----
async function loadHistory() {
  loadingHistory.value = true
  try {
    const data = await api.outputs(60, 0, undefined, 'edit')
    runs.value = data.runs.filter((r) => String((r.params as Record<string, unknown> | null)?.mode ?? '') === 'refine')
  } catch {
    runs.value = []
  } finally {
    loadingHistory.value = false
  }
}

function runKey(run: OutputRun, img: string): string {
  return `${run.stamp}/${img}`
}

function openRun(run: OutputRun, img: string) {
  activeRunKey.value = runKey(run, img)
  resultUrl.value = assetUrl(`${run.path}/${img}`)
  showResult.value = true
  histSourceUrl.value = run.sources?.length ? assetUrl(`${run.path}/${run.sources[0]}`) : ''
  promptText.value = run.prompt || ''
  error.value = ''
}

function fmtTime(iso?: string): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const p = (n: number) => String(n).padStart(2, '0')
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

// 我这边正在跑的精修任务（排队/运行中也会出现在列表顶部）
const pendingTask = computed(() => (pendingId.value ? store.tasks[pendingId.value] : null))
const pendingPercent = computed(() => {
  const p = pendingTask.value?.progress
  return p ? Math.round(p.percent || 0) : 0
})

let timer: ReturnType<typeof setInterval> | null = null
onMounted(() => {
  loadHistory()
  // 兜底：SSE 之外每 3s 同步一次任务表，保证排队/进度在断连时也能刷新
  timer = setInterval(() => {
    const task = pendingId.value ? store.tasks[pendingId.value] : null
    if (task && !['succeeded', 'failed', 'cancelled'].includes(task.status)) store.loadHistory(20)
  }, 3000)
})

onBeforeUnmount(() => {
  if (timer) clearInterval(timer)
  if (imageUrl.value) URL.revokeObjectURL(imageUrl.value)
})
</script>

<template>
  <div class="refine">
    <section class="stage card">
      <div class="stage-head">
        <h2 class="panel-title">
          {{ t('refine.title') }}
          <Badge type="brand" :dot="false">Qwen-Image-2.1</Badge>
        </h2>
        <div class="stage-tools">
          <div v-if="beforeUrl && afterUrl" class="seg">
            <button type="button" class="seg-btn" :class="{ on: !showResult }" @click="showResult = false">
              {{ t('refine.original') }}
            </button>
            <button type="button" class="seg-btn" :class="{ on: showResult }" @click="showResult = true">
              {{ t('refine.result') }}
            </button>
          </div>
          <button v-if="beforeUrl || afterUrl" class="icon-btn" type="button" :title="t('refine.clear')" @click="clearAll">
            ✕
          </button>
        </div>
      </div>

      <div
        class="canvas"
        :class="{ dragging, annotating: canAnnotate }"
        @dragover.prevent="dragging = true"
        @dragleave.prevent="dragging = false"
        @drop.prevent="onDrop"
      >
        <!-- 空态：点击或拖拽上传 -->
        <button v-if="!beforeUrl && !afterUrl" class="dropzone" type="button" @click="pickFile">
          <span class="dz-icon">🖼</span>
          <span class="dz-text">{{ t('refine.upload') }}</span>
        </button>

        <!-- 结果视图 -->
        <div v-else-if="showResult && afterUrl" class="figure">
          <img :src="afterUrl" alt="" />
        </div>

        <!-- 原图 + 标注层 -->
        <div v-else class="figure" @click="onCanvasClick">
          <img ref="imageEl" :src="beforeUrl" alt="" draggable="false" />
          <div class="mark-layer">
            <button
              v-for="(m, i) in marks"
              :key="m.id"
              type="button"
              class="mark"
              :class="{ active: activeMarkId === m.id }"
              :style="{ left: m.nx * 100 + '%', top: m.ny * 100 + '%' }"
              @click.stop="openEditor(m.id)"
            >
              <span class="ring"></span>
              <span class="idx">{{ i + 1 }}</span>
            </button>
          </div>

          <!-- 标注描述输入 -->
          <div
            v-if="activeMarkId != null"
            class="popover"
            :style="{
              left: (marks.find((m) => m.id === activeMarkId)?.nx ?? 0.5) * 100 + '%',
              top: (marks.find((m) => m.id === activeMarkId)?.ny ?? 0.5) * 100 + '%',
            }"
            @click.stop
          >
            <textarea
              ref="draftEl"
              v-model="draftText"
              rows="3"
              :placeholder="t('refine.markPlaceholder')"
              @keydown.enter.exact.prevent="confirmMark"
              @keydown.esc="closeEditor"
            ></textarea>
            <div class="pop-actions">
              <button class="pop-del" type="button" @click="removeActive">{{ t('refine.remove') }}</button>
              <span class="spacer"></span>
              <button class="pop-btn" type="button" @click="closeEditor">{{ t('refine.cancel') }}</button>
              <button class="pop-btn primary" type="button" @click="confirmMark">{{ t('refine.confirm') }}</button>
            </div>
          </div>
        </div>

        <div v-if="canAnnotate" class="canvas-hint">{{ t('refine.annotateHint') }}</div>
      </div>

      <!-- 提示词条 -->
      <div class="prompt-bar">
        <div class="prompt-box">
          <textarea
            v-model="promptText"
            rows="2"
            :placeholder="t('refine.promptPlaceholder')"
            @keydown.enter.meta.prevent="submit"
            @keydown.enter.ctrl.prevent="submit"
          ></textarea>
          <div class="prompt-meta">
            <span v-if="marks.length" class="chip">{{ t('refine.markCount', { n: marks.length }) }}</span>
            <span v-if="store.activeCount > 0" class="queue">{{ t('refine.queueHint') }}</span>
          </div>
        </div>
        <button class="send" type="button" :disabled="busy" :title="t('refine.send')" @click="submit">
          {{ busy ? '…' : '↑' }}
        </button>
      </div>
      <div v-if="error" class="error">{{ error }}</div>
      <input ref="fileInput" class="hidden-input" type="file" accept="image/*" @change="onFileChange" />
    </section>

    <aside class="side card">
      <div class="side-head">
        <span class="side-title">{{ t('refine.history') }}</span>
        <button class="icon-btn sm" type="button" :title="t('refine.refresh')" @click="loadHistory">⟳</button>
      </div>

      <div class="run-list">
        <!-- 进行中：排队 + 进度 -->
        <div v-if="pendingTask" class="run pending">
          <div class="run-thumb placeholder">
            <span class="mono">{{ pendingPercent }}%</span>
          </div>
          <div class="run-info">
            <div class="run-top">
              <Badge type="warn">{{ pendingTask.status }}</Badge>
              <span class="run-time">{{ fmtTime(pendingTask.created_at) }}</span>
            </div>
            <div class="run-prompt">{{ pendingTask.prompt || t('refine.running') }}</div>
          </div>
        </div>

        <div v-if="!runs.length && !pendingTask" class="side-empty">{{ loadingHistory ? '…' : t('refine.historyEmpty') }}</div>

        <button
          v-for="run in runs"
          :key="run.stamp"
          class="run"
          type="button"
          :class="{ active: activeRunKey === runKey(run, run.images[0]) }"
          @click="openRun(run, run.images[0])"
        >
          <img class="run-thumb" :src="`${assetUrl(`${run.path}/${run.images[0]}`)}?t=${run.stamp}`" alt="" loading="lazy" />
          <div class="run-info">
            <div class="run-top">
              <span class="run-time">{{ fmtTime(run.created_at) }}</span>
            </div>
            <div class="run-prompt">{{ run.prompt }}</div>
          </div>
        </button>
      </div>
    </aside>
  </div>
</template>

<style scoped>
.refine {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 280px;
  gap: 16px;
  align-items: stretch;
  height: 100%;
  min-height: 0;
}
.stage {
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-height: 0;
}
.stage-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-shrink: 0;
}
.panel-title {
  margin: 0;
  font-size: 15px;
  display: flex;
  align-items: center;
  gap: 8px;
}
.stage-tools {
  display: flex;
  align-items: center;
  gap: 8px;
}
.seg {
  display: flex;
  gap: 2px;
  padding: 2px;
  border-radius: 8px;
  background: var(--bg-elev);
}
.seg-btn {
  border: none;
  background: transparent;
  color: var(--text-dim);
  font-size: 12px;
  padding: 4px 10px;
  border-radius: 6px;
  cursor: pointer;
}
.seg-btn.on {
  background: var(--primary);
  color: #fff;
}
.icon-btn {
  width: 26px;
  height: 26px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--bg-elev);
  color: var(--text-dim);
  font-size: 12px;
  cursor: pointer;
  transition: all 0.15s;
}
.icon-btn:hover {
  color: var(--text);
  border-color: var(--primary);
}
.icon-btn.sm {
  width: 22px;
  height: 22px;
  font-size: 11px;
}

.canvas {
  position: relative;
  flex: 1;
  min-height: 260px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-elev);
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: center;
}
.canvas.dragging {
  border-color: var(--primary);
}
.canvas.annotating {
  cursor: crosshair;
}
.dropzone {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  width: min(360px, 80%);
  height: 160px;
  border: 1px dashed var(--border);
  border-radius: 12px;
  background: rgba(255, 255, 255, 0.02);
  color: var(--text-dim);
  cursor: pointer;
  transition: all 0.15s;
}
.dropzone:hover {
  border-color: var(--primary);
  color: var(--text);
}
.dz-icon {
  font-size: 26px;
}
.dz-text {
  font-size: 12.5px;
}
.figure {
  position: relative;
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
}
.figure img {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
  user-select: none;
  display: block;
}
.mark-layer {
  position: absolute;
  inset: 0;
  pointer-events: none;
}
.mark {
  position: absolute;
  transform: translate(-50%, -50%);
  width: 34px;
  height: 34px;
  border: none;
  background: transparent;
  padding: 0;
  cursor: pointer;
  pointer-events: auto;
}
.ring {
  position: absolute;
  inset: 0;
  border: 2px solid #ef4444;
  border-radius: 50%;
  box-shadow: 0 0 0 2px rgba(0, 0, 0, 0.35), inset 0 0 12px rgba(239, 68, 68, 0.25);
}
.mark.active .ring {
  border-color: #f59e0b;
  box-shadow: 0 0 0 3px rgba(245, 158, 11, 0.35);
}
.idx {
  position: absolute;
  top: -8px;
  right: -8px;
  min-width: 18px;
  height: 18px;
  padding: 0 4px;
  border-radius: 999px;
  background: #ef4444;
  color: #fff;
  font-size: 11px;
  line-height: 18px;
  text-align: center;
  font-family: var(--font-mono);
}
.canvas-hint {
  position: absolute;
  left: 12px;
  bottom: 10px;
  font-size: 11px;
  color: var(--text-faint);
  background: rgba(0, 0, 0, 0.42);
  padding: 3px 8px;
  border-radius: 999px;
  pointer-events: none;
}
.popover {
  position: absolute;
  transform: translate(-50%, calc(-100% - 26px));
  width: 240px;
  background: var(--panel);
  border: 1px solid var(--primary);
  border-radius: 10px;
  padding: 8px;
  box-shadow: 0 12px 30px rgba(0, 0, 0, 0.45);
  z-index: 5;
}
.popover textarea {
  width: 100%;
  box-sizing: border-box;
  resize: vertical;
  min-height: 56px;
  font-size: 12.5px;
}
.pop-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 6px;
}
.spacer {
  flex: 1;
}
.pop-btn,
.pop-del {
  border: 1px solid var(--border);
  background: var(--bg-elev);
  color: var(--text-dim);
  font-size: 12px;
  padding: 4px 10px;
  border-radius: 7px;
  cursor: pointer;
}
.pop-btn.primary {
  background: var(--gradient-brand);
  border-color: transparent;
  color: #fff;
}
.pop-del {
  color: var(--danger);
  border-color: color-mix(in srgb, var(--danger) 40%, transparent);
}

.prompt-bar {
  display: flex;
  align-items: stretch;
  gap: 10px;
  flex-shrink: 0;
}
.prompt-box {
  flex: 1;
  min-width: 0;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--bg-elev);
  padding: 8px 10px 6px;
}
.prompt-box textarea {
  width: 100%;
  border: none;
  background: transparent;
  color: var(--text);
  font-size: 13px;
  resize: none;
  outline: none;
  min-height: 46px;
  font-family: inherit;
}
.prompt-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 16px;
}
.chip {
  font-size: 11px;
  color: var(--primary);
  background: color-mix(in srgb, var(--primary) 16%, transparent);
  border-radius: 999px;
  padding: 1px 8px;
}
.queue {
  font-size: 11px;
  color: var(--warn);
}
.send {
  width: 54px;
  flex-shrink: 0;
  border: none;
  border-radius: 12px;
  background: var(--gradient-brand);
  color: #fff;
  font-size: 20px;
  cursor: pointer;
  box-shadow: 0 2px 10px rgba(99, 102, 241, 0.3);
  transition: filter 0.15s;
}
.send:hover {
  filter: brightness(1.1);
}
.send:disabled {
  opacity: 0.6;
  cursor: default;
}
.error {
  color: var(--danger);
  font-size: 12px;
  flex-shrink: 0;
}
.hidden-input {
  display: none;
}

.side {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-height: 0;
  padding: 14px 12px;
}
.side-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-shrink: 0;
}
.side-title {
  font-size: 14px;
  font-weight: 600;
}
.run-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding-right: 2px;
}
.side-empty {
  font-size: 12px;
  color: var(--text-faint);
  text-align: center;
  padding: 24px 0;
}
.run {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  padding: 6px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--bg-elev);
  text-align: left;
  cursor: pointer;
  transition: all 0.15s;
  color: inherit;
  font: inherit;
}
.run:hover {
  border-color: color-mix(in srgb, var(--primary) 55%, transparent);
}
.run.active {
  border-color: var(--primary);
  background: color-mix(in srgb, var(--primary) 12%, var(--bg-elev));
}
.run.pending {
  cursor: default;
}
.run-thumb {
  width: 56px;
  height: 56px;
  flex-shrink: 0;
  object-fit: cover;
  border-radius: 7px;
  background: var(--panel);
}
.run-thumb.placeholder {
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 11px;
  color: var(--text-dim);
  border: 1px dashed var(--border);
}
.run-info {
  min-width: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.run-top {
  display: flex;
  align-items: center;
  gap: 6px;
}
.run-time {
  font-size: 11px;
  color: var(--text-faint);
  font-family: var(--font-mono);
}
.run-prompt {
  font-size: 11.5px;
  color: var(--text-dim);
  line-height: 1.4;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-word;
}

@media (max-width: 900px) {
  .refine {
    grid-template-columns: 1fr;
    height: auto;
  }
  .side {
    max-height: 320px;
  }
}
</style>
