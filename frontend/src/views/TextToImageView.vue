<script setup lang="ts">
import { computed, ref, watch, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { api, assetUrl } from '@/api/client'
import { downloadImage } from '@/utils/download'
import { useTaskStore } from '@/stores/task'
import { useReuseStore } from '@/stores/reuse'
import { useModelStore } from '@/stores/model'
import ParamNumberField from '@/components/ParamNumberField.vue'
import RatioSelector from '@/components/RatioSelector.vue'
import HistoryGallery from '@/components/HistoryGallery.vue'
import ModelSelector from '@/components/ModelSelector.vue'
import PromptOptimizerModal from '@/components/PromptOptimizerModal.vue'
import PromptTagModal from '@/components/PromptTagModal.vue'
import FieldGroup from '@/components/FieldGroup.vue'
import Badge from '@/components/Badge.vue'
import { generateRandomPrompt } from '@/utils/randomPrompt'
import { cachedCategories, labelOf, loadCategories } from '@/utils/categories'
import { useI18n } from '@/i18n'
import type { OutputRun } from '@/types'

const store = useTaskStore()
const router = useRouter()
const reuse = useReuseStore()
const modelStore = useModelStore()
const { t } = useI18n()

const prompt = ref('夏日冰饮节海报：夏日冰饮节主标题、冰爽一夏副标题、冰饮与水果元素、渐变蓝橙背景、商业促销设计')
const negative = ref('blurry, low quality, watermark, text artifacts')
const model = ref('qwen-image-2.1')
const usePe = ref(false) // PE-T2I 提示词增强（仅 qwen-image 系列）
const ratio = ref('16:9')
const steps = ref(20)
const showSampling = ref(false) // 采样参数折叠（默认折叠，普通用户不关心）
// 种子：默认秒级时间戳；随机按钮生成 6 位数
const seed = ref(Math.floor(Date.now() / 1000))
const cfg = ref(2.5) // 0 = 不传，用引擎默认 CFG；各模型默认值见 MODEL_CFG_DEFAULT
// 当前模型保留 CFG 参数（0 = 不传，使用引擎默认值）
const showCfg = computed(() => true)

function randomSeed() {
  seed.value = Math.floor(100000 + Math.random() * 900000) // 6 位数
}
const busy = ref(false)
const error = ref('')
const tagOpen = ref(false)
const randomLoading = ref(false)

// 分类字典来自后端 /api/categories（单一事实源 config/categories.json）
const categoryOptions = computed(() => cachedCategories())

/** 🎲 AI 随机提示词：走 LLM 生成（分类随机感知），失败兜底本地随机 */
async function handleRandom() {
  randomLoading.value = true
  try {
    const cats = categoryOptions.value
    const randomCat = cats.length ? cats[Math.floor(Math.random() * cats.length)].key : undefined
    const res = await api.randomPrompt({ with_text: false, count: 1, category: randomCat, target_model: model.value })
    const item = res.items?.[0]
    if (item?.prompt) {
      prompt.value = item.prompt
      if (item.negative_prompt != null) negative.value = item.negative_prompt
      return
    }
    throw new Error('empty')
  } catch {
    const r = generateRandomPrompt()
    prompt.value = r.prompt
  } finally {
    randomLoading.value = false
  }
}

// 各模型推荐默认步数（后端 /api/models 下发优先，此处为内置兜底）
const MODEL_STEP_DEFAULT: Record<string, number> = {
  'qwen-image-2.1': 20,
  'qwen-image-2.1-turbo': 8,
  'flux-2-klein-9b': 4,
  'flux-3-klein': 16,
  'longcat-image': 28,
}
// 各模型默认 CFG（蒸馏模型引导已烘焙进权重，CFG=1.0，负向提示不生效）
const MODEL_CFG_DEFAULT: Record<string, number> = {
  'qwen-image-2.1': 2.5,
  'qwen-image-2.1-turbo': 1.0,
  'flux-2-klein-9b': 1.0,
  'flux-3-klein': 1.0,
  'longcat-image': 5.0,
}

function metaOf(id: string) {
  return modelStore.models.find((m) => m.id === id)
}

// 切换模型时同步步数 / CFG 默认值（后端配置优先，兜底字典次之）
watch(model, (m) => {
  const meta = metaOf(m)
  steps.value = meta?.steps ?? MODEL_STEP_DEFAULT[m] ?? steps.value
  cfg.value = meta?.cfg ?? MODEL_CFG_DEFAULT[m] ?? cfg.value
})

const RATIOS = [
  { value: '1:1', label: '1:1' },
  { value: '2:3', label: '2:3' },
  { value: '3:4', label: '3:4' },
  { value: '16:9', label: '16:9' },
  { value: '9:16', label: '9:16' },
  { value: 'custom', label: t('ratio.custom') },
]

const DIMS: Record<string, [number, number]> = {
  '1:1': [1024, 1024],
  '2:3': [1024, 1536],
  '3:4': [896, 1216],
  '16:9': [1536, 864],
  '9:16': [864, 1536],
}

// 自定义画布宽高（16 的倍数，单边建议 ≤4096）
const customW = ref(DIMS['16:9'][0])
const customH = ref(DIMS['16:9'][1])
const dimHint = ref('')

// 点击比例 chip → 输入框同步该比例真实分辨率
watch(ratio, (r) => {
  if (r !== 'custom' && DIMS[r]) {
    const [w, h] = DIMS[r]
    customW.value = w
    customH.value = h
    dimHint.value = ''
  }
})

// 手动修改任意输入框 → 自动切为自定义模式
function onCustomInput() {
  if (ratio.value !== 'custom') ratio.value = 'custom'
}

// 光标移出：非 16 倍数 → 自动修正为最近倍数并提示；>4096 → 钳制为 4096
function normalizeDim(v: number): number {
  if (!Number.isFinite(v) || v <= 0) return v
  let n = Math.round(v)
  if (n > 4096) n = 4096
  if (n < 256) return 256
  const r = n % 16
  if (r !== 0) {
    const down = n - r
    const up = n + (16 - r)
    // 等距时向上取（如 1080 → 1088），避免落到非 32 倍数后又被后端二次对齐
    n = n - down < up - n ? down : up
  }
  return n
}
let dimHintTimer: ReturnType<typeof setTimeout> | null = null
function showDimHint(msg: string, ms = 6000) {
  dimHint.value = msg
  if (dimHintTimer) clearTimeout(dimHintTimer)
  dimHintTimer = setTimeout(() => {
    dimHint.value = ''
  }, ms)
}
// 把「原值 → 修正值」拼成可读片段（只列被修正的项）
function dimFixDetail(fixes: { name: string; from: number; to: number }[]): string {
  return fixes.map((f) => `${f.name} ${f.from} → ${f.to}`).join(' / ')
}
function onBlurDim(which: 'w' | 'h') {
  const cur = which === 'w' ? customW.value : customH.value
  if (!cur || cur <= 0) return
  const raw = Math.round(cur)
  const fixed = normalizeDim(raw)
  if (fixed !== raw) {
    if (which === 'w') customW.value = fixed
    else customH.value = fixed
    const name = which === 'w' ? t('t2i.width') : t('t2i.height')
    const extra = raw > 4096 ? t('t2i.dimExtraMax') : ''
    showDimHint(t('t2i.dimFixed', { detail: `${name} ${raw} → ${fixed}`, extra }), 4000)
  } else if (dimHintTimer) {
    clearTimeout(dimHintTimer)
    dimHint.value = ''
  }
}

// 已配置图像模型 ID（以后端 /api/models 为准，兜底内置三项）
const MODEL_IDS = computed(() => {
  // longcat-image-edit 为纯参考图编辑模型，不在文生图视图提供
  const ids = modelStore.models.map((m) => m.id).filter((id) => id !== 'longcat-image-edit')
  return ids.length ? ids : ['qwen-image-2.1', 'qwen-image-2.1-turbo', 'flux-2-klein-9b']
})

// PE 提示词增强仅对 qwen-image 系列生效
const isQwenModel = computed(() => model.value.startsWith('qwen-image'))

const latestTask = ref<any>(null)

// ---- 大图预览（上半）----
// 支持多图：urls/stamps/names 平行数组 + index 切换
interface PreviewState {
  urls: string[]
  stamps: string[]
  names: string[]
  index: number
  prompt: string
  pinned: boolean
  /** 生成元信息（模型 / 尺寸等），自动预览时从任务参数取 */
  meta?: string[]
  /** 分类（自动预览时从任务参数取） */
  category?: string
}
const preview = ref<PreviewState | null>(null)

// 结果预览图真实像素尺寸（加载后左上角角标）
const previewSize = ref('')
function onPreviewLoad(e: Event) {
  const el = e.target as HTMLImageElement
  if (el.naturalWidth) previewSize.value = `${el.naturalWidth}×${el.naturalHeight}`
}

const previewUrl = computed(() => {
  if (preview.value?.urls?.length) return preview.value.urls[preview.value.index] ?? preview.value.urls[0]
  if (store.lastResult?.outputs?.length) return assetUrl(store.lastResult.outputs[0])
  return ''
})

// ---- 历史记录快速导航：←/→ 切换前后历史并回填参数 ----
const historyRuns = ref<OutputRun[]>([])
const historyRef = ref<InstanceType<typeof HistoryGallery> | null>(null)
const historyInitDone = ref(false)
const hasHistory = computed(() => historyRuns.value.some((r) => r.images.length))

// 当前预览在历史列表中的位置（用于计数徽标）
const curHistIndex = computed(() => {
  const p = preview.value
  if (!p) return -1
  const stamp = p.stamps?.[p.index]
  if (!stamp) return -1
  return historyRuns.value.findIndex((r) => r.stamp === stamp)
})

function onHistoryLoaded(runs: OutputRun[]) {
  historyRuns.value = runs
  // 首次历史回调：只记录、不回填首条，保留表单自带默认提示词
  if (!historyInitDone.value) {
    historyInitDone.value = true
    return
  }
  // 默认展示最近一条历史（仅当当前没有任何预览、且没有从主页"做同款"回填时，避免覆盖带入内容）
  if (!preview.value && !store.lastResult?.outputs?.length && !reuseApplied.value) {
    const first = runs.find((r) => r.images.length)
    if (first) historyRef.value?.selectRun(first.stamp)
  }
}

// dir: -1 = 上一条（更新），1 = 下一条（更旧），循环
function navHistory(dir: -1 | 1) {
  const p = preview.value
  if (!p) return
  viewingHistory.value = true
  const n = historyRuns.value.length
  if (!n) return
  // 当前预览在完整列表中的位置；预览不存在/已被删时从头部开始
  let cur = curHistIndex.value
  if (cur < 0) {
    const curStamp = p.stamps?.[p.index]
    cur = curStamp ? historyRuns.value.findIndex((r) => r.stamp === curStamp) : -1
  }
  if (cur < 0) cur = 0
  // 在完整列表上从 cur+dir 起循环跳过空组（删除后当前组可能已无图），避免过滤数组索引错位
  for (let k = 0; k < n; k++) {
    const i = (((cur + dir + k * dir) % n) + n) % n
    const r = historyRuns.value[i]
    if (r.images.length) {
      if (historyRef.value?.selectRun(r.stamp)) return
    }
  }
}

// 键盘 ←/→ 切换历史；输入框/文本域内不响应，避免干扰打字
function onPreviewKeydown(e: KeyboardEvent) {
  if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return
  const t = e.target as HTMLElement | null
  if (t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable)) return
  if (!preview.value) return
  e.preventDefault()
  navHistory(e.key === 'ArrowLeft' ? -1 : 1)
}

