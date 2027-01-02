<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api, assetUrl } from '@/api/client'
import Badge from '@/components/Badge.vue'
import BeforeAfterSlider from '@/components/BeforeAfterSlider.vue'
import LogModal from '@/components/LogModal.vue'
import ModelSelector from '@/components/ModelSelector.vue'
import { useI18n } from '@/i18n'
import { useTaskStore } from '@/stores/task'
import type { OutputRun } from '@/types'

const { t } = useI18n()
const store = useTaskStore()

// 图像精修：Qwen-Image 系列（标准版 / Turbo / 8step），后端 precise_edit：原图 + 二值遮罩双参考，mask 外合成回原图
const REFINE_MODELS = [
  { value: 'qwen-image-2.1', name: 'Qwen-Image-2.1' },
  { value: 'qwen-image-2.1-turbo', name: 'Qwen-Image-2.1 Turbo' },
  { value: 'qwen-image-2.1-8step', name: 'Qwen-Image-2.1 8step' },
]
// 各模型默认步数（标准版 24；Turbo/8step 蒸馏 8 步）
const REFINE_STEP_DEFAULT: Record<string, number> = {
  'qwen-image-2.1': 24,
  'qwen-image-2.1-turbo': 8,
  'qwen-image-2.1-8step': 8,
}
const FEATHER = 20
const model = ref('qwen-image-2.1')
const usePe = ref(false)
const isQwenModel = computed(() => model.value.startsWith('qwen-image'))
/** 框选小于该比例（占短边）视为单击，落地一个默认小框 */
const CLICK_BOX = 0.08
const MIN_DRAG = 0.012
/** 框缩放的最小尺寸（归一化） */
const MIN_SIZE = 0.02

type ResizeDir = 'nw' | 'ne' | 'sw' | 'se'

interface Mark {
  id: number
  /** 归一化矩形（左上角 + 宽高，0~1），与图片实际显示区域一致 */
  x: number
  y: number
  w: number
  h: number
  text: string
}

const fileInput = ref<HTMLInputElement | null>(null)
const imageEl = ref<HTMLImageElement | null>(null)
/** 图片宽高比：让 .img-wrap 与图片显示区完全重合（纯 CSS 的 max-height 循环依赖会导致溢出裁切） */
const imgRatio = ref('')
const imageUrl = ref('')
const imageFile = ref<File | null>(null)
const dragging = ref(false)

const marks = ref<Mark[]>([])
let markSeq = 0
const promptText = ref('')
const activeMarkId = ref<number | null>(null)
const draftText = ref('')
const draftEl = ref<HTMLTextAreaElement | null>(null)

// 框选中的临时矩形（归一化）
const drawing = ref<{ x: number; y: number; w: number; h: number } | null>(null)
let dragStart: { x: number; y: number } | null = null
let dragMoved = false

// 拖动已有框移动位置（屏幕坐标起始点 + 归一化原始位置）
const moving = ref<{ id: number; sx: number; sy: number; ox: number; oy: number; moved: boolean } | null>(null)

const busy = ref(false)
const error = ref('')
const pendingId = ref('')
const resultUrl = ref('')
const histSourceUrl = ref('')

const runs = ref<OutputRun[]>([])
const loadingHistory = ref(false)
const activeRunKey = ref('')

// 历史回看时优先显示该记录的原图；本地新上传图会先清空 histSourceUrl
const beforeUrl = computed(() => histSourceUrl.value || imageUrl.value)
const afterUrl = computed(() => resultUrl.value)
const canAnnotate = computed(() => !!imageFile.value && !busy.value)
/** 视图：mark = 原图 + 标注框；compare = 前后对比滑块 */
const viewMode = ref<'mark' | 'compare'>('mark')

/**
 * 历史记录只有服务端图片，没有可上传的 File。
 * 切到标注视图时把该记录的原图取回成本地 File，才能继续加框、提交新一轮精修。
 */
