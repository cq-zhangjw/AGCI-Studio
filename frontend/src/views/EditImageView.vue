<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api, assetUrl } from '@/api/client'
import { useTaskStore } from '@/stores/task'
import { useReuseStore } from '@/stores/reuse'
import type { OutputRun } from '@/types'
import ParamNumberField from '@/components/ParamNumberField.vue'
import BeforeAfterSlider from '@/components/BeforeAfterSlider.vue'
import HistoryGallery from '@/components/HistoryGallery.vue'
import FileDropUpload from '@/components/FileDropUpload.vue'
import ModelSelector from '@/components/ModelSelector.vue'
import PromptOptimizerModal from '@/components/PromptOptimizerModal.vue'
import FieldGroup from '@/components/FieldGroup.vue'
import Badge from '@/components/Badge.vue'
import { useI18n } from '@/i18n'

const { t } = useI18n()

const store = useTaskStore()
const route = useRoute()

// ---- 功能选择：单图编辑 / 多图融合 / 姿势迁移（默认单图） ----
const mode = ref<'single' | 'fusion' | 'pose'>('single')

// 服务端引用模式（历史跳转带入）：src_stamp/src_image 替代上传
const srcMode = ref(false)
const srcStamp = ref('')
const srcImage = ref('')

const prompt = ref('')
const imageFile = ref<File | null>(null)
const fusionFiles = ref<(File | null)[]>(Array(6).fill(null))
// 融合历史素材还原（服务端引用模式）：九宫格显示历史素材 URL，提交时用 src_stamp + src_images 引用
const fusionSrcMode = ref(false)
const fusionSrcUrls = ref<string[]>(Array(6).fill(''))

// ---- 姿势迁移（pose 模式） ----
// 人物主体图复用上方 imageFile / srcMode / srcStamp / srcImage；姿势参考图单独维护
const poseFile = ref<File | null>(null)
const poseRefName = ref('') // 姿势库选图文件名
const poseSrcMode = ref(false) // 历史引用模式：poseSrcUrl 为服务端素材 URL
const poseSrcUrl = ref('')
const usePe = ref(false) // PE-I2I 提示词优化开关
const POSE_DEFAULT_PROMPT = '<image1>是人物主体照片，<image2>是姿势参考图。请把<image1>的人物姿势改成 <image2>的姿势。'

// 姿势库弹层：分组筛选 + 分批懒加载
const posePickerOpen = ref(false)
const poses = ref<Array<{ name: string; group: string; thumb_url: string }>>([])
const poseGroupFilter = ref('all')
const POSE_PAGE = 24
const poseVisibleCount = ref(POSE_PAGE)
const poseLoaded = ref(false)
const poseObserver = ref<IntersectionObserver | null>(null)
const poseSentinelRef = ref<HTMLElement | null>(null)
const posePickerGridRef = ref<HTMLElement | null>(null)
const POSE_GROUP_OPTIONS = ['all', 'full_sexy', 'full_single', 'pair60', 'upper80v2']
const model = ref('qwen-image-2.1')
// PE 提示词增强仅对 qwen-image 系列生效
const isQwenModel = computed(() => model.value.startsWith('qwen-image'))
const steps = ref(24)
const seed = ref(0) // 0 = 随机
// 输出尺寸：false=跟随原图（默认，兼容旧行为）；true=自定义宽高
const sizeCustom = ref(false)
const outRatio = ref('16:9')
const outW = ref(1536)
const outH = ref(864)
const OUT_DIMS: Record<string, [number, number]> = {
  '1:1': [1024, 1024],
  '2:3': [1024, 1536],
  '3:4': [896, 1216],
  '16:9': [1536, 864],
  '9:16': [864, 1536],
}
const OUT_RATIOS = ['1:1', '2:3', '3:4', '16:9', '9:16']
function pickOutRatio(r: string) {
  outRatio.value = r
  const d = OUT_DIMS[r]
  if (d) {
    outW.value = d[0]
    outH.value = d[1]
  }
  sizeCustom.value = true
}
function onOutDimInput() {
  outRatio.value = 'custom'
  sizeCustom.value = true
}
function normalizeOut(v: number): number {
  if (!Number.isFinite(v) || v <= 0) return 1024
  return Math.min(4096, Math.max(64, Math.round(v / 16) * 16))
}
const showSampling = ref(false)
const busy = ref(false)
const error = ref('')
const originalUrl = ref('')
const resultUrl = ref('')
// 选中"生成中"历史任务：素材区还原输入图，结果区显示进行中占位
const viewingRunning = ref(false)

const latestTask = ref<any>(null)

// 编辑可用模型（后端白名单：Qwen 系列 + FLUX.2/FLUX.3 Klein 参考图编辑 + LongCat-Image-Edit）
const QWEN_EDIT_MODELS = [
  { value: 'qwen-image-2.1', name: 'Qwen-Image-2.1' },
  { value: 'qwen-image-2.1-turbo', name: 'Qwen-Image-2.1 Turbo' },
  { value: 'qwen-image-2.1-8step', name: 'Qwen-Image-2.1 8step' },
]
const EDIT_MODELS = [
  ...QWEN_EDIT_MODELS,
  { value: 'flux-2-klein-9b', name: 'FLUX.2 Klein 9B' },
  { value: 'flux-3-klein', name: 'FLUX.3 Klein' },
  { value: 'longcat-image-edit', name: 'LongCat-Image-Edit' },
]

// 姿势迁移（双图：人物主体 + 姿势参考）仅放开 Qwen-Image 系列；其余模式保留全部可编辑模型
const modelOptions = computed(() => (mode.value === 'pose' ? QWEN_EDIT_MODELS : EDIT_MODELS))

// 各模型默认步数（Qwen 标准版 24；Turbo/8step 蒸馏 8 步；FLUX.2 蒸馏 4 步；FLUX.3 Klein 16 步；LongCat Edit 28 步）
const EDIT_STEP_DEFAULT: Record<string, number> = {
  'qwen-image-2.1': 24,
  'qwen-image-2.1-turbo': 8,
  'qwen-image-2.1-8step': 8,
  'flux-2-klein-9b': 4,
  'flux-3-klein': 16,
  'longcat-image-edit': 28,
}
watch(model, (m) => {
  steps.value = EDIT_STEP_DEFAULT[m] ?? 24
})