// 预览区：手动收录/取消收录主页（★）
const pinBusy = ref(false)
async function togglePreviewPin() {
  const p = preview.value
  if (!p || pinBusy.value) return
  const stamp = p.stamps?.[p.index]
  const img = p.names?.[p.index]
  if (!stamp || !img) return
  pinBusy.value = true
  try {
    if (p.pinned) await api.unpinImage(stamp, img)
    else await api.pinImage(stamp, img)
    p.pinned = !p.pinned
  } finally {
    pinBusy.value = false
  }
}

// 生成成功 → 自动展示最新结果（含多图）；用户浏览历史时不打断
const viewingHistory = ref(false)
watch(
  () => store.lastResult,
  (r) => {
    if (r?.outputs?.length && !viewingHistory.value) {
      const outs = r.outputs.map(String)
      const stamps = outs.map((o) => String(o).match(/(\d{8}_\d{6})/)?.[1] ?? '')
      const names = outs.map((o) => o.split('/').pop() ?? '')
      // 元信息：模型 / 尺寸（来自任务参数）
      const t = store.tasks[r.taskId]
      const meta: string[] = []
      if (t?.model) meta.push(String(t.model).replace(/^.*[\\/]/, '').slice(0, 26))
      const tp = (t?.params ?? {}) as Record<string, unknown>
      if (tp.width && tp.height) meta.push(`${tp.width}×${tp.height}`)
      else if (tp.output_size) meta.push(String(tp.output_size))
      preview.value = {
        urls: outs.map(assetUrl),
        stamps,
        names,
        index: 0,
        prompt: '',
        pinned: false, // 新生成默认不收录主页
        meta,
        category: String(tp.category ?? ''),
      }
    }
  },
)