async function ensureEditableBase(): Promise<boolean> {
  if (imageFile.value) return true
  const src = histSourceUrl.value
  if (!src) return false
  try {
    const res = await fetch(src)
    if (!res.ok) return false
    const blob = await res.blob()
    imageFile.value = new File([blob], 'refine-base.png', { type: blob.type || 'image/png' })
    return true
  } catch {
    return false
  }
}

async function setViewMode(v: 'mark' | 'compare') {
  viewMode.value = v
  if (v === 'mark') await ensureEditableBase()
}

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
  imgRatio.value = ''
  marks.value = []
  activeMarkId.value = null
  resultUrl.value = ''
  histSourceUrl.value = ''
  activeRunKey.value = ''
  drawing.value = null
  viewMode.value = 'mark'
  syncAnnotated()
}

function clearAll() {
  if (imageUrl.value) URL.revokeObjectURL(imageUrl.value)
  imageUrl.value = ''
  imageFile.value = null
  imgRatio.value = ''
  marks.value = []
  activeMarkId.value = null
  draftText.value = ''
  drawing.value = null
  resultUrl.value = ''
  histSourceUrl.value = ''
  activeRunKey.value = ''
  error.value = ''
  viewMode.value = 'mark'
  syncAnnotated()
}

// ---- 框选标注 ----
/**
 * 图片加载后锁定显示区宽高比。
 * 不做这件事时，img 的 max-height:100% 相对高度 auto 的 .img-wrap 会形成循环依赖，
 * 浏览器只能按宽度撑满 → 图片垂直溢出被 .canvas 裁掉，标注框在视觉上与内容错位。
 */
function onImgLoad(e: Event) {
  const el = e.target as HTMLImageElement
  if (el.naturalWidth && el.naturalHeight) {
    imgRatio.value = `${el.naturalWidth} / ${el.naturalHeight}`
  }
}

function relPoint(e: PointerEvent): { x: number; y: number } | null {
  const el = imageEl.value
  if (!el) return null
  const rect = el.getBoundingClientRect()
  if (!rect.width || !rect.height) return null
  return {
    x: Math.min(1, Math.max(0, (e.clientX - rect.left) / rect.width)),
    y: Math.min(1, Math.max(0, (e.clientY - rect.top) / rect.height)),
  }
}

function onDown(e: PointerEvent) {
  if (!canAnnotate.value || activeMarkId.value != null) return
  const p = relPoint(e)
  if (!p) return
  dragStart = p
  dragMoved = false
  drawing.value = { x: p.x, y: p.y, w: 0, h: 0 }
  ;(e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId)
}

function onMove(e: PointerEvent) {
  if (!dragStart) return
  const p = relPoint(e)
  if (!p) return
  const x = Math.min(dragStart.x, p.x)
  const y = Math.min(dragStart.y, p.y)
  const w = Math.abs(p.x - dragStart.x)
  const h = Math.abs(p.y - dragStart.y)
  if (w > MIN_DRAG || h > MIN_DRAG) dragMoved = true
  drawing.value = { x, y, w, h }
}