function onImage(f: File) {
  imageFile.value = f
  srcMode.value = false
  srcStamp.value = ''
  srcImage.value = ''
  originalUrl.value = URL.createObjectURL(f)
  resultUrl.value = ''
  histBefore.value = ''
  // 上传原图：预览结果区显示原图，滑块拉到最右侧
  nextTick(() => sliderRef.value?.setPos(100))
}

function onFusionFile(i: number, f: File) {
  fusionFiles.value[i] = f
  // 用户重新上传素材 → 退出历史引用模式
  fusionSrcMode.value = false
  fusionSrcUrls.value = []
}

function removeFusion(i: number) {
  fusionFiles.value[i] = null
  fusionSrcUrls.value[i] = ''
}

// 九宫格预览：历史引用素材 URL 优先；否则本地上传文件
function fusionSlotUrl(i: number): string {
  if (fusionSrcUrls.value[i]) return fusionSrcUrls.value[i]
  const f = fusionFiles.value[i]
  return f ? URL.createObjectURL(f) : ''
}

function fusionUrlOf(f: File): string {
  return URL.createObjectURL(f)
}

// 多图融合时素材预览集合（本地文件；历史引用模式用 fusionSrcUrls）
const fusionUploaded = computed(() => fusionFiles.value.filter((x) => x) as File[])
// 素材计数（结果区）：历史引用 → 引用素材数；否则本地上传数
const fusionCount = computed(() => {
  if (fusionSrcMode.value && fusionSrcUrls.value.some(Boolean)) {
    return fusionSrcUrls.value.filter(Boolean).length
  }
  return fusionUploaded.value.length
})

// 提交成功后自动对比展示（用户正在浏览历史时不打断，避免重置为最新结果）
const viewingHistory = ref(false)
const curStamp = ref('')
watch(
  () => store.lastResult,
  (r) => {
    if (r?.outputs?.length && store.lastResult?.taskId === latestTask.value?.id && !viewingHistory.value) {
      resultUrl.value = assetUrl(r.outputs[0])
      viewingRunning.value = false
      // 生图结束：滑块回到正中间
      nextTick(() => sliderRef.value?.setPos(50))
    }
  },
)

// 对比区左栏 URL：单图=原图，融合=首张素材；历史回显优先用历史原图
const histBefore = ref('')

// 同路由 query 变化（编辑历史内点 ✂）不会重新挂载，用 watch immediate 兜底
// 由外部跳转带入（文生图历史 → 去编辑）：设置引用模式并跳过"自动选中最新历史"，
// 避免历史加载后 onSelect 把带入的图覆盖掉
// 注意：必须放在 originalUrl/resultUrl/histBefore 声明之后（TDZ 会导致赋值中断）
const jumpedFromQuery = ref(false)
watch(
  () => route.query,
  () => {
    const s = String(route.query.src ?? '')
    const img = String(route.query.img ?? '')
    if (s && img) {
      jumpedFromQuery.value = true
      srcMode.value = true
      srcStamp.value = s
      srcImage.value = img
      originalUrl.value = assetUrl(`/api/outputs/${s}/${img}`)
      // 清空残留结果，避免误显示上一次任务的对比图
      resultUrl.value = ''
      histBefore.value = ''
      // 带入原图：预览结果区显示原图，滑块拉到最右侧
      nextTick(() => sliderRef.value?.setPos(100))
    } else {
      jumpedFromQuery.value = false
    }
  },
  { immediate: true },
)

const reuse = useReuseStore()
// 主页"做同款"带入：复用路由 query 带入的同一链路（stamp+img → 素材原图 + 跳过历史覆盖）
function applyReuse() {
  const p = reuse.consume()
  if (!p || p.type !== 'edit') return
  const q = (p.params ?? {}) as Record<string, any>
  if (q.model) model.value = String(q.model)
  if (q.num_inference_steps) steps.value = Number(q.num_inference_steps)
  if (q.seed) seed.value = Number(q.seed)
  if (q.prompt) prompt.value = String(q.prompt)
  // 主页带过来的是产物直链（/api/outputs/<stamp>/<img>?t=...）
  const src = String(q._preview_url ?? '')
  if (src) {
    const seg = src.split('?')[0].split('/')
    const img = decodeURIComponent(seg.pop() ?? '')
    const s = seg.pop() ?? ''
    if (s && img) {
      jumpedFromQuery.value = true
      srcMode.value = true
      srcStamp.value = s
      srcImage.value = img
      originalUrl.value = src
      resultUrl.value = ''
      histBefore.value = ''
      nextTick(() => sliderRef.value?.setPos(100))
    }
  }
}

const compareLeft = computed(() => {
  if (histBefore.value) return histBefore.value
  if (mode.value === 'fusion') {
    const f = fusionUploaded.value[0]
    return f ? URL.createObjectURL(f) : ''
  }
  return originalUrl.value
})

// ---- 历史导航：‹ › + 键盘 ←/→，默认显示第一组（最新） ----
const galleryRef = ref<InstanceType<typeof HistoryGallery> | null>(null)
const sliderRef = ref<InstanceType<typeof BeforeAfterSlider> | null>(null)

// ---- 预览图点击放大（lightbox） ----
const lightboxUrl = ref('')
function openLightbox(url: string) {
  if (url) lightboxUrl.value = url
}
function closeLightbox() {
  lightboxUrl.value = ''
}
const histRuns = ref<OutputRun[]>([])
const curHistIndex = ref(-1)
const historyInitDone = ref(false)