// 预览区元信息：历史记录从 runs 匹配（模型/尺寸），否则用 preview.meta
const previewMeta = computed<string[]>(() => {
  const p = preview.value
  if (!p) return []
  const stamp = p.stamps?.[p.index]
  const run = historyRuns.value.find((r) => r.stamp === stamp)
  if (run) {
    const parts: string[] = []
    const rp = (run.params ?? {}) as Record<string, unknown>
    const m = String(rp.model ?? '').replace(/^.*[\\/]/, '').slice(0, 26)
    if (m) parts.push(m)
    if (rp.output_size) parts.push(String(rp.output_size))
    else if (rp.input_size && rp.output_size) parts.push(`${rp.input_size} → ${rp.output_size}`)
    else if (rp.width && rp.height) parts.push(`${rp.width}×${rp.height}`)
    return parts
  }
  return p.meta ?? []
})

// 批次号 → YYYY/MM/DD hh:mm:ss（stamp 即本地生成时刻，直接格式化避免时区偏差）
function fmtStampDate(stamp: string | undefined): string {
  if (!stamp) return ''
  const m = stamp.match(/^(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})$/)
  if (!m) return stamp
  return `${m[1]}/${m[2]}/${m[3]} ${m[4]}:${m[5]}:${m[6]}`
}