function onUp() {
  if (!dragStart) return
  const box = drawing.value
  dragStart = null
  drawing.value = null
  if (!box) return
  let rect = box
  if (!dragMoved || box.w < MIN_DRAG || box.h < MIN_DRAG) {
    // 单击：以点击位置为中心放一个默认小框，方便标注小目标
    const side = CLICK_BOX
    const cx = box.x + box.w / 2
    const cy = box.y + box.h / 2
    rect = {
      x: Math.min(1 - side, Math.max(0, cx - side / 2)),
      y: Math.min(1 - side, Math.max(0, cy - side / 2)),
      w: Math.min(side, 1),
      h: Math.min(side, 1),
    }
  }
  const mark: Mark = { id: ++markSeq, ...rect, text: '' }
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

// ---- 拖动框：移动位置 / 单击打开描述 ----
function onMarkDown(e: PointerEvent, m: Mark) {
  e.stopPropagation()
  if (activeMarkId.value === m.id) return
  if (!canAnnotate.value) {
    openEditor(m.id)
    return
  }
  moving.value = { id: m.id, sx: e.clientX, sy: e.clientY, ox: m.x, oy: m.y, moved: false }
  ;(e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId)
}

function onMarkMove(e: PointerEvent) {
  const mv = moving.value
  if (!mv) return
  e.stopPropagation()
  const el = imageEl.value
  if (!el) return
  const rect = el.getBoundingClientRect()
  if (!rect.width || !rect.height) return
  if (Math.abs(e.clientX - mv.sx) > 2 || Math.abs(e.clientY - mv.sy) > 2) mv.moved = true
  const m = marks.value.find((x) => x.id === mv.id)
  if (!m) return
  const dx = (e.clientX - mv.sx) / rect.width
  const dy = (e.clientY - mv.sy) / rect.height
  m.x = Math.min(Math.max(0, mv.ox + dx), Math.max(0, 1 - m.w))
  m.y = Math.min(Math.max(0, mv.oy + dy), Math.max(0, 1 - m.h))
}

function onMarkUp(e: PointerEvent, m: Mark) {
  const mv = moving.value
  moving.value = null
  if (!mv) {
    if (!canAnnotate.value) openEditor(m.id)
    return
  }
  m.x = Math.round(m.x * 1e6) / 1e6
  m.y = Math.round(m.y * 1e6) / 1e6
  // 没有位移 = 单击，打开描述编辑器
  if (!mv.moved) openEditor(m.id)
  e.stopPropagation()
}

// ---- 角点手柄：调整框大小 ----
const RESIZE_DIRS: ResizeDir[] = ['nw', 'ne', 'sw', 'se']
const resizing = ref<{
  id: number
  sx: number
  sy: number
  ox: number
  oy: number
  ow: number
  oh: number
  dir: ResizeDir
} | null>(null)

function onResizeDown(e: PointerEvent, m: Mark, dir: ResizeDir) {
  if (!canAnnotate.value) return
  e.stopPropagation()
  e.preventDefault()
  closeEditor()
  resizing.value = { id: m.id, sx: e.clientX, sy: e.clientY, ox: m.x, oy: m.y, ow: m.w, oh: m.h, dir }
  ;(e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId)
}

function onResizeMove(e: PointerEvent) {
  const rz = resizing.value
  if (!rz) return
  e.stopPropagation()
  const el = imageEl.value
  if (!el) return
  const rect = el.getBoundingClientRect()
  if (!rect.width || !rect.height) return
  const m = marks.value.find((x) => x.id === rz.id)
  if (!m) return
  const dx = (e.clientX - rz.sx) / rect.width
  const dy = (e.clientY - rz.sy) / rect.height
  let { ox: x, oy: y, ow: w, oh: h } = rz
  if (rz.dir.includes('e')) w = Math.min(Math.max(MIN_SIZE, rz.ow + dx), 1 - rz.ox)
  if (rz.dir.includes('s')) h = Math.min(Math.max(MIN_SIZE, rz.oh + dy), 1 - rz.oy)
  if (rz.dir.includes('w')) {
    const nx = Math.min(Math.max(0, rz.ox + dx), rz.ox + rz.ow - MIN_SIZE)
    w = rz.ox + rz.ow - nx
    x = nx
  }
  if (rz.dir.includes('n')) {
    const ny = Math.min(Math.max(0, rz.oy + dy), rz.oy + rz.oh - MIN_SIZE)
    h = rz.oy + rz.oh - ny
    y = ny
  }
  m.x = x
  m.y = y
  m.w = w
  m.h = h
}

function onResizeUp() {
  const rz = resizing.value
  resizing.value = null
  if (!rz) return
  const m = marks.value.find((x) => x.id === rz.id)
  if (!m) return
  m.x = Math.round(m.x * 1e6) / 1e6
  m.y = Math.round(m.y * 1e6) / 1e6
  m.w = Math.round(m.w * 1e6) / 1e6
  m.h = Math.round(m.h * 1e6) / 1e6
}

function closeEditor() {
  const id = activeMarkId.value
  if (id != null) {
    const m = marks.value.find((x) => x.id === id)
    // 空描述的新框：关闭即丢弃，避免留下无意义标记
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

/** 提示词里只保留用户手写内容（去掉圆圈编号行） */
function userPromptOnly(): string {
  return promptText.value
    .split('\n')
    .filter((line) => {
      const s = line.trim()
      if (!s) return false
      return !/^[\u2460-\u2473]/.test(s) && !/^\[\d+\]/.test(s)
    })
    .join('\n')
}

// 把标注描述同步进提示词：保留用户手写内容，编号行整段重建
function syncAnnotated() {
  const keep = userPromptOnly()
  const anno: string[] = []
  marks.value.forEach((m, i) => {
    if (m.text.trim()) anno.push(`${labelOf(i)} ${m.text.trim()}`)
  })
  promptText.value = [keep, ...anno].filter(Boolean).join('\n')
}

// ---- 遮罩合成：黑底 + 框内白色实心矩形（略外扩，给模型上下文）----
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
  const pad = Math.round(Math.min(w, h) * 0.006)
  for (const m of marks.value) {
    const x = Math.max(0, m.x * w - pad)
    const y = Math.max(0, m.y * h - pad)
    const rw = Math.min(w - x, m.w * w + pad * 2)
    const rh = Math.min(h - y, m.h * h + pad * 2)
    ctx.fillRect(x, y, rw, rh)
  }
  return await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/png'))
}

// ---- 标注参考图：原图 + 红框描边，框线画在遮罩外沿之外 ----
// 只把黑白 mask 喂给模型时，模型会把白块当成画面内容整块刷成色块（紫块事故），
// 因此改用"红框标注图"引导；框线落在 mask 之外，合成回贴后必然被原图覆盖，不会残留。
async function buildMark(file: File): Promise<Blob | null> {
  const el = imageEl.value
  const w = el?.naturalWidth || 0
  const h = el?.naturalHeight || 0
  if (!w || !h) return null
  const canvas = document.createElement('canvas')
  canvas.width = w
  canvas.height = h
  const ctx = canvas.getContext('2d')
  if (!ctx) return null
  let bitmap: ImageBitmap | null = null
  try {
    bitmap = await createImageBitmap(file)
    ctx.drawImage(bitmap, 0, 0, w, h)
  } catch {
    if (el) ctx.drawImage(el, 0, 0, w, h)
  } finally {
    bitmap?.close?.()
  }
  const lw = Math.max(4, Math.round(Math.min(w, h) * 0.004))
  // 遮罩外扩量 + 线宽，保证红框整体落在 mask 白区之外
  const pad = Math.round(Math.min(w, h) * 0.006) + lw
  ctx.strokeStyle = '#ff0000'
  ctx.lineWidth = lw
  for (const m of marks.value) {
    ctx.strokeRect(
      m.x * w - pad,
      m.y * h - pad,
      Math.min(w - (m.x * w - pad), m.w * w + pad * 2),
      Math.min(h - (m.y * h - pad), m.h * h + pad * 2),
    )
  }
  return await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, 'image/png'))
}
async function submit() {
  const file = imageFile.value
  if (!file) {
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
    fd.append('image', file)
    // 有标注走遮罩精确编辑；无标注退化为整图指令编辑
    if (marks.value.length) {
      const mask = await buildMask()
      if (mask) fd.append('mask', new File([mask], 'mask.png', { type: 'image/png' }), 'mask.png')
      // 红框标注图：给模型"改哪儿"的视觉引导；mask 只负责合成
      const mark = await buildMark(file)
      if (mark) fd.append('mark', new File([mark], 'mark.png', { type: 'image/png' }), 'mark.png')
    }
    fd.append('prompt', promptText.value.trim())
    fd.append('model', model.value)
    fd.append('mode', 'refine')
    fd.append('annotation_style', 'mask')
    fd.append('composite', 'true')
    fd.append('feather', String(FEATHER))
    fd.append('num_inference_steps', String(REFINE_STEP_DEFAULT[model.value] ?? 24))
    fd.append('use_pe', String(usePe.value))
    // 标注随任务存档，历史回看时可复原框与描述
    fd.append(
      'marks',
      JSON.stringify({
        user: userPromptOnly(),
        marks: marks.value.map((m) => ({ x: m.x, y: m.y, w: m.w, h: m.h, text: m.text })),
      }),
    )
    const res = await api.submitEdit(fd)
    store.track(res.task_id, 'edit')
    pendingId.value = res.task_id
    resultUrl.value = ''
    activeRunKey.value = ''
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
      if (out) resultUrl.value = assetUrl(out)
      pendingId.value = ''
      viewMode.value = 'compare'
      loadHistory()
    } else if (task.status === 'failed' || task.status === 'cancelled') {
      error.value = task.error || t('refine.errTaskFailed')
      pendingId.value = ''
      loadHistory()
    }
  },
  // store.upsert 对已存在任务做原地合并（引用不变），必须 deep 才能收到终态
  { deep: true },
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