// 多图融合历史：任务 payload 含 _image_paths（多图）；单图编辑无 → 用于隔离两侧历史
// 历史条目所属模式：pose（payload.mode=pose）/ fusion（多图 _image_paths）/ single
function runMode(r: OutputRun | null | undefined): 'pose' | 'fusion' | 'single' {
  const p = ((r?.params ?? {}) as Record<string, unknown>)
  if (p.mode === 'pose') return 'pose'
  const paths = p._image_paths
  return Array.isArray(paths) && paths.length > 0 ? 'fusion' : 'single'
}
// 当前模式可见的历史（单图 / 多图融合 / 姿势迁移互相隔离）
const modeRuns = computed(() => histRuns.value.filter((r) => runMode(r) === mode.value))
// 传给 HistoryGallery 的过滤：已完成记录按模式隔离；进行中占位任务始终显示
const galleryFilter = computed(() => (r: OutputRun) =>
  r.stamp.startsWith('task:') || runMode(r) === mode.value,
)
// 切换模式 → 浏览对应模式历史；清空跨模式残留（结果/历史原图/已选素材），避免上一模式图片带到下一模式
watch(mode, () => {
  viewingHistory.value = true
  viewingRunning.value = false
  curStamp.value = ''
  resultUrl.value = ''
  histBefore.value = ''
  clearSourceMedia()
  // 姿势迁移仅放开 Qwen-Image 系列；进入该模式时若当前模型不在千问子集，回落标准版
  if (mode.value === 'pose' && !QWEN_EDIT_MODELS.some((m) => m.value === model.value)) {
    model.value = 'qwen-image-2.1'
  }
  // 切换模式不自动回填历史首条，保持空表单；用户点选历史后再回填
  curHistIndex.value = -1
})

// 批次号 → YYYY/MM/DD hh:mm:ss（stamp 即本地生成时刻，直接格式化避免时区偏差）
function fmtStampDate(stamp: string | undefined): string {
  if (!stamp) return ''
  const m = stamp.match(/^(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})$/)
  if (!m) return stamp
  return `${m[1]}/${m[2]}/${m[3]} ${m[4]}:${m[5]}:${m[6]}`
}

// 当前预览条目的信息（历史选中优先，否则最新任务）
const currentRun = computed<OutputRun | null>(() => {
  if (curHistIndex.value >= 0 && curHistIndex.value < modeRuns.value.length) {
    return modeRuns.value[curHistIndex.value]
  }
  return null
})
const currentModel = computed(() => {
  const r = currentRun.value
  if (r?.params?.model) return String(r.params.model).replace(/^.*[\\/]/, '').slice(0, 26)
  const t = latestTask.value as any
  return t?.model ? String(t.model).replace(/^.*[\\/]/, '').slice(0, 26) : ''
})
const currentStamp = computed(() => {
  const r = currentRun.value
  return fmtStampDate(r?.stamp) || (latestTask.value as any)?.stamp || ''
})
const currentPrompt = computed(() => {
  const r = currentRun.value
  if (r?.prompt) return r.prompt
  return prompt.value
})

function onHistoryLoaded(runs: OutputRun[]) {
  histRuns.value = runs.filter((r) => !r.stamp.startsWith('task:'))
  // 首次历史回调：只记录、不回填首条，保留表单自带默认提示词
  if (!historyInitDone.value) {
    historyInitDone.value = true
    return
  }
  // 外部跳转带入的图优先展示，不自动选中最新历史（避免覆盖带入图）
  if (jumpedFromQuery.value) return
  if (!modeRuns.value.length) return
  // 用户正在浏览历史：按 stamp 保持当前选择（新批次插入顶部时 index 会漂移）
  if (viewingHistory.value && curStamp.value) {
    const idx = modeRuns.value.findIndex((r) => r.stamp === curStamp.value)
    if (idx >= 0) {
      curHistIndex.value = idx
      return
    }
    // 当前记录已被删除 → 回退选最新
  }
  if (curHistIndex.value < 0 || curHistIndex.value >= modeRuns.value.length) {
    curHistIndex.value = 0
    const r = modeRuns.value[0]
    curStamp.value = r.stamp
    galleryRef.value?.selectRun(r.stamp, r.images[0])
  }
}

function navHistory(dir: 1 | -1) {
  const n = modeRuns.value.length
  if (!n) return
  viewingHistory.value = true
  const start = (curHistIndex.value < 0 ? 0 : curHistIndex.value) + dir
  // 跳过已被删空的组（删除图片后 images 可能为 0）
  for (let k = 0; k < n; k++) {
    const i = (((start + k * dir) % n) + n) % n
    const r = modeRuns.value[i]
    if (r.images.length > 0) {
      curHistIndex.value = i
      curStamp.value = r.stamp
      galleryRef.value?.selectRun(r.stamp, r.images[0])
      return
    }
  }
}

// 删除历史图片：若删除的是当前预览组，组内还有图则重选第一张，组空则自动跳下一组
function onHistoryDeleted(e: { stamp: string; image: string; remaining: number }) {
  if (curStamp.value !== e.stamp) return
  if (e.remaining > 0) {
    galleryRef.value?.selectRun(e.stamp)
  } else {
    navHistory(1)
  }
}

// ---- 姿势库：分组筛选 + 分批懒加载 ----
const filteredPoses = computed(() => poses.value)
const visiblePoses = computed(() => filteredPoses.value.slice(0, poseVisibleCount.value))

async function loadPoses() {
  const group = poseGroupFilter.value === 'all' ? undefined : poseGroupFilter.value
  const res = await api.listPoses(group)
  poses.value = res.poses
  poseVisibleCount.value = POSE_PAGE
  poseLoaded.value = true
}

function observePoseSentinel() {
  poseObserver.value?.disconnect()
  const sentinel = poseSentinelRef.value
  if (!sentinel) return
  poseObserver.value = new IntersectionObserver(
    (entries) => {
      if (!entries[0].isIntersecting) return
      loadMorePoses()
    },
    { root: posePickerGridRef.value ?? null, rootMargin: '240px' },
  )
  poseObserver.value.observe(sentinel)
}

function loadMorePoses() {
  if (poseVisibleCount.value >= filteredPoses.value.length) return
  poseVisibleCount.value = Math.min(poseVisibleCount.value + POSE_PAGE, filteredPoses.value.length)
}

function onPoseGridScroll(e: Event) {
  const el = e.target as HTMLElement | null
  if (!el) return
  if (el.scrollTop + el.clientHeight >= el.scrollHeight - 200) loadMorePoses()
}

function setMode(m: 'single' | 'fusion' | 'pose') {
  mode.value = m
  if (m === 'pose') {
    if (!prompt.value.trim()) prompt.value = POSE_DEFAULT_PROMPT
    usePe.value = true
  } else {
    usePe.value = false
  }
}

async function openPosePicker() {
  posePickerOpen.value = true
  if (!poseLoaded.value) await loadPoses()
  await nextTick()
  observePoseSentinel()
}

async function onPoseGroupChange() {
  await loadPoses()
  await nextTick()
  observePoseSentinel()
}