// ---- 预览区分类：显示 + 下拉选择更新 ----
const catOpen = ref(false)
const curCategory = computed(() => {
  const p = preview.value
  if (!p) return ''
  const stamp = p.stamps?.[p.index]
  const run = historyRuns.value.find((r) => r.stamp === stamp)
  if (run?.category) return run.category
  return p.category ?? ''
})
const curCategoryLabel = computed(() => labelOf(curCategory.value, t('result.uncategorized')))
function onCatDocClick() {
  catOpen.value = false
}
async function setPreviewCategory(cat: string) {
  catOpen.value = false
  const p = preview.value
  if (!p) return
  const stamp = p.stamps?.[p.index]
  if (!stamp) return
  try {
    await api.setCategory(stamp, cat)
    p.category = cat
    const run = historyRuns.value.find((r) => r.stamp === stamp)
    if (run) run.category = cat
  } catch {
    /* 静默：更新失败保持原值 */
  }
}

// ---- 参数回填（主页做同款 / 历史点击共用） ----
function fillParams(q: Record<string, any>) {
  if (q.prompt) prompt.value = String(q.prompt)
  if (q.negative_prompt) negative.value = String(q.negative_prompt)
  if (q.model && MODEL_IDS.value.includes(q.model)) model.value = q.model
  if (q.width && q.height) {
    const found = Object.entries(DIMS).find(([, [w, h]]) => w === Number(q.width) && h === Number(q.height))
    if (found) {
      ratio.value = found[0]
    } else {
      ratio.value = 'custom'
      customW.value = Number(q.width)
      customH.value = Number(q.height)
    }
  }
  if (q.num_inference_steps) steps.value = Number(q.num_inference_steps)
  if (q.seed) seed.value = Number(q.seed)
  if (q.guidance_scale != null) cfg.value = Number(q.guidance_scale)
  if (q.use_pe != null) usePe.value = Boolean(q.use_pe)
  // 主页"做同款"带入的图：回显到结果区作为参照（不进入历史选中逻辑）
  if (q._preview_url) {
    const seg = String(q._preview_url).split('?')[0].split('/')
    const name = decodeURIComponent(seg.pop() ?? '')
    const stamp = seg.pop() ?? ''
    preview.value = {
      urls: [String(q._preview_url)],
      stamps: [stamp],
      names: [name],
      index: 0,
      prompt: String(q.prompt ?? ''),
      pinned: false,
    }
  }
}

const reuseApplied = ref(false)

function applyReuse() {
  const p = reuse.consume()
  if (!p || p.type !== 'text-to-image') return
  reuseApplied.value = true
  fillParams(p.params)
}

onMounted(() => {
  applyReuse()
  modelStore.refresh()
  loadCategories()
  window.addEventListener('keydown', onPreviewKeydown)
  document.addEventListener('click', onCatDocClick)
})
onUnmounted(() => {
  window.removeEventListener('keydown', onPreviewKeydown)
  document.removeEventListener('click', onCatDocClick)
})

// 历史缩略图点击：上大图 + 按批次匹配任务参数回填
async function onHistorySelect(p: { url: string; stamp: string; image: string; prompt: string; pinned: boolean }) {
  viewingHistory.value = true
  // 生成中任务无成图：仅回填参数，不动当前预览
  if (p.url) {
    preview.value = {
      urls: [p.url],
      stamps: [p.stamp],
      names: [p.image],
      index: 0,
      prompt: p.prompt,
      pinned: p.pinned,
    }
  }
  try {
    const data = await api.tasks(200)
    const t = data.tasks.find(
      (x) => x.id === p.stamp.replace(/^task:/, '') || x.outputs?.some((o) => String(o).includes(p.stamp)),
    )
    if (t?.params) fillParams(t.params)
    else if (p.prompt) prompt.value = p.prompt
  } catch {
    if (p.prompt) prompt.value = p.prompt
  }
}

// 历史图片 → 去放大 / 去编辑（跳转并自动带入该图）
function onHistoryGoto(p: { stamp: string; image: string; action: 'upscale' | 'edit' }) {
  router.push({ path: `/workspace/${p.action}`, query: { src: p.stamp, img: p.image } })}

// 删除历史图片：若删除的是当前预览组，组内还有图则重选第一张，组空则自动跳下一组
function onHistoryDeleted(e: { stamp: string; image: string; remaining: number }) {
  const cur = preview.value
  if (!cur) return
  const curStamp = cur.stamps?.[cur.index]
  if (curStamp !== e.stamp) return
  if (e.remaining > 0) {
    historyRef.value?.selectRun(e.stamp)
  } else {
    navHistory(1)
  }
}