/** 历史记录的标注存档（后端 marks.json）→ 前端标记结构 */
function restoreMarks(raw: unknown): { user: string; marks: Mark[] } {
  const obj = (raw || {}) as { user?: unknown; marks?: unknown }
  const list = Array.isArray(obj.marks) ? obj.marks : []
  const restored: Mark[] = []
  for (const item of list) {
    const m = item as Partial<Mark>
    const num = (v: unknown) => (typeof v === 'number' && v >= 0 && v <= 1 ? v : null)
    const x = num(m.x)
    const y = num(m.y)
    const w = num(m.w)
    const h = num(m.h)
    if (x == null || y == null || w == null || h == null) continue
    restored.push({ id: ++markSeq, x, y, w, h, text: String(m.text ?? '') })
  }
  return { user: typeof obj.user === 'string' ? obj.user : '', marks: restored }
}

async function openRun(run: OutputRun, img: string) {
  activeRunKey.value = runKey(run, img)
  resultUrl.value = assetUrl(`${run.path}/${img}`)
  histSourceUrl.value = run.sources?.length ? assetUrl(`${run.path}/${run.sources[0]}`) : ''
  imgRatio.value = ''
  // 历史回看以该记录原图为基准：清掉本地未提交的 File，切标注时再按需取回
  imageFile.value = null
  const { user, marks: restored } = restoreMarks((run as unknown as { marks?: unknown }).marks)
  marks.value = restored
  activeMarkId.value = null
  promptText.value = ''
  const params = (run.params || {}) as Record<string, unknown>
  if (typeof params.model === 'string' && REFINE_MODELS.some((m) => m.value === params.model)) {
    model.value = params.model
  }
  usePe.value = params.use_pe === true
  syncAnnotated()
  if (user) {
    promptText.value = [user, ...promptText.value.split('\n').filter(Boolean)].join('\n')
  }
  error.value = ''
  // 历史记录：默认前后对比；想看/继续改标注切「标注」
  viewMode.value = resultUrl.value && histSourceUrl.value ? 'compare' : 'mark'
  // 进标注视图就必须能继续加框：把该记录原图取回成本地基准图
  if (viewMode.value === 'mark') await ensureEditableBase()
}