function onPoseFile(f: File) {
  poseFile.value = f
  poseRefName.value = ''
  poseSrcMode.value = false
  poseSrcUrl.value = URL.createObjectURL(f)
}

function pickPose(name: string, url: string) {
  poseRefName.value = name
  poseFile.value = null
  poseSrcMode.value = true
  poseSrcUrl.value = url
  posePickerOpen.value = false
}

function clearPose() {
  poseFile.value = null
  poseRefName.value = ''
  poseSrcMode.value = false
  poseSrcUrl.value = ''
}

// 切换模式时清空全部跨模式素材：单图主体 / 融合九宫格 / 姿势参考，避免上一模式选中的图片残留到下一模式
function clearSourceMedia() {
  imageFile.value = null
  srcMode.value = false
  srcStamp.value = ''
  srcImage.value = ''
  originalUrl.value = ''
  fusionFiles.value = Array(6).fill(null)
  fusionSrcMode.value = false
  fusionSrcUrls.value = Array(6).fill('')
  clearPose()
}

function onSelect(p: { url: string; stamp: string; image: string; prompt: string; source?: string; sources?: string[]; params?: Record<string, unknown> | null }) {
  const ph = p.stamp.startsWith('task:')
  viewingRunning.value = false
  // 生成中任务：还原输入素材到素材区，结果区显示"进行中"（无成图）
  if (ph) {
    const pr = (p.params ?? {}) as Record<string, unknown>
    const toRel = (abs: unknown) => {
      const s = String(abs ?? '')
      const m = s.match(/outputs[/\\]([^/\\]+)[/\\]([^/\\]+)$/)
      return m ? `${m[1]}/${m[2]}` : ''
    }
    const paths = pr._image_paths as unknown[] | undefined
    const singlePath = pr._image_path as unknown
    if (mode.value === 'fusion' && Array.isArray(paths) && paths.length) {
      // 多图融合素材还原（服务端引用模式，提交时用 src_stamp + src_images）
      const rels = paths.map(toRel).filter(Boolean)
      fusionSrcMode.value = true
      fusionSrcUrls.value = Array(6).fill('')
      srcStamp.value = rels[0]?.split('/')[0] ?? ''
      rels.forEach((rel, si) => {
        if (si < 6) fusionSrcUrls.value[si] = assetUrl(`/api/outputs/${rel}`)
      })
    } else if (mode.value === 'single' && singlePath) {
      // 单图编辑素材还原
      const rel = toRel(singlePath)
      if (rel) {
        srcMode.value = true
        srcStamp.value = rel.split('/')[0]
        srcImage.value = rel.split('/')[1]
        originalUrl.value = assetUrl(`/api/outputs/${rel}`)
      }
    }
    resultUrl.value = ''
    histBefore.value = ''
    viewingRunning.value = true
  }
  // 历史条目与当前模式不匹配 → 自动切换对应模式（生成中占位任务不切换）
  if (!ph) {
    const want = runMode(histRuns.value.find((r) => r.stamp === p.stamp))
    if (mode.value !== want) mode.value = want
  }
  // 生成中任务无成图：不动预览，仅回填参数
  if (p.url) {
    resultUrl.value = p.url
    histBefore.value = p.source ? assetUrl(`/api/outputs/${p.stamp}/${p.source}`) : ''
  }
  viewingHistory.value = true
  // 同步当前条目索引（供预览信息行显示该条目的时间/模型/指令）
  const idx = modeRuns.value.findIndex((r) => r.stamp === p.stamp)
  if (idx >= 0) {
    curHistIndex.value = idx
    curStamp.value = p.stamp
  }
  // 融合历史：素材还原到九宫格（服务端引用模式，提交时用 src_stamp + src_images）
  if (mode.value === 'fusion' && !ph) {
    if (p.sources?.length) {
      fusionSrcMode.value = true
      srcStamp.value = p.stamp
      fusionSrcUrls.value = Array(6).fill('')
      p.sources.forEach((s, si) => {
        if (si < 6) fusionSrcUrls.value[si] = assetUrl(`/api/outputs/${p.stamp}/${s}`)
      })
    } else {
      fusionSrcMode.value = false
      fusionSrcUrls.value = []
    }
  }
  // 姿势迁移历史：sources 第一张=人物主体，第二张=姿势参考（服务端引用模式）
  if (mode.value === 'pose' && !ph) {
    if (p.sources?.length) {
      srcMode.value = true
      srcStamp.value = p.stamp
      srcImage.value = p.sources[0]
      originalUrl.value = assetUrl(`/api/outputs/${p.stamp}/${p.sources[0]}`)
      poseSrcMode.value = true
      poseFile.value = null
      poseRefName.value = ''
      poseSrcUrl.value = p.sources[1] ? assetUrl(`/api/outputs/${p.stamp}/${p.sources[1]}`) : ''
    }
  }
  // 历史选中即进入服务端引用模式：提交时用 src_stamp/src_image 作为原图源。
  // 底图必须与左侧预览一致：优先用原图 source；仅当历史无原图（文生图派生编辑）时回退结果图 image。
  if (p.stamp && mode.value === 'single') {
    const base = p.source || p.image
    if (base) {
      srcMode.value = true
      srcStamp.value = p.stamp
      srcImage.value = base
    }
  }
  const pr = (p.params ?? {}) as Record<string, unknown>
  const t = typeof pr.prompt === 'string' && pr.prompt ? pr.prompt : p.prompt
  if (t) prompt.value = t
  if (pr.model) model.value = String(pr.model)
  usePe.value = pr.use_pe === true
  if (pr.num_inference_steps != null) steps.value = Number(pr.num_inference_steps)
  if (pr.seed != null && pr.seed !== '') seed.value = Number(pr.seed)
  // 输出尺寸回填：历史任务带 width/height → 恢复自定义模式
  if (pr.width != null && pr.height != null) {
    const w = Number(pr.width)
    const h = Number(pr.height)
    if (Number.isFinite(w) && Number.isFinite(h) && w > 0 && h > 0) {
      sizeCustom.value = true
      outW.value = w
      outH.value = h
      const hit = OUT_RATIOS.find((r) => {
        const d = OUT_DIMS[r]
        return d && d[0] === w && d[1] === h
      })
      outRatio.value = hit ?? 'custom'
    }
  } else {
    sizeCustom.value = false
    outRatio.value = '16:9'
  }
  // 原图预览回显（单图上传区）
  if (histBefore.value) originalUrl.value = histBefore.value
}