async function generate() {
  if (!prompt.value.trim()) {
    error.value = t('validate.promptRequired')
    return
  }
  let w: number
  let h: number
  if (ratio.value === 'custom') {
    const w0 = Math.round(customW.value || 0)
    const h0 = Math.round(customH.value || 0)
    if (!w0 || !h0) {
      error.value = t('validate.dimRequired')
      return
    }
    // 不阻塞：非 16 倍数 / 超单边上限 → 就地修正为合规值，按修正后尺寸继续生成
    const fw = normalizeDim(w0)
    const fh = normalizeDim(h0)
    w = fw
    h = fh
    if (fw !== w0 || fh !== h0) {
      customW.value = fw
      customH.value = fh
      const fixes: { name: string; from: number; to: number }[] = []
      if (fw !== w0) fixes.push({ name: t('t2i.width'), from: w0, to: fw })
      if (fh !== h0) fixes.push({ name: t('t2i.height'), from: h0, to: fh })
      const extra = w0 > 4096 || h0 > 4096 ? t('t2i.dimExtraMax') : ''
      showDimHint(
        t('t2i.dimAutoSubmit', { detail: dimFixDetail(fixes), extra, w: fw, h: fh }),
        8000,
      )
    }
  } else {
    ;[w, h] = DIMS[ratio.value]
  }
  error.value = ''
  busy.value = true
  try {
    const res = await api.submitTextToImage({
      prompt: prompt.value,
      negative_prompt: negative.value || undefined,
      model: model.value,
      width: w,
      height: h,
      num_inference_steps: steps.value,
      seed: seed.value || null,
      guidance_scale: cfg.value > 0 ? cfg.value : undefined,
      use_pe: isQwenModel.value ? usePe.value : false,
    })
    store.track(res.task_id, 'text-to-image')
    latestTask.value = store.tasks[res.task_id]
    // 回到"最新结果"态：完成后自动回传展示；退出历史浏览
    viewingHistory.value = false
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
        {{ t('t2i.title') }}
        <Badge type="brand" :dot="false">{{ modelStore.models.length }} {{ t('t2i.modelsUnit') }}</Badge>
      </h2>

      <FieldGroup :title="t('t2i.model')">
        <ModelSelector v-model="model" model-id="qwen-image-2.1" />
      </FieldGroup>

      <FieldGroup :title="t('t2i.prompt')">
        <div class="prompt-head">
          <label>{{ t('t2i.desc') }}</label>
          <div class="prompt-actions">
            <button class="icon-btn" :title="t('t2i.tagTitle')" @click="tagOpen = true">🏷</button>
            <button class="icon-btn" :disabled="randomLoading" :title="randomLoading ? t('t2i.randomLoading') : t('t2i.randomTitle')" @click="handleRandom">
              <span v-if="randomLoading" class="spinner-mini" />
              <span v-else>🎲</span>
            </button>
            <PromptOptimizerModal v-model="prompt" :model-id="model" :layout="false" @apply="(val: string) => (prompt = val)" />
          </div>
        </div>
        <textarea v-model="prompt" :rows="4" :placeholder="t('t2i.promptPlaceholder')"></textarea>
        <div v-if="isQwenModel" class="pe-toggle">
          <label class="pe-check">
            <input type="checkbox" v-model="usePe" />
            <span>{{ t('edit.usePe') }}</span>
          </label>
        </div>

        <label>{{ t('t2i.negative') }}</label>
        <input v-model="negative" :placeholder="t('t2i.negativePlaceholder')" />
      </FieldGroup>

      <PromptTagModal v-model="tagOpen" :model-id="model" @apply="(val: string) => (prompt = val)" />

      <FieldGroup :title="t('t2i.ratio')">
        <RatioSelector v-model="ratio" :options="RATIOS" />
        <div class="custom-ratio">
          <input
            v-model.number="customW"
            type="number"
            class="cr-input"
            min="256"
            step="32"
            :placeholder="t('t2i.width')"
            @input="onCustomInput"
            @blur="onBlurDim('w')"
          />
          <span class="cr-x">×</span>
          <input
            v-model.number="customH"
            type="number"
            class="cr-input"
            min="256"
            step="32"
            :placeholder="t('t2i.height')"
            @input="onCustomInput"
            @blur="onBlurDim('h')"
          />
          <span class="tip-wrap">
            <span class="tip-q">?</span>
            <span class="tip-box">{{ t('t2i.ratioTip') }}</span>
          </span>
        </div>
        <div v-if="dimHint" class="dim-hint">{{ dimHint }}</div>
      </FieldGroup>

      <div class="sampling-group">
        <button class="sampling-toggle" type="button" @click="showSampling = !showSampling">
          <span>{{ t('t2i.sampling') }}</span>
          <span class="sampling-chev" :class="{ open: showSampling }">▾</span>
        </button>
        <div v-show="showSampling" class="sampling-body">
          <div class="fields-grid">
            <ParamNumberField v-model="steps" :min="1" :max="40" :label="t('t2i.steps')" />
            <ParamNumberField v-if="showCfg" v-model="cfg" :min="0" :max="20" :step="0.5" :label="t('t2i.cfg')" />
            <div class="seed-wrap">
              <div class="seed-field">
                <label>{{ t('t2i.seed') }}</label>
                <input v-model.number="seed" class="seed-input mono" type="number" :min="0" :max="9999999999" />
              </div>
              <button
                class="seed-random"
                type="button"
                :title="t('t2i.seedTitle')"
                @click="randomSeed"
              >
                🎲
              </button>
            </div>
          </div>
        </div>
      </div>

      <div class="execute">
        <div v-if="error" class="error">{{ error }}</div>
        <button class="btn generate" :disabled="busy" @click="generate">
          {{ busy ? t('t2i.submitting') : t('t2i.generate') }}
        </button>
        <div v-if="store.activeCount > 0" class="queue-hint">{{ t('t2i.queueHint', { count: store.activeCount }) }}</div>
      </div>
    </section>

    <section class="panel card result-panel">
      <h2 class="panel-title">
        {{ t('result.title') }}
        <Badge v-if="latestTask && latestTask.status === 'succeeded'" type="ok">{{ t('result.success') }}</Badge>
        <Badge v-else-if="latestTask && (latestTask.status === 'running' || latestTask.status === 'queued')" type="warn">{{ t('result.running') }}</Badge>
        <Badge v-else type="idle">{{ t('result.idle') }}</Badge>
      </h2>

      <div class="result-split">
        <!-- 上半：大图预览（简单图片展示：处理完自动更新 / 点击历史图预览） -->
        <div class="preview-area">
          <template v-if="previewUrl && !(latestTask && (latestTask.status === 'running' || latestTask.status === 'queued'))">
            <div class="preview-img-wrap">
              <img
                :src="previewUrl"
                :alt="preview?.prompt ?? ''"
                class="preview-img"
                decoding="async"
                @load="onPreviewLoad"
              />
              <span v-if="previewSize" class="size-badge">{{ previewSize }}</span>
              <button class="dl-btn" :title="t('result.download')" @click.stop="downloadImage(previewUrl, `gen_${preview?.stamps?.[preview.index] || Date.now()}.png`)">⬇</button>
              <button
                v-if="hasHistory"
                class="nav-btn nav-prev"
                :title="t('result.prev')"
                @click.stop="navHistory(-1)"
              >‹</button>
              <button
                v-if="hasHistory"
                class="nav-btn nav-next"
                :title="t('result.next')"
                @click.stop="navHistory(1)"
              >›</button>
            </div>
            <div class="preview-meta">
              <span v-if="curHistIndex >= 0" class="preview-count mono">{{ curHistIndex + 1 }}/{{ historyRuns.length }}</span>
              <span class="mono preview-stamp">{{ fmtStampDate(preview?.stamps?.[preview?.index ?? 0]) }}</span>
              <span v-if="previewMeta.length" class="preview-meta-parts">{{ previewMeta.join(' · ') }}</span>
              <span class="cat-select-wrap" @click.stop>
                <button class="cat-select" type="button" @click.stop="catOpen = !catOpen">
                  {{ curCategoryLabel }}
                  <span class="cat-caret" :class="{ up: catOpen }">▾</span>
                </button>
                <div v-if="catOpen" class="cat-menu">
                  <button
                    v-for="c in categoryOptions"
                    :key="c.key"
                    type="button"
                    class="cat-menu-item"
                    :class="{ on: c.key === curCategory }"
                    @click.stop="setPreviewCategory(c.key)"
                  >
                    {{ labelOf(c.key) }}
                  </button>
                </div>
              </span>
              <button
                v-if="preview"
                class="pin-toggle"
                :class="{ on: preview.pinned }"
                :disabled="pinBusy"
                :title="preview.pinned ? t('result.pinOff') : t('result.pinOn')"
                @click.stop="togglePreviewPin"
              >
                {{ preview.pinned ? t('result.pinned') : t('result.pin') }}
              </button>
            </div>
            <p v-if="preview?.prompt || prompt" class="preview-prompt" :title="preview?.prompt || prompt">
              {{ preview?.prompt || prompt }}
            </p>
          </template>
          <template v-else-if="latestTask && (latestTask.status === 'running' || latestTask.status === 'queued')">
            <div v-if="latestTask.progress?.preview_url" class="preview-live">
              <img :src="latestTask.progress.preview_url" :alt="t('result.previewAlt')" />
              <div class="preview-live-meta">
                <span class="live-dot"></span>
                <span>{{ t('result.sampling', { step: latestTask.progress.step, total: latestTask.progress.total, percent: latestTask.progress.percent }) }}</span>
              </div>
            </div>
            <div v-else class="preview-placeholder">
              {{ latestTask.status === 'queued' ? t('result.queued') : t('result.generating') }}
            </div>
          </template>
          <div v-else class="preview-placeholder">{{ t('result.placeholder') }}</div>
        </div>

        <!-- 下半：图片历史 -->
        <div class="history-area">
          <HistoryGallery
            ref="historyRef"
            type="text-to-image"
            @select="onHistorySelect"
            @goto="onHistoryGoto"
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
.fields-grid {
  display: grid;
  grid-template-columns: 1fr;
  gap: 8px;
}
.seed-wrap {
  display: flex;
  align-items: flex-end;
  gap: 8px;
}
.seed-field {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.seed-field label {
  font-size: 12px;
  color: var(--text-faint);
}
.seed-input {
  width: 100%;
  height: 34px;
  padding: 0 8px;
  box-sizing: border-box;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--bg-elev);
  color: var(--text);
}
.seed-input:focus {
  outline: none;
  border-color: var(--primary);
}
.seed-random {
  width: 34px;
  height: 34px;
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--bg-elev);
  font-size: 16px;
  line-height: 1;
  cursor: pointer;
  transition: background 0.15s ease, transform 0.1s ease;
}
.seed-random:hover {
  background: var(--panel);
  border-color: var(--primary);
}
.seed-random:active {
  transform: scale(0.92);
}
.sampling-group {
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--bg-elev);
  overflow: hidden;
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
.prompt-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.prompt-head label {
  margin-bottom: 0;
}
.prompt-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.dense-row {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin: 6px 0 10px;
  font-size: 12px;
  color: var(--text-dim);
  cursor: pointer;
  user-select: none;
}
.dense-row input {
  width: 14px;
  height: 14px;
  accent-color: var(--primary);
  cursor: pointer;
}
.dense-row:has(input:checked) span {
  color: var(--primary);
  font-weight: 600;
}
.ideo-hint {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin: 6px 0 10px;
  padding: 6px 10px;
  font-size: 12px;
  color: var(--text-dim);
  background: rgba(91, 124, 250, 0.1);
  border: 1px solid rgba(91, 124, 250, 0.3);
  border-radius: 8px;
}
.link-btn {
  flex: 0 0 auto;
  padding: 3px 10px;
  font-size: 12px;
  color: var(--primary);
  background: transparent;
  border: 1px solid var(--primary);
  border-radius: 6px;
  cursor: pointer;
}
.link-btn:hover {
  background: rgba(91, 124, 250, 0.15);
}
.icon-btn {
  width: 26px;
  height: 26px;
  border-radius: 999px;
  border: 1px solid var(--border-strong);
  background: var(--bg-elev);
  color: var(--text-dim);
  font-size: 14px;
  line-height: 1;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: all 0.15s;
}
.icon-btn:hover {
  border-color: var(--primary);
  background: var(--primary-soft);
  color: var(--primary);
}
.icon-btn:disabled {
  opacity: 0.5;
  cursor: wait;
}
.spinner-mini {
  width: 12px;
  height: 12px;
  border: 2px solid var(--border-strong);
  border-top-color: var(--primary);
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}
@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
.cat-btns {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  max-height: calc(2 * 30px + 6px); /* 最多两行，超出滚动 */
  overflow-y: auto;
}
.cat-btn {
  padding: 4px 12px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--bg-elev);
  color: var(--text-dim);
  font-size: 12px;
  cursor: pointer;
  transition: all 0.15s;
}
.cat-btn:hover {
  border-color: var(--primary);
  color: var(--text);
}
.custom-ratio {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
}
.cr-input {
  width: 76px;
  height: 30px;
  padding: 0 8px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--bg-elev);
  color: var(--text);
  font-size: 12px;
  box-sizing: border-box;
  -moz-appearance: textfield;
  appearance: textfield;
}
.cr-input::-webkit-outer-spin-button,
.cr-input::-webkit-inner-spin-button {
  -webkit-appearance: none;
  margin: 0;
}
.cr-input:focus {
  outline: none;
  border-color: var(--primary);
}
.dim-hint {
  margin-top: 6px;
  font-size: 11.5px;
  color: var(--warn);
  line-height: 1.5;
}
.cr-x {
  color: var(--text-faint);
  font-size: 13px;
}
.tip-wrap {
  position: relative;
  display: inline-flex;
  margin-left: 2px;
}
.tip-q {
  width: 17px;
  height: 17px;
  border-radius: 50%;
  border: 1px solid var(--border-strong);
  background: var(--bg-elev);
  color: var(--text-dim);
  font-size: 11px;
  line-height: 15px;
  text-align: center;
  cursor: help;
  display: inline-block;
}
.tip-box {
  position: absolute;
  bottom: calc(100% + 8px);
  left: 50%;
  transform: translateX(-50%);
  width: 240px;
  padding: 8px 10px;
  border-radius: 8px;
  background: rgba(15, 20, 25, 0.92);
  color: #fff;
  font-size: 11.5px;
  line-height: 1.5;
  text-align: left;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.3);
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.15s;
  z-index: 30;
  white-space: normal;
}
.tip-wrap:hover .tip-box,
.tip-wrap:focus-within .tip-box {
  opacity: 1;
}
.cat-btn.on {
  background: var(--gradient-brand);
  border-color: transparent;
  color: #fff;
  box-shadow: 0 2px 8px rgba(99, 102, 241, 0.35);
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
  min-height: 80px;
}
.generate {
  margin-top: 4px;
}
.error {
  color: var(--danger);
  font-size: 12px;
}
.queue-hint {
  font-size: 11px;
  color: var(--warn);
}