// ---- 历史操作：运行记录 / 删除 ----
const logOpen = ref(false)
const logTaskId = ref<string | null>(null)
const logLines = ref<string[] | null>(null)
/** 两段式删除确认：第一次点击变红提示，再点执行（避免误删） */
const delKey = ref('')

/** 清掉当前回看的内容，但保留本地正在编辑的上传图 */
function clearViewer() {
  histSourceUrl.value = ''
  resultUrl.value = ''
  marks.value = []
  activeMarkId.value = null
  drawing.value = null
  activeRunKey.value = ''
  syncAnnotated()
}

async function openLog(run: OutputRun) {
  logTaskId.value = (run as { task_id?: string | null }).task_id ?? null
  logLines.value = null
  logOpen.value = true
  // 任务内存日志随重启丢失，历史批次回落到批次内 input_prompt.txt + 产物清单
  if (!logTaskId.value) {
    try {
      const res = await api.outputLog(run.stamp)
      logLines.value = res.lines
    } catch (e) {
      logLines.value = [String((e as Error).message || e)]
    }
  }
}

async function askDelete(run: OutputRun) {
  const key = run.stamp
  if (delKey.value !== key) {
    delKey.value = key
    window.setTimeout(() => {
      if (delKey.value === key) delKey.value = ''
    }, 4000)
    return
  }
  delKey.value = ''
  try {
    await api.deleteImage(run.stamp, run.images[0])
    if (activeRunKey.value === runKey(run, run.images[0])) clearViewer()
    await loadHistory()
  } catch (e) {
    error.value = String((e as Error).message || e)
  }
}