function onKeydown(e: KeyboardEvent) {
  const el = e.target as HTMLElement | null
  if (el && (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.isContentEditable)) return
  if (e.key === 'ArrowLeft') navHistory(-1)
  else if (e.key === 'ArrowRight') navHistory(1)
}
onMounted(() => {
  applyReuse()
  window.addEventListener('keydown', onKeydown)
  // 组件挂载兜底：query 带入的原图，滑块拉到最右侧（immediate watch 可能早于挂载）
  if (jumpedFromQuery.value) nextTick(() => sliderRef.value?.setPos(100))
})
onUnmounted(() => {
  window.removeEventListener('keydown', onKeydown)
  poseObserver.value?.disconnect()
})

async function submit() {
  if (mode.value === 'single') {
    if (!imageFile.value && !(srcMode.value && srcStamp.value && srcImage.value)) {
      error.value = t('edit.requireOriginal')
      return
    }
  } else if (mode.value === 'pose') {
    if (!imageFile.value && !(srcMode.value && srcStamp.value && srcImage.value)) {
      error.value = t('edit.requirePerson')
      return
    }
    if (!poseRefName.value && !poseFile.value) {
      error.value = t('edit.requirePose')
      return
    }
  } else {
    const hasSrc = fusionSrcMode.value && fusionSrcUrls.value.some(Boolean)
    if (!hasSrc && !fusionFiles.value.some((f) => f)) {
      error.value = t('edit.requireImage')
      return
    }
  }
  if (!prompt.value.trim()) {
    error.value = t('edit.requirePrompt')
    return
  }
  error.value = ''
  busy.value = true
  try {
    const form = new FormData()
    form.append('prompt', prompt.value)
    form.append('model', model.value)
    form.append('num_inference_steps', String(steps.value))
    if (seed.value) form.append('seed', String(seed.value))
    if (sizeCustom.value) {
      const w = normalizeOut(outW.value)
      const h = normalizeOut(outH.value)
      outW.value = w
      outH.value = h
      form.append('width', String(w))
      form.append('height', String(h))
    }
    if (mode.value === 'pose') {
      form.append('mode', 'pose')
      form.append('use_pe', String(usePe.value))
      // 人物主体图：历史引用 或 上传
      if (srcMode.value && srcStamp.value && srcImage.value) {
        form.append('src_stamp', srcStamp.value)
        form.append('src_image', srcImage.value)
      } else {
        form.append('image', imageFile.value as File)
      }
      // 姿势参考图：姿势库选图优先，其次上传
      if (poseRefName.value) {
        form.append('pose_ref', poseRefName.value)
      } else {
        form.append('images', poseFile.value as File)
      }
    } else if (mode.value === 'fusion') {
      // 历史素材引用：src_stamp + src_images（文件名列）；否则上传文件
      const srcNames = fusionSrcUrls.value.filter(Boolean).map((u) => u.split('/').pop() ?? '')
      if (fusionSrcMode.value && srcStamp.value && srcNames.length) {
        form.append('src_stamp', srcStamp.value)
        form.append('src_images', srcNames.join(','))
      } else {
        for (const f of fusionFiles.value) {
          if (f) form.append('images', f)
        }
      }
    } else if (srcMode.value && srcStamp.value && srcImage.value) {
      form.append('src_stamp', srcStamp.value)
      form.append('src_image', srcImage.value)
    } else {
      form.append('image', imageFile.value as File)
    }
    const res = await api.submitEdit(form)
    store.track(res.task_id, 'edit')
    latestTask.value = store.tasks[res.task_id]
    // 回到"最新结果"态：任务完成后自动回传展示；退出历史浏览
    viewingHistory.value = false
    curStamp.value = ''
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
        {{ t('edit.title') }}
        <Badge type="brand" :dot="false">Qwen / FLUX</Badge>
      </h2>

      <div class="mode-seg">
        <button
          type="button"
          class="mode-btn"
          :class="{ on: mode === 'single' }"
          @click="setMode('single')"
        >{{ t('edit.modeSingle') }}</button>
        <button
          type="button"
          class="mode-btn"
          :class="{ on: mode === 'fusion' }"
          @click="setMode('fusion')"
        >{{ t('edit.modeFusion') }}</button>
        <button
          type="button"
          class="mode-btn"
          :class="{ on: mode === 'pose' }"
          @click="setMode('pose')"
        >{{ t('edit.modePose') }}</button>
      </div>

      <FieldGroup :title="t('edit.model')">
        <ModelSelector v-model="model" model-id="qwen-image-2.1" :options="modelOptions" />
      </FieldGroup>

      <FieldGroup :title="mode === 'single' ? t('edit.srcSingle') : mode === 'pose' ? t('edit.srcPose') : t('edit.srcFusion')">
        <template v-if="mode === 'single'">
          <FileDropUpload :preview-url="originalUrl" @file="onImage" />
        </template>
        <template v-else-if="mode === 'pose'">
          <div class="pose-slots">
            <div class="pose-slot">
              <div class="pose-slot-label">{{ t('edit.srcPose') }}</div>
              <FileDropUpload :preview-url="originalUrl" @file="onImage" />
            </div>
            <div class="pose-slot">
              <div class="pose-slot-label">{{ t('edit.srcPoseRef') }}</div>
              <div v-if="poseSrcUrl" class="pose-preview">
                <img :src="poseSrcUrl" alt="姿势参考" @click="openLightbox(poseSrcUrl)" />
                <button class="pose-rm" type="button" @click="clearPose">×</button>
              </div>
              <FileDropUpload v-else :hide-hint="true" :fill="true" @file="onPoseFile" />
              <button class="pose-lib-btn" type="button" @click="openPosePicker">
                {{ t('edit.pickFromLibrary') }}
              </button>
            </div>
          </div>
        </template>
        <template v-else>
          <div class="fusion-slots">
            <div v-for="i in 6" :key="i" class="fusion-slot">
              <FileDropUpload
                :preview-url="fusionSlotUrl(i - 1)"
                :hide-hint="true"
                :fill="true"
                @file="(f: File) => onFusionFile(i - 1, f)"
              />
              <button
                v-if="fusionFiles[i - 1]"
                class="fusion-rm"
                type="button"
                @click="removeFusion(i - 1)"
              >×</button>
            </div>
          </div>
        </template>
      </FieldGroup>

      <FieldGroup :title="t('edit.instruction')">
        <div class="prompt-head">
          <label>{{ t('edit.promptLabel') }}</label>
          <PromptOptimizerModal v-model="prompt" :model-id="model" @apply="(val: string) => (prompt = val)" />
        </div>
        <textarea v-model="prompt" rows="3" :placeholder="t('edit.promptPlaceholder')"></textarea>
        <div v-if="mode === 'pose' && isQwenModel" class="pe-toggle">
          <label class="pe-check">
            <input type="checkbox" v-model="usePe" />
            <span>{{ t('edit.usePe') }}</span>
          </label>
        </div>
      </FieldGroup>

      <div class="sampling-group">
        <button class="sampling-toggle" type="button" @click="showSampling = !showSampling">
          <span>{{ t('edit.sampling') }}</span>
          <span class="sampling-chev" :class="{ open: showSampling }">▾</span>
        </button>
        <div v-show="showSampling" class="sampling-body">
          <ParamNumberField v-model="steps" :min="1" :max="40" :label="t('edit.steps')" />
          <ParamNumberField v-model="seed" :min="0" :max="999999999" :label="t('edit.seed')" />
          <div class="size-row">
            <span class="size-label">{{ t('edit.size') }}</span>
            <div class="size-chips">
              <button
                type="button"
                class="size-chip"
                :class="{ active: !sizeCustom }"
                @click="sizeCustom = false"
              >
                {{ t('edit.fitOriginal') }}
              </button>
              <button
                v-for="r in OUT_RATIOS"
                :key="r"
                type="button"
                class="size-chip"
                :class="{ active: sizeCustom && outRatio === r }"
                @click="pickOutRatio(r)"
              >
                {{ r }}
              </button>
              <button
                type="button"
                class="size-chip"
                :class="{ active: sizeCustom && outRatio === 'custom' }"
                @click="onOutDimInput"
              >
                {{ t('edit.custom') }}
              </button>
            </div>
            <div v-if="sizeCustom" class="size-inputs">
              <input v-model.number="outW" type="number" :min="64" :max="4096" step="16" class="size-input mono" @input="onOutDimInput" @blur="outW = normalizeOut(outW)" />
              <span class="size-x">×</span>
              <input v-model.number="outH" type="number" :min="64" :max="4096" step="16" class="size-input mono" @input="onOutDimInput" @blur="outH = normalizeOut(outH)" />
              <span class="size-hint">{{ t('edit.sizeHint') }}</span>
            </div>
          </div>
        </div>
      </div>

      <div class="execute">
        <div v-if="error" class="error">{{ error }}</div>
        <button class="btn generate" :disabled="busy" @click="submit">
          {{ busy ? t('edit.submitting') : mode === 'single' ? t('edit.startSingle') : mode === 'pose' ? t('edit.startPose') : t('edit.startFusion') }}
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

      <div class="result-split">
        <!-- 左：编辑前/后对比 -->
        <div class="preview-area">
          <div class="compare-wrap">
            <template v-if="mode === 'fusion'">
              <div class="fusion-compare">
                <div class="fc-side fc-materials">
                  <div class="fc-label">{{ t('edit.fusionCount', { n: fusionCount }) }}</div>
                  <div v-if="fusionSrcMode && fusionSrcUrls.some(Boolean)" class="fc-grid">
                    <img
                      v-for="(u, idx) in fusionSrcUrls.filter(Boolean)"
                      :key="idx"
                      :src="u"
                      class="fc-thumb"
                      alt="素材"
                      @click="openLightbox(u)"
                    />
                  </div>
                  <div v-else-if="fusionUploaded.length" class="fc-grid">
                    <img
                      v-for="(f, idx) in fusionUploaded"
                      :key="idx"
                      :src="fusionUrlOf(f)"
                      class="fc-thumb"
                      alt="素材"
                      @click="openLightbox(fusionUrlOf(f))"
                    />
                  </div>
                  <div v-else class="preview-placeholder">{{ t('edit.uploadAsset') }}</div>
                </div>
                <div class="fc-side">
                  <div class="fc-label">{{ t('edit.fusionResult') }}</div>
                  <img
                    v-if="resultUrl"
                    :src="resultUrl"
                    class="fc-result"
                    alt="融合结果"
                    @click="openLightbox(resultUrl)"
                  />
                  <div v-else-if="viewingRunning" class="preview-placeholder">{{ t('edit.runningFusion') }}</div>
                  <div v-else class="preview-placeholder">{{ t('edit.waitFusion') }}</div>
                </div>
              </div>
            </template>
            <template v-else-if="resultUrl && !(latestTask && (latestTask.status === 'running' || latestTask.status === 'queued'))">
              <BeforeAfterSlider
                v-if="compareLeft"
                ref="sliderRef"
                :before="compareLeft"
                :after="resultUrl"
                :labels="{ left: t('gal.original'), right: t('gal.result') }"
              />
              <div v-else class="single-result">
                <img :src="resultUrl" class="edit-result" alt="编辑结果" @click="openLightbox(resultUrl)" />
              </div>
            </template>
            <template v-else-if="compareLeft">
              <!-- 已设置原图（上传/带入），尚未生成结果：显示原图，滑块在最右 -->
              <BeforeAfterSlider ref="sliderRef" :before="compareLeft" :labels="{ left: t('gal.original') }" />
            </template>
            <template v-else-if="viewingRunning">
              <div class="preview-placeholder">{{ t('edit.runningFusion') }}</div>
            </template>
            <template v-else-if="latestTask && (latestTask.status === 'running' || latestTask.status === 'queued')">
              <div v-if="latestTask.progress?.preview_url" class="preview-live">
                <img :src="latestTask.progress.preview_url" alt="生成中预览" />
                <div class="preview-live-meta">
                  <span class="live-dot"></span>
                  <span>{{ t('edit.sampling') }} {{ latestTask.progress.step }}/{{ latestTask.progress.total }} · {{ latestTask.progress.percent }}%</span>
                </div>
              </div>
              <div v-else class="preview-placeholder">
                {{ latestTask.status === 'queued' ? t('edit.queuedWait') : t('edit.processing') }}
              </div>
            </template>
            <div v-else class="preview-placeholder">{{ t('edit.uploadOriginal') }}</div>

            <button
              v-if="modeRuns.length"
              type="button"
              class="nav-btn nav-prev"
              :title="t('edit.prev')"
              @click="navHistory(-1)"
            >‹</button>
            <button
              v-if="modeRuns.length"
              type="button"
              class="nav-btn nav-next"
              :title="t('edit.next')"
              @click="navHistory(1)"
            >›</button>
          </div>
          <div v-if="modeRuns.length || currentModel || currentStamp" class="preview-meta">
            <span v-if="modeRuns.length" class="preview-count mono">{{ curHistIndex + 1 }}/{{ modeRuns.length }}</span>
            <span class="mono preview-stamp">{{ currentStamp }}</span>
            <span v-if="currentModel" class="preview-meta-parts">{{ currentModel }}</span>
          </div>
          <p v-if="currentPrompt" class="preview-prompt" :title="currentPrompt">{{ currentPrompt }}</p>
        </div>

        <!-- 右：编辑历史 -->
        <div class="history-area">
          <HistoryGallery
            ref="galleryRef"
            type="edit"
            :filter-fn="galleryFilter"
            @loaded="onHistoryLoaded"
            @select="onSelect"
            @goto="(p: any) => $router.push({ path: `/workspace/${p.action}`, query: { src: p.stamp, img: p.image } })"
            @deleted="onHistoryDeleted"
          />
        </div>
      </div>
    </section>

    <!-- 预览图点击放大（lightbox） -->
    <div v-if="lightboxUrl" class="lightbox" @click="closeLightbox">
      <button type="button" class="lightbox-close" :title="t('opt.close')" @click.stop="closeLightbox">×</button>
      <img :src="lightboxUrl" alt="预览放大" class="lightbox-img" @click.stop />
    </div>

    <!-- 姿势库弹层：分组筛选 + 分批懒加载 -->
    <div v-if="posePickerOpen" class="pose-picker-mask" @click.self="posePickerOpen = false">
      <div class="pose-picker card">
        <div class="pose-picker-head">
          <span class="pose-picker-title">{{ t('edit.poseLibrary') }}</span>
          <select v-model="poseGroupFilter" class="pose-group-select" @change="onPoseGroupChange">
            <option v-for="g in POSE_GROUP_OPTIONS" :key="g" :value="g">{{ g === 'all' ? 'all' : g }}</option>
          </select>
          <button class="pose-picker-close" type="button" @click="posePickerOpen = false">×</button>
        </div>
        <div ref="posePickerGridRef" class="pose-grid" @scroll="onPoseGridScroll">
          <button
            v-for="p in visiblePoses"
            :key="p.name"
            type="button"
            class="pose-item"
            @click="pickPose(p.name, p.thumb_url)"
          >
            <img :src="p.thumb_url" :alt="p.name" loading="lazy" />
          </button>
          <div v-if="!visiblePoses.length" class="pose-empty">{{ t('upload.requireImage') }}</div>
          <div ref="poseSentinelRef" class="pose-sentinel"></div>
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
  height: 100%;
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
  min-height: 70px;
}
.prompt-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.prompt-head label {
  margin-bottom: 0;
}
.error {
  color: var(--danger);
  font-size: 12px;
}
.queue-hint {
  font-size: 11px;
  color: var(--warn);
}
.mode-seg {
  display: flex;
  gap: 6px;
  padding: 2px;
  border-radius: 10px;
  background: var(--bg-elev);
}
.mode-btn {
  flex: 1;
  height: 30px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: var(--text-dim);
  font-size: 12.5px;
  cursor: pointer;
  transition: background 0.15s, color 0.15s;
}
.mode-btn.on {
  background: var(--gradient-brand);
  color: #fff;
  font-weight: 600;
}
.sampling-group {
  border: 1px solid var(--border);
  border-radius: 10px;
  overflow: hidden;
}
.sampling-toggle {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 9px 12px;
  border: none;
  background: var(--bg-elev);
  color: var(--text);
  font-size: 12.5px;
  cursor: pointer;
}
.sampling-chev {
  font-size: 11px;
  color: var(--text-dim);
  transition: transform 0.15s;
}
.sampling-chev.open {
  transform: rotate(180deg);
}
.sampling-body {
  padding: 10px 12px;
  border-top: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.size-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.size-label {
  font-size: 12px;
  color: var(--text-faint);
}
.size-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.size-chip {
  height: 24px;
  padding: 0 10px;
  border: 1px solid var(--border);
  border-radius: 999px;
  background: transparent;
  color: var(--text-dim);
  font-size: 12px;
  cursor: pointer;
  transition: all 0.15s;
}
.size-chip:hover {
  border-color: var(--primary);
  color: var(--text);
}
.size-chip.active {
  background: var(--primary);
  border-color: var(--primary);
  color: #fff;
}
.size-inputs {
  display: flex;
  align-items: center;
  gap: 6px;
}
.size-input {
  width: 76px;
  height: 26px;
  padding: 0 6px;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: var(--bg-elev);
  color: var(--text);
  font-size: 13px;
  box-sizing: border-box;
}
.size-input:focus {
  outline: none;
  border-color: var(--primary);
}
.size-x {
  color: var(--text-faint);
  font-size: 13px;
}
.size-hint {
  font-size: 11px;
  color: var(--text-faint);
}
.fusion-slots {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
}
.fusion-slot {
  position: relative;
}
.fusion-rm {
  position: absolute;
  top: 6px;
  right: 6px;
  z-index: 5;
  height: 22px;
  padding: 0 8px;
  border: none;
  border-radius: 6px;
  background: rgba(239, 68, 68, 0.85);
  color: #fff;
  font-size: 11px;
  cursor: pointer;
}
.empty {
  color: var(--text-faint);
  font-size: 13px;
  padding: 24px 0;
  text-align: center;
}
.result-panel {
  height: 100%;
  min-height: 0;
}
.result-split {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(240px, 1fr);
  gap: 14px;
  height: calc(100vh - 210px);
  min-height: 420px;
}
.preview-area {
  min-height: 0;
  display: flex;
  flex-direction: column;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: var(--bg-elev);
  padding: 10px;
  overflow: hidden;
  position: relative;
}
.compare-wrap {
  flex: 1;
  min-height: 0;
  position: relative;
  display: flex;
  width: 100%;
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
.preview-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 11px;
  color: var(--text-dim);
  padding-top: 8px;
  flex-shrink: 0;
  justify-content: flex-start;
}
.preview-count {
  padding: 1px 7px;
  border-radius: 999px;
  background: rgba(59, 130, 246, 0.14);
  border: 1px solid rgba(59, 130, 246, 0.35);
  color: var(--primary);
  font-weight: 600;
  font-size: 11px;
}
.preview-stamp {
  font-size: 11px;
}
.preview-meta-parts {
  color: var(--text-dim);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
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
.fusion-compare {
  width: 100%;
  height: 100%;
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
  min-height: 0;
}
.fc-side {
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
  overflow: hidden;
}
.fc-label {
  font-size: 11px;
  color: var(--text-dim);
  flex-shrink: 0;
}
.fc-grid {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 4px;
  overflow-y: auto;
  align-content: center;
}
.fc-thumb {
  width: 100%;
  aspect-ratio: 1;
  object-fit: scale-down;
  border-radius: 6px;
  border: 1px solid var(--border);
  background: #000;
  cursor: zoom-in;
}
.fc-result {
  flex: 1;
  min-height: 0;
  width: 100%;
  object-fit: contain;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: #000;
  cursor: zoom-in;
}
.single-result {
  flex: 1;
  min-height: 0;
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
}
.edit-result {
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
  border-radius: 10px;
  border: 1px solid var(--border);
  cursor: zoom-in;
}
/* 预览图点击放大 */
.lightbox {
  position: fixed;
  inset: 0;
  z-index: 1000;
  background: rgba(0, 0, 0, 0.82);
  display: flex;
  align-items: center;
  justify-content: center;
  cursor: zoom-out;
  animation: lightbox-in 0.15s ease;
}
.lightbox-img {
  max-width: 92vw;
  max-height: 92vh;
  object-fit: contain;
  border-radius: 8px;
  cursor: zoom-out;
  box-shadow: 0 12px 48px rgba(0, 0, 0, 0.6);
}
.lightbox-close {
  position: absolute;
  top: 18px;
  right: 24px;
  width: 40px;
  height: 40px;
  border-radius: 50%;
  border: 1px solid rgba(255, 255, 255, 0.35);
  background: rgba(15, 20, 25, 0.55);
  color: #fff;
  font-size: 24px;
  line-height: 1;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding-bottom: 3px;
}
.lightbox-close:hover {
  background: var(--danger);
}
@keyframes lightbox-in {
  from { opacity: 0; }
  to { opacity: 1; }
}
.history-area {
  min-height: 0;
  overflow-y: auto;
  border-radius: 10px;
  border: 1px solid var(--border);
  background: var(--bg-elev);
  padding: 4px 6px;
}
.preview-placeholder {
  flex: 1;
  min-height: 0;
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

@media (max-width: 640px) {
  .workspace {
    grid-template-columns: 1fr;
    gap: 12px;
  }
  .result-split,
  .two-col,
  .fields-grid,
  .fusion-compare {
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
  .fc-side {
    min-height: 180px;
  }
}

/* ---- 姿势迁移 ---- */
.pose-slots {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}
.pose-slot {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.pose-slot-label {
  font-size: 12px;
  color: var(--text-dim);
}
.pose-preview {
  position: relative;
  aspect-ratio: 3 / 4;
  border-radius: 10px;
  overflow: hidden;
  background: var(--bg-elev);
}
.pose-preview img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.pose-rm {
  position: absolute;
  top: 6px;
  right: 6px;
  z-index: 5;
  height: 22px;
  padding: 0 8px;
  border: none;
  border-radius: 6px;
  background: rgba(239, 68, 68, 0.85);
  color: #fff;
  font-size: 11px;
  cursor: pointer;
}
.pose-lib-btn {
  height: 32px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg-elev);
  color: var(--text-dim);
  font-size: 12px;
  cursor: pointer;
}
.pose-lib-btn:hover {
  border-color: var(--gradient-brand);
  color: var(--text);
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

/* ---- 姿势库弹层 ---- */
.pose-picker-mask {
  position: fixed;
  inset: 0;
  z-index: 80;
  display: flex;
  align-items: center;
  justify-content: center;
  background: rgba(0, 0, 0, 0.55);
}
.pose-picker {
  width: min(720px, 92vw);
  max-height: 80vh;
  display: flex;
  flex-direction: column;
  background: var(--bg-panel, #1c1f26);
  border: 1px solid var(--border);
  border-radius: 14px;
  overflow: hidden;
}
.pose-picker-head {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  border-bottom: 1px solid var(--border);
}
.pose-picker-title {
  font-size: 14px;
  font-weight: 600;
}
.pose-group-select {
  margin-left: auto;
  height: 30px;
  padding: 0 8px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--bg-elev);
  color: var(--text-dim);
  font-size: 12px;
}
.pose-picker-close {
  width: 30px;
  height: 30px;
  border: none;
  border-radius: 8px;
  background: var(--bg-elev);
  color: var(--text-dim);
  font-size: 16px;
  cursor: pointer;
}
.pose-grid {
  flex: 1;
  overflow-y: auto;
  padding: 12px;
  display: flex;
  flex-wrap: wrap;
  align-content: flex-start;
  gap: 10px;
}
.pose-item {
  position: relative;
  width: calc((100% - 40px) / 5);
  aspect-ratio: 3 / 4;
  border: 1px solid var(--border, #2e333d);
  border-radius: 10px;
  overflow: hidden;
  background: #ffffff;
  padding: 0;
  min-width: 0;
  min-height: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  line-height: 0;
  cursor: pointer;
  box-sizing: border-box;
}
.pose-item img {
  width: 100%;
  height: auto;
  max-width: 100%;
  max-height: 100%;
  object-fit: contain;
  object-position: center;
  display: block;
}
.pose-item:hover {
  border-color: var(--gradient-brand);
}
.pose-empty {
  width: 100%;
  text-align: center;
  color: var(--text-dim);
  padding: 24px 0;
}
.pose-sentinel {
  height: 1px;
}
</style>