/* ===== 结果区：左右两列，结果:历史 = 3:1 ===== */
.result-panel {
  min-width: 0;
}
.result-split {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(240px, 1fr);
  gap: 14px;
  /* 占满 ws-main 剩余高度（顶部导航+子tab+padding） */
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
.preview-img-wrap {
  flex: 1;
  min-height: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  position: relative;
}
.size-badge {
  position: absolute;
  top: 8px;
  left: 8px;
  padding: 2px 8px;
  border-radius: 999px;
  background: rgba(15, 20, 25, 0.75);
  font-size: 11px;
  color: #fff;
  font-family: var(--font-mono, monospace);
  z-index: 2;
}
.dl-btn {
  position: absolute;
  right: 8px;
  bottom: 8px;
  z-index: 2;
  width: 28px;
  height: 28px;
  border-radius: 8px;
  border: none;
  background: rgba(15, 20, 25, 0.75);
  color: #fff;
  font-size: 14px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: background 0.15s, transform 0.1s;
}
.dl-btn:hover {
  background: var(--primary);
  transform: scale(1.08);
}
.nav-btn {
  position: absolute;
  top: 50%;
  transform: translateY(-50%);
  z-index: 2;
  width: 34px;
  height: 34px;
  border-radius: 50%;
  border: none;
  background: rgba(15, 20, 25, 0.55);
  color: #fff;
  font-size: 22px;
  line-height: 1;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: background 0.15s, transform 0.1s;
  padding-bottom: 3px;
}
.nav-btn:hover {
  background: var(--primary);
  transform: translateY(-50%) scale(1.08);
}
.nav-prev {
  left: 10px;
}
.nav-next {
  right: 10px;
}
.preview-count {
  padding: 1px 7px;
  border-radius: 999px;
  background: rgba(59, 130, 246, 0.14);
  border: 1px solid rgba(59, 130, 246, 0.35);
  color: var(--primary);
  font-weight: 600;
}
.pin-toggle {
  height: 22px;
  padding: 0 9px;
  border-radius: 6px;
  border: 1px solid var(--border-strong);
  background: transparent;
  color: var(--text-dim);
  font-size: 11px;
  cursor: pointer;
  transition: background 0.15s, border-color 0.15s;
}
.pin-toggle:hover {
  border-color: #f59e0b;
  color: #f59e0b;
  background: rgba(245, 158, 11, 0.08);
}
.pin-toggle.on {
  border-color: rgba(245, 158, 11, 0.5);
  background: rgba(245, 158, 11, 0.12);
  color: #d97706;
  font-weight: 600;
}
.pin-toggle:disabled {
  opacity: 0.6;
  cursor: default;
}
.cat-select-wrap {
  position: relative;
  display: inline-flex;
}
.cat-select {
  height: 22px;
  padding: 0 9px;
  border-radius: 6px;
  border: 1px solid var(--border-strong);
  background: transparent;
  color: var(--text-dim);
  font-size: 11px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  transition: background 0.15s, border-color 0.15s;
}
.cat-select:hover {
  border-color: var(--primary);
  color: var(--text);
  background: rgba(59, 130, 246, 0.06);
}
.cat-caret {
  font-size: 9px;
  transition: transform 0.15s;
}
.cat-caret.up {
  transform: rotate(180deg);
}
.cat-menu {
  position: absolute;
  bottom: calc(100% + 6px);
  left: 0;
  min-width: 150px;
  max-height: 280px;
  overflow-y: auto;
  background: var(--bg-elev);
  border: 1px solid var(--border);
  border-radius: 10px;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
  padding: 5px;
  z-index: 50;
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 2px;
}
.cat-menu-item {
  padding: 6px 8px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--text-dim);
  font-size: 11.5px;
  text-align: left;
  cursor: pointer;
  transition: background 0.12s, color 0.12s;
}
.cat-menu-item:hover {
  background: rgba(59, 130, 246, 0.1);
  color: var(--text);
}
.cat-menu-item.on {
  background: rgba(59, 130, 246, 0.14);
  color: var(--primary);
  font-weight: 600;
}
.preview-img {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
  border-radius: 8px;
  box-shadow: 0 6px 24px rgba(0, 0, 0, 0.35);
}
.preview-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 11px;
  color: var(--text-dim);
  flex-shrink: 0;
}
.preview-meta-parts {
  color: var(--text-dim);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.preview-note {
  color: var(--warn);
  border: 1px solid rgba(245, 158, 11, 0.4);
  border-radius: 4px;
  padding: 1px 6px;
}
.preview-prompt {
  margin: 0;
  font-size: 12px;
  color: var(--text-dim);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex-shrink: 0;
}
.preview-placeholder {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--text-faint);
  font-size: 13px;
  text-align: center;
}
.preview-live {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
}
.preview-live img {
  max-width: 100%;
  max-height: calc(100% - 34px);
  object-fit: contain;
  border-radius: 8px;
  box-shadow: 0 2px 10px rgba(0, 0, 0, 0.18);
}
.preview-live-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--text-dim);
}
.live-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--danger);
  animation: live-pulse 1.2s ease-in-out infinite;
}
@keyframes live-pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.35; }
}
.history-area {
  min-height: 0;
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 12px;
  background: rgba(255, 255, 255, 0.02);
  overflow: hidden;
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
  .result-split {
    grid-template-columns: 1fr;
    height: auto;
    min-height: 0;
  }
  .preview-area {
    min-height: 280px;
  }
}
.pe-toggle {
  margin-top: 6px;
}
.pe-check {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12.5px;
  color: var(--text-dim);
  cursor: pointer;
}
.pe-check input {
  accent-color: var(--gradient-brand);
}
</style>