function fmtTime(iso?: string): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  const p = (n: number) => String(n).padStart(2, '0')
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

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
        </h2>
        <div class="stage-tools">
          <ModelSelector v-model="model" model-id="qwen-image-2.1" :options="REFINE_MODELS" />
          <div v-if="afterUrl" class="view-seg">
            <button type="button" :class="{ on: viewMode === 'compare' }" @click="setViewMode('compare')">
              {{ t('refine.compare') }}
            </button>
            <button type="button" :class="{ on: viewMode === 'mark' }" @click="setViewMode('mark')">
              {{ t('refine.annotate') }}
            </button>
          </div>
          <span v-if="afterUrl && viewMode === 'compare'" class="cmp-tip">{{ t('refine.compareTip') }}</span>
          <button v-if="beforeUrl || afterUrl" class="icon-btn" type="button" :title="t('refine.clear')" @click="clearAll">
            ✕
          </button>
        </div>
      </div>

      <div
        class="canvas"
        :class="{ dragging }"
        @dragover.prevent="dragging = true"
        @dragleave.prevent="dragging = false"
        @drop.prevent="onDrop"
      >
        <!-- 空态：点击或拖拽上传 -->
        <button v-if="!beforeUrl && !afterUrl" class="dropzone" type="button" @click="pickFile">
          <span class="dz-icon">🖼</span>
          <span class="dz-text">{{ t('refine.upload') }}</span>
        </button>

        <!-- 结果态：前后对比滑块 -->
        <BeforeAfterSlider
          v-else-if="afterUrl && beforeUrl && viewMode === 'compare'"
          :before="beforeUrl"
          :after="afterUrl"
          :labels="{ left: t('refine.original'), right: t('refine.result') }"
        />

        <!-- 原图态：框选标注 -->
        <div v-else class="figure">
          <div
            class="img-wrap"
            :class="{ annotating: canAnnotate }"
            :style="imgRatio ? { aspectRatio: imgRatio } : undefined"
            @pointerdown="onDown"
            @pointermove="onMove"
            @pointerup="onUp"
            @pointercancel="onUp"
          >
            <img ref="imageEl" :src="beforeUrl" alt="" draggable="false" @load="onImgLoad" />
            <div class="mark-layer">
              <button
                v-for="(m, i) in marks"
                :key="m.id"
                type="button"
                class="mk"
                :class="{ active: activeMarkId === m.id, moving: moving?.id === m.id, resizing: resizing?.id === m.id }"
                :style="{ left: m.x * 100 + '%', top: m.y * 100 + '%', width: m.w * 100 + '%', height: m.h * 100 + '%' }"
                @pointerdown="onMarkDown($event, m)"
                @pointermove="onMarkMove"
                @pointerup="onMarkUp($event, m)"
                @pointercancel="onMarkUp($event, m)"
              >
                <span class="idx">{{ i + 1 }}</span>
                <template v-if="canAnnotate">
                  <span
                    v-for="d in RESIZE_DIRS"
                    :key="d"
                    class="hdl"
                    :class="'hdl-' + d"
                    @pointerdown="onResizeDown($event, m, d)"
                    @pointermove="onResizeMove"
                    @pointerup="onResizeUp"
                    @pointercancel="onResizeUp"
                  ></span>
                </template>
              </button>
              <div
                v-if="drawing"
                class="mk drawing"
                :style="{ left: drawing.x * 100 + '%', top: drawing.y * 100 + '%', width: drawing.w * 100 + '%', height: drawing.h * 100 + '%' }"
              ></div>
            </div>
          </div>

          <!-- 标注描述输入：贴着框底边弹出 -->
          <div
            v-if="activeMarkId != null"
            class="popover"
            :style="{
              left: ((marks.find((m) => m.id === activeMarkId)?.x ?? 0.5) + (marks.find((m) => m.id === activeMarkId)?.w ?? 0) / 2) * 100 + '%',
              top: ((marks.find((m) => m.id === activeMarkId)?.y ?? 0.5) + (marks.find((m) => m.id === activeMarkId)?.h ?? 0)) * 100 + '%',
            }"
            @pointerdown.stop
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

        <div v-if="canAnnotate && !afterUrl" class="canvas-hint">{{ t('refine.annotateHint') }}</div>
      </div>

      <!-- 提示词条 -->
      <div class="prompt-bar">
        <div class="prompt-box">
          <div class="ta-row">
            <textarea
              v-model="promptText"
              rows="2"
              :placeholder="t('refine.promptPlaceholder')"
              @keydown.enter.meta.prevent="submit"
              @keydown.enter.ctrl.prevent="submit"
            ></textarea>
            <button class="send" type="button" :disabled="busy" :title="t('refine.send')" @click="submit">
              {{ busy ? '…' : '↑' }}
            </button>
          </div>
          <div class="prompt-meta">
            <span v-if="marks.length" class="chip">{{ t('refine.markCount', { n: marks.length }) }}</span>
            <label v-if="isQwenModel" class="pe-check">
              <input type="checkbox" v-model="usePe" />
              <span>{{ t('edit.usePe') }}</span>
            </label>
            <span v-if="store.activeCount > 0" class="queue">{{ t('refine.queueHint') }}</span>
          </div>
        </div>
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

        <div
          v-for="run in runs"
          :key="run.stamp"
          class="run"
          role="button"
          tabindex="0"
          :class="{ active: activeRunKey === runKey(run, run.images[0]) }"
          @click="openRun(run, run.images[0])"
          @keydown.enter="openRun(run, run.images[0])"
        >
          <img class="run-thumb" :src="`${assetUrl(`${run.path}/${run.images[0]}`)}?t=${run.stamp}`" alt="" loading="lazy" />
          <div class="run-info">
            <div class="run-top">
              <span class="run-time">{{ fmtTime(run.created_at) }}</span>
            </div>
            <div class="run-prompt">{{ run.prompt }}</div>
          </div>
          <div class="run-ops">
            <button class="op" type="button" :title="t('refine.viewLog')" @click.stop="openLog(run)">≡</button>
            <button
              class="op"
              type="button"
              :class="{ danger: delKey === run.stamp }"
              :title="delKey === run.stamp ? t('refine.deleteConfirm') : t('refine.delete')"
              @click.stop="askDelete(run)"
            >
              {{ delKey === run.stamp ? '!' : '🗑' }}
            </button>
          </div>
        </div>
      </div>

      <LogModal v-model="logOpen" :task-id="logTaskId" :lines="logLines" />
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
.cmp-tip {
  font-size: 11px;
  color: var(--text-faint);
}
.view-seg {
  display: inline-flex;
  gap: 2px;
  padding: 2px;
  background: var(--surface-2, #1b1b22);
  border-radius: 8px;
}
.view-seg button {
  padding: 3px 10px;
  font-size: 11px;
  color: var(--text-faint);
  background: transparent;
  border: none;
  border-radius: 6px;
  cursor: pointer;
}
.view-seg button.on {
  color: #fff;
  background: var(--brand, #5b6cff);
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
/* 对比滑块在本页铺满画布（组件的 flex:1 在横向 flex 容器里撑不出高度） */
.canvas :deep(.ba) {
  position: absolute;
  inset: 0;
  width: auto;
  flex: none;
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

/* 标注画布：img-wrap 紧贴图片实际显示尺寸，标记百分比与像素一致 */
.figure {
  position: relative;
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 8px;
  box-sizing: border-box;
}
.img-wrap {
  position: relative;
  display: block;
  max-width: 100%;
  max-height: 100%;
  width: auto;
  height: 100%;
  line-height: 0;
}
.img-wrap.annotating {
  cursor: crosshair;
}
.img-wrap img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
  user-select: none;
  -webkit-user-drag: none;
  border-radius: 4px;
}
.mark-layer {
  position: absolute;
  inset: 0;
  pointer-events: none;
}
.mk {
  position: absolute;
  border: 2px solid #ef4444;
  border-radius: 4px;
  background: rgba(239, 68, 68, 0.12);
  box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.45);
  padding: 0;
  pointer-events: auto;
  cursor: pointer;
}
.mk.active {
  border-color: #f59e0b;
  background: rgba(245, 158, 11, 0.16);
}
/* 可编辑时整框可拖动移动位置 */
.img-wrap.annotating .mk {
  cursor: move;
  touch-action: none;
}
.mk.moving {
  cursor: grabbing;
  opacity: 0.85;
  border-color: #f59e0b;
}
.mk.resizing {
  border-color: #f59e0b;
}
/* 四角缩放手柄 */
.hdl {
  position: absolute;
  width: 10px;
  height: 10px;
  border-radius: 2px;
  background: #fff;
  border: 2px solid #ef4444;
  box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.35);
  pointer-events: auto;
  touch-action: none;
}
.hdl-nw {
  left: -5px;
  top: -5px;
  cursor: nwse-resize;
}
.hdl-ne {
  right: -5px;
  top: -5px;
  cursor: nesw-resize;
}
.hdl-sw {
  left: -5px;
  bottom: -5px;
  cursor: nesw-resize;
}
.hdl-se {
  right: -5px;
  bottom: -5px;
  cursor: nwse-resize;
}
.mk.active .hdl {
  border-color: #f59e0b;
}
.mk.drawing {
  border-style: dashed;
  background: rgba(239, 68, 68, 0.08);
  pointer-events: none;
}
.idx {
  position: absolute;
  top: 2px;
  left: 2px;
  z-index: 2;
  min-width: 17px;
  height: 17px;
  padding: 0 4px;
  border-radius: 4px;
  background: #ef4444;
  color: #fff;
  font-size: 11px;
  line-height: 17px;
  text-align: center;
  pointer-events: none;
  font-family: var(--font-mono);
}
.mk.active .idx {
  background: #f59e0b;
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
  transform: translate(-50%, 10px);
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
/* 输入行：textarea 与方形发送按钮同排，按钮垂直居中 */
.ta-row {
  display: flex;
  align-items: center;
  gap: 8px;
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
  flex: 1;
  min-width: 0;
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
.pe-check {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--text-dim);
  cursor: pointer;
}
.pe-check input {
  accent-color: var(--primary);
  cursor: pointer;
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
  width: 36px;
  height: 36px;
  flex-shrink: 0;
  display: grid;
  place-items: center;
  border: none;
  border-radius: 10px;
  background: var(--gradient-brand);
  color: #fff;
  font-size: 17px;
  line-height: 1;
  cursor: pointer;
  box-shadow: 0 2px 8px rgba(99, 102, 241, 0.28);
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
.run-ops {
  position: absolute;
  top: 4px;
  right: 4px;
  display: flex;
  gap: 2px;
  opacity: 0;
  transition: opacity 0.15s;
}
.run {
  position: relative;
}
.run:hover .run-ops,
.run:focus-within .run-ops {
  opacity: 1;
}
.op {
  width: 22px;
  height: 22px;
  border-radius: 6px;
  border: 1px solid var(--border);
  background: color-mix(in srgb, var(--bg-elev) 88%, transparent);
  color: var(--text-dim);
  font-size: 11px;
  line-height: 1;
  cursor: pointer;
}
.op:hover {
  color: var(--text);
  border-color: var(--primary);
}
.op.danger {
  color: #fff;
  background: #ef4444;
  border-color: #ef4444;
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
