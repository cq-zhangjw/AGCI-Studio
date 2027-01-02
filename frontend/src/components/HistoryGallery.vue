<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { api, assetUrl } from '@/api/client'
import { downloadImage } from '@/utils/download'
import { useTaskStore } from '@/stores/task'
import { useModelStore } from '@/stores/model'
import { isAudioFile, isVideoFile, type OutputRun, type TaskDetail } from '@/types'
import LogModal from '@/components/LogModal.vue'
import ModelSelector from '@/components/ModelSelector.vue'
import { useI18n } from '@/i18n'

const { t } = useI18n()

const emit = defineEmits<{
  (e: 'select', payload: { url: string; stamp: string; path: string; image: string; prompt: string; pinned: boolean; source?: string; sources?: string[]; category?: string; params?: Record<string, unknown> | null }): void
  (e: 'goto', payload: { stamp: string; image: string; action: 'upscale' | 'edit' }): void
  (e: 'loaded', runs: OutputRun[]): void
  (e: 'deleted', payload: { stamp: string; image: string; remaining: number }): void
  (e: 'save-voice', payload: { stamp: string; image: string; prompt: string; params?: Record<string, unknown> | null }): void
}>()

const props = withDefaults(
  defineProps<{
    type?: string
    title?: string
    /** 过滤已完成记录（如按单图/多图融合隔离）；进行中占位任务始终放行 */
    filterFn?: (run: OutputRun) => boolean
  }>(),
  { type: '', title: '' },
)

const runs = ref<OutputRun[]>([])
const loading = ref(false)
const selectedKey = ref('')
const confirmDel = ref<Record<string, boolean>>({})
const busyKey = ref('')

// 运行日志弹窗：占位卡片直接带 task；作品卡片按 taskId 拉取
const logVisible = ref(false)
const logTask = ref<TaskDetail | null>(null)
const logTaskId = ref<string | null>(null)

function openLog(run: OutputRun) {
  logTask.value = run.task ?? null
  logTaskId.value = run.task?.id ?? run.task_id ?? null
  logVisible.value = true
}

const taskStore = useTaskStore()
const modelStore = useModelStore()

// ---- 侧栏过滤：模型下拉 + 关键字 ----
const modelFilter = ref('all')
const keyword = ref('')

// ---- 懒加载：全量拉取后分批渲染，滚动到底追加 ----
const PAGE_SIZE = 20
const visibleCount = ref(PAGE_SIZE)

const LIVE_STATUSES = ['queued', 'running', 'failed', 'cancelled']

// 进行中任务（匹配当前类型）→ 顶部占位卡片；刷新后由 taskStore 轮询恢复
// 终态的失败 / 取消任务也在此显示（作品库只收编成功产物，失败记录需从任务库补齐）
const activeTasks = computed<TaskDetail[]>(() =>
  Object.values(taskStore.tasks)
    .filter(
      (t) =>
        t.type === (props.type || 'text-to-image') &&
        LIVE_STATUSES.includes(t.status),
    )
    .sort((a, b) => (b.created_at || '').localeCompare(a.created_at || '')),
)

const isPlaceholder = (run: OutputRun) => run.stamp.startsWith('task:')

function toPlaceholder(t: TaskDetail): OutputRun {
  return {
    stamp: `task:${t.id}`,
    path: '',
    images: [],
    created_at: t.created_at,
    prompt: t.prompt ?? '',
    params: { model: t.model ?? '' },
    pinned: [],
    category: null,
    task: t,
  }
}

// 占位卡片状态文案 / 进度
function phStatusText(run: OutputRun): string {
  const task = run.task
  if (!task) return t('gallery.status.processing')
  if (task.status === 'queued') return t('gallery.status.queued')
  if (task.status === 'running') {
    const p = task.progress?.percent ?? 0
    return p > 0 ? `${t('gallery.status.running')} ${p}%` : t('gallery.status.running')
  }
  if (task.status === 'failed') return t('gallery.status.failed')
  if (task.status === 'cancelled') return t('gallery.status.cancelled')
  return '处理中'
}

/** 失败任务的错误详情（原生崩溃 / 参数错误等） */
function phError(run: OutputRun): string {
  return run.task?.error ?? ''
}

/** 占位卡片是否为终态（失败 / 取消）：不显示进度条，操作按钮改为删除记录 */
function isTerminalLive(run: OutputRun): boolean {
  const s = run.task?.status
  return s === 'failed' || s === 'cancelled'
}
function phPercent(run: OutputRun): number {
  return run.task?.progress?.percent ?? 0
}
function phMeta(run: OutputRun): string {
  const model = String(run.task?.model ?? '').replace(/^.*[\\/]/, '').slice(0, 26)
  return model ? `${model} · 进行中` : '进行中'
}

const baseRuns = computed<OutputRun[]>(() => [
  ...activeTasks.value.map(toPlaceholder),
  ...(props.filterFn ? runs.value.filter((r) => props.filterFn!(r)) : runs.value),
])

function runModel(run: OutputRun): string {
  return String(run.params?.model ?? run.task?.model ?? '').replace(/^.*[\\/]/, '')
}

// 模型下拉 + 关键字二次过滤
const filteredRuns = computed<OutputRun[]>(() =>
  baseRuns.value.filter((run) => {
    if (modelFilter.value !== 'all' && runModel(run) !== modelFilter.value) return false
    const kw = keyword.value.trim().toLowerCase()
    if (kw) {
      const hay = `${run.prompt} ${runModel(run)} ${run.category ?? ''}`.toLowerCase()
      if (!hay.includes(kw)) return false
    }
    return true
  }),
)

// 懒加载切片：仅渲染前 visibleCount 条
const visibleRuns = computed<OutputRun[]>(() => filteredRuns.value.slice(0, visibleCount.value))

// 进行中任务全部进入终态（完成/失败）→ 刷新已完成作品，替换占位
// 立即刷一次 + 延迟 1.5s 兜底（等后端收编落库）
let reloadTimer: ReturnType<typeof setTimeout> | null = null
watch(
  () => activeTasks.value.map((t) => t.id).join(','),
  (ids, prev) => {
    if (!prev || ids === prev) return
    load()
    if (reloadTimer) clearTimeout(reloadTimer)
    reloadTimer = setTimeout(() => load(), 1500)
  },
)

async function load() {
  loading.value = true
  try {
    const data = await api.outputs(1000, 0, undefined, props.type || undefined)
    runs.value = data.runs
    emit('loaded', runs.value)
    await nextTick()
    bindObserver()
  } finally {
    loading.value = false
  }
}

// 过滤条件变化 → 回到第一页
watch([modelFilter, keyword], () => {
  visibleCount.value = PAGE_SIZE
})

// 懒加载哨兵：进入容器视口即追加一批
const listRef = ref<HTMLElement | null>(null)
const sentinelRef = ref<HTMLElement | null>(null)
let observer: IntersectionObserver | null = null
function loadMore() {
  if (visibleCount.value < filteredRuns.value.length) {
    visibleCount.value += PAGE_SIZE
  }
}
function onListScroll() {
  const el = listRef.value
  if (!el) return
  // 距底部 300px 内即追加一批（哨兵观察的滚动兜底）
  if (el.scrollTop + el.clientHeight >= el.scrollHeight - 300) loadMore()
}
function bindObserver() {
  if (!observer || !sentinelRef.value) return
  observer.observe(sentinelRef.value)
}

onMounted(() => {
  load()
  if (!modelStore.models.length) modelStore.refresh().catch(() => undefined)
  observer = new IntersectionObserver(
    (entries) => {
      if (entries.some((e) => e.isIntersecting)) loadMore()
    },
    { root: listRef.value, rootMargin: '300px 0px' },
  )
  nextTick(bindObserver)
})

// 数据刷新 / 过滤切换后哨兵可能被重建，重新绑定观察
watch(() => filteredRuns.value.length, () => nextTick(bindObserver))

onUnmounted(() => {
  if (reloadTimer) clearTimeout(reloadTimer)
  observer?.disconnect()
})

function isPinned(run: OutputRun, i: number): boolean {
  return run.pinned?.[i] ?? false
}

async function togglePin(run: OutputRun, image: string, i: number) {
  const pinned = isPinned(run, i)
  busyKey.value = `${run.stamp}:${image}:pin`
  try {
    if (pinned) await api.unpinImage(run.stamp, image)
    else await api.pinImage(run.stamp, image)
    if (run.pinned) run.pinned[i] = !pinned
  } finally {
    busyKey.value = ''
  }
}

async function remove(run: OutputRun, image: string) {
  const key = `${run.stamp}:${image}`
  if (!confirmDel.value[key]) {
    confirmDel.value[key] = true
    window.setTimeout(() => {
      confirmDel.value[key] = false
    }, 2500)
    return
  }
  busyKey.value = key
  try {
    await api.deleteImage(run.stamp, image)
    const idx = run.images.indexOf(image)
    if (idx >= 0) {
      run.images.splice(idx, 1)
      if (run.pinned) run.pinned.splice(idx, 1)
    }
    // 通知视图：当前组剩余图片数（0 = 组已空，可跳下一组）
    emit('deleted', { stamp: run.stamp, image, remaining: run.images.length })
  } finally {
    busyKey.value = ''
    confirmDel.value[key] = false
  }
}

/** 取消进行中任务：打断推理并删除任务记录（docs/41，后端 DELETE /api/tasks/{id}） */
async function onCancelTask(run: OutputRun) {
  const id = run.task?.id
  if (!id) return
  busyKey.value = `cancel:${id}`
  try {
    await taskStore.removeTask(id)
  } finally {
    busyKey.value = ''
  }
}

/** 保存音色：把音色设计产物沉淀进我的音色库（由视图弹窗命名后提交） */
function onSaveVoice(run: OutputRun, img: string) {
  emit('save-voice', { stamp: run.stamp, image: img, prompt: run.prompt, params: run.params })
}

function mediaUrl(run: OutputRun, img: string): string {
  return `${assetUrl(`${run.path}/${img}`)}?t=${run.stamp}`
}

// ---- 音频卡片：隐藏原生控件，仅播放/暂停图标 + 时长（同时只播一个）----
const audioMap = new Map<string, HTMLAudioElement>()
const playingUrl = ref('')
const audioDurations = ref<Record<string, number>>({})

function onAudioRef(el: unknown, url: string) {
  if (el instanceof HTMLAudioElement) audioMap.set(url, el)
  else audioMap.delete(url)
}

function onAudioMeta(url: string, ev: Event) {
  const a = ev.target as HTMLAudioElement
  if (Number.isFinite(a.duration)) audioDurations.value[url] = a.duration
}

function onAudioEnded(url: string) {
  if (playingUrl.value === url) playingUrl.value = ''
}

function fmtClock(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return ''
  const m = Math.floor(sec / 60)
  const s = Math.floor(sec % 60)
  return `${m}:${String(s).padStart(2, '0')}`
}

function toggleByUrl(url: string, ev: Event) {
  ev.stopPropagation()
  const el = audioMap.get(url)
  if (!el) return
  if (playingUrl.value === url) {
    el.pause()
    playingUrl.value = ''
    return
  }
  for (const [k, a] of audioMap) {
    if (k !== url) a.pause()
  }
  playingUrl.value = url
  void el.play()
}

function select(run: OutputRun, image?: string) {
  const hasImg = !!image && run.images.includes(image)
  const idx = hasImg ? run.images.indexOf(image as string) : -1
  selectedKey.value = hasImg ? `${run.stamp}:${image}` : run.stamp
  emit('select', {
    url: hasImg ? assetUrl(`${run.path}/${image}`) : '',
    stamp: run.stamp,
    path: run.path,
    image: hasImg ? image : '',
    prompt: run.prompt,
    pinned: isPinned(run, idx >= 0 ? idx : 0),
    source: run.source,
    sources: run.sources ?? (run.source ? [run.source] : undefined),
    category: run.category ?? '',
    params: (run.params ?? {}) as Record<string, unknown>,
  })
}

// 编辑历史双图缩略：before 原图 URL（source）+ after 结果
function beforeUrl(run: OutputRun): string {
  return run.source ? assetUrl(`${run.path}/${run.source}`) : ''
}

// 素材列表：多图融合含全部 _input_original 系列；单图/放大仅 1 张
function sourcesOf(run: OutputRun): string[] {
  return run.sources?.length ? run.sources : run.source ? [run.source] : []
}

// 素材缩略图内联高度：容器 112px - 内边距 2px，按行数均分（多图融合竖直等分）
function thumbStyle(n: number) {
  const rows = n > 4 ? Math.ceil(n / 2) : n
  const h = (112 - 2 - (rows - 1)) / rows
  return { height: `${Math.max(16, Math.floor(h))}px` }
}

function goto(action: 'upscale' | 'edit', run: OutputRun, image: string) {
  emit('goto', { stamp: run.stamp, image, action })
}

// 父组件历史导航（←/→ 切前后历史）调用：按 stamp 定位并选中该批次的图，触发 select 事件
defineExpose({
  selectRun(stamp: string, image?: string) {
    const run = runs.value.find((r) => r.stamp === stamp)
    if (!run || !run.images.length) return false
    const img = image && run.images.includes(image) ? image : run.images[0]
    select(run, img)
    return true
  },
})

// 日期格式化：YYYY/MM/DD hh:mm:ss
function fmtDate(iso: string): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}/${p(d.getMonth() + 1)}/${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`
}

// 耗时格式化：<60s → "12.3s"；≥60s → "1m23s"
function fmtDur(sec: unknown): string {
  const s = Number(sec)
  if (!sec || Number.isNaN(s)) return ''
  if (s < 60) return `${s.toFixed(1)}s`
  return `${Math.floor(s / 60)}m${Math.round(s % 60)}s`
}

// 参数摘要：模型（取路径末段）/ 尺寸（input → output）/ seed
function metaParts(run: OutputRun): string[] {
  const p = (run.params ?? {}) as Record<string, unknown>
  const parts: string[] = []
  const model = String(p.model ?? '')
  if (model) parts.push(model.replace(/^.*[\\/]/, '').slice(0, 26))
  if (p.input_size && p.output_size) parts.push(`${p.input_size} → ${p.output_size}`)
  else if (p.output_size) parts.push(String(p.output_size))
  else if (p.height && p.width) parts.push(`${p.width}x${p.height}`)
  if (p.seed != null && String(p.seed) !== '') parts.push(`seed ${p.seed}`)
  if (p.duration != null && String(p.duration) !== '') parts.push(`${p.duration}s`)
  return parts
}

// 引擎单独一行（放大任务）：Real-ESRGAN + 倍数
function engineParts(run: OutputRun): string[] {
  const p = (run.params ?? {}) as Record<string, unknown>
  const parts: string[] = []
  if (p.engine) parts.push(p.engine === 'realesrgan' ? 'Real-ESRGAN' : String(p.engine))
  if (p.scale) parts.push(`${p.scale}x`)
  return parts
}

async function onDownload(run: OutputRun, image: string) {
  await downloadImage(assetUrl(`${run.path}/${image}`), `${run.stamp}_${image}`)
}

// caption 提取：prompt 可能是 JSON（{"summary":{"caption":"..."}}），取 caption 展示
function captionText(prompt: string): string {
  if (!prompt) return ''
  const s = prompt.trim()
  if (s.startsWith('{')) {
    try {
      const j = JSON.parse(s)
      const c = j?.summary?.caption ?? j?.caption
      if (typeof c === 'string') return c
      return s
    } catch {
      return s
    }
  }
  return s
}

// 音色描述（instruct）：仅音色设计 / 克隆类音频历史展示，与朗读文本分行
function instructText(run: OutputRun): string {
  const p = (run.params ?? {}) as Record<string, unknown>
  const v = p.instruct
  return typeof v === 'string' ? v.trim() : ''
}
</script>

<template>
  <div class="history-gallery">
    <div class="hg-head">
      <div class="hg-head-row">
        <div class="hg-head-left">
          <span class="hg-title">{{ title || t('gallery.defaultTitle') }}</span>
          <span class="hg-count" :title="t('gallery.countTitle', { total: baseRuns.length, shown: filteredRuns.length })">{{ filteredRuns.length }}</span>
        </div>
        <button class="btn btn-secondary btn-sm" :disabled="loading" @click="load">{{ t('gallery.refresh') }}</button>
      </div>
      <div class="hg-filters">
        <ModelSelector
          :all-label="t('gallery.allModels')"
          :model-value="modelFilter"
          model-id=""
          class="hg-model-select"
          @update:model-value="modelFilter = $event"
        />
        <input
          v-model="keyword"
          class="hg-keyword"
          type="text"
          :placeholder="t('gallery.searchPlaceholder')"
        />
      </div>
    </div>

    <div v-if="!filteredRuns.length" class="hg-empty">{{ t('gallery.empty') }}</div>

    <div v-else ref="listRef" class="hg-list" @scroll="onListScroll">
      <div v-for="run in visibleRuns" :key="run.stamp" class="hg-run">
        <!-- 进行中 / 失败 / 取消任务占位卡片（可选中：高亮 + 回填任务参数） -->
        <div
          v-if="isPlaceholder(run)"
          class="hg-item hg-item-live"
          :class="{ selected: selectedKey === run.stamp, 'is-terminal': isTerminalLive(run), 'is-failed': run.task?.status === 'failed' }"
          @click="select(run)"
        >
          <div class="hg-thumb">
            <div class="hg-thumb-ph">
              <div class="ph-status">{{ phStatusText(run) }}</div>
              <div v-if="!isTerminalLive(run)" class="ph-bar">
                <div class="ph-bar-fill" :style="{ width: `${phPercent(run)}%` }"></div>
              </div>
              <div v-else-if="phError(run)" class="ph-error" :title="phError(run)">{{ phError(run) }}</div>
            </div>
          </div>
          <div class="hg-info">
            <div class="hg-info-top">
              <span class="hg-date">{{ fmtDate(run.created_at) }}</span>
            </div>
            <div class="hg-meta">
              <span class="hg-meta-parts">{{ phMeta(run) }}</span>
              <span class="hg-dur">-</span>
            </div>
            <div v-if="captionText(run.prompt)" class="hg-caption" :title="captionText(run.prompt)">{{ captionText(run.prompt) }}</div>
            <div class="hg-ops">
              <span class="hg-live-badge" :class="run.task?.status">{{ phStatusText(run) }}</span>
              <button
                v-if="run.task"
                class="hg-op"
                :title="t('gallery.log')"
                @click.stop="openLog(run)"
              >
                📋
              </button>
              <button
                v-if="!isTerminalLive(run)"
                class="hg-op hg-cancel"
                :disabled="busyKey === `cancel:${run.task?.id}`"
                :title="t('gallery.cancelTask')"
                @click.stop="onCancelTask(run)"
              >
                {{ t('gallery.cancel') }}
              </button>
              <button
                v-else
                class="hg-op hg-del"
                :disabled="busyKey === `cancel:${run.task?.id}`"
                :title="t('gallery.delRecord')"
                @click.stop="onCancelTask(run)"
              >
                🗑
              </button>
            </div>
          </div>
        </div>
        <!-- 已完成批次：每张图一行 -->
        <div
          v-for="(img, i) in run.images"
          :key="img"
          class="hg-item"
          :class="{ selected: selectedKey === `${run.stamp}:${img}` }"
          @click="select(run, img)"
        >
          <!-- 左：缩略图（编辑/放大历史含原图副本时双图并列：原图 | 结果；多图融合 → 素材网格 | 结果） -->
          <div class="hg-thumb" :class="{ dual: sourcesOf(run).length > 0 }">
            <template v-if="!isAudioFile(img) && sourcesOf(run).length > 1">
              <div class="hg-src-grid" :class="{ many: sourcesOf(run).length > 4 }">
                <span class="hg-src-count">{{ sourcesOf(run).length }} 张</span>
                <img
                  v-for="(s, si) in sourcesOf(run)"
                  :key="si"
                  :src="`${assetUrl(`${run.path}/${s}`)}?t=${run.stamp}`"
                  :style="thumbStyle(sourcesOf(run).length)"
                  :alt="`素材 ${si + 1}`"
                  loading="lazy"
                  decoding="async"
                />
              </div>
              <span class="hg-thumb-sep"></span>
              <div
                v-if="isAudioFile(img)"
                class="audio-thumb"
                :class="{ playing: playingUrl === mediaUrl(run, img) }"
                @click="toggleByUrl(mediaUrl(run, img), $event)"
              >
                <audio
                  :ref="(el) => onAudioRef(el, mediaUrl(run, img))"
                  :src="mediaUrl(run, img)"
                  preload="metadata"
                  @loadedmetadata="onAudioMeta(mediaUrl(run, img), $event)"
                  @ended="onAudioEnded(mediaUrl(run, img))"
                />
                <span class="audio-play-icon">{{ playingUrl === mediaUrl(run, img) ? '⏸' : '▶' }}</span>
                <span class="audio-dur">{{ audioDurations[mediaUrl(run, img)] != null ? fmtClock(audioDurations[mediaUrl(run, img)]) : '--:--' }}</span>
              </div>
              <video
                v-else-if="isVideoFile(img)"
                :src="mediaUrl(run, img)"
                class="hg-media"
                muted
                loop
                playsinline
                preload="metadata"
              />
              <img
                v-else
                :src="mediaUrl(run, img)"
                :alt="img"
                loading="lazy"
                decoding="async"
              />
            </template>
            <template v-else-if="!isAudioFile(img) && beforeUrl(run)">
              <div
                v-if="isAudioFile(beforeUrl(run))"
                class="audio-thumb src-audio"
                :class="{ playing: playingUrl === beforeUrl(run) }"
                @click="toggleByUrl(beforeUrl(run), $event)"
              >
                <audio
                  :ref="(el) => onAudioRef(el, beforeUrl(run))"
                  :src="beforeUrl(run)"
                  preload="metadata"
                  @loadedmetadata="onAudioMeta(beforeUrl(run), $event)"
                  @ended="onAudioEnded(beforeUrl(run))"
                />
                <span class="audio-play-icon">▶</span>
              </div>
              <img v-else :src="beforeUrl(run)" :alt="`原图 ${img}`" loading="lazy" decoding="async" />
              <span class="hg-thumb-sep"></span>
              <div
                v-if="isAudioFile(img)"
                class="audio-thumb"
                :class="{ playing: playingUrl === mediaUrl(run, img) }"
                @click="toggleByUrl(mediaUrl(run, img), $event)"
              >
                <audio
                  :ref="(el) => onAudioRef(el, mediaUrl(run, img))"
                  :src="mediaUrl(run, img)"
                  preload="metadata"
                  @loadedmetadata="onAudioMeta(mediaUrl(run, img), $event)"
                  @ended="onAudioEnded(mediaUrl(run, img))"
                />
                <span class="audio-play-icon">{{ playingUrl === mediaUrl(run, img) ? '⏸' : '▶' }}</span>
                <span class="audio-dur">{{ audioDurations[mediaUrl(run, img)] != null ? fmtClock(audioDurations[mediaUrl(run, img)]) : '--:--' }}</span>
              </div>
              <video
                v-else-if="isVideoFile(img)"
                :src="mediaUrl(run, img)"
                class="hg-media"
                muted
                loop
                playsinline
                preload="metadata"
              />
              <img
                v-else
                :src="mediaUrl(run, img)"
                :alt="img"
                loading="lazy"
                decoding="async"
              />
            </template>
            <template v-else>
            <div
              v-if="isAudioFile(img)"
              class="audio-thumb"
              :class="{ playing: playingUrl === mediaUrl(run, img) }"
              @click="toggleByUrl(mediaUrl(run, img), $event)"
            >
              <audio
                :ref="(el) => onAudioRef(el, mediaUrl(run, img))"
                :src="mediaUrl(run, img)"
                preload="metadata"
                @loadedmetadata="onAudioMeta(mediaUrl(run, img), $event)"
                @ended="onAudioEnded(mediaUrl(run, img))"
              />
              <span class="audio-play-icon">{{ playingUrl === mediaUrl(run, img) ? '⏸' : '▶' }}</span>
              <span class="audio-dur">{{ audioDurations[mediaUrl(run, img)] != null ? fmtClock(audioDurations[mediaUrl(run, img)]) : '--:--' }}</span>
            </div>
            <video
              v-else-if="isVideoFile(img)"
              :src="mediaUrl(run, img)"
              class="hg-media"
              muted
              loop
              playsinline
              preload="metadata"
            />
            <img
              v-else
              :src="mediaUrl(run, img)"
              :alt="img"
              loading="lazy"
              decoding="async"
            />
            </template>
          </div>
          <!-- 右：信息区（撑满剩余宽度） -->
          <div class="hg-info">
            <div class="hg-info-top">
              <span class="hg-date">{{ fmtDate(run.created_at) }}</span>
            </div>
            <div class="hg-meta">
              <span class="hg-meta-parts">{{ metaParts(run).join(' · ') }}</span>
              <span v-if="fmtDur(run.params?.elapsed_seconds)" class="hg-dur">⏱ {{ fmtDur(run.params?.elapsed_seconds) }}</span>
            </div>
            <div v-if="engineParts(run).length" class="hg-engine">
              <span class="hg-engine-badge">{{ engineParts(run).join(' · ') }}</span>
            </div>
            <div v-if="captionText(run.prompt)" class="hg-caption" :title="captionText(run.prompt)">{{ captionText(run.prompt) }}</div>
            <div v-if="instructText(run)" class="hg-caption hg-caption-sub" :title="`描述：${instructText(run)}`">描述：{{ instructText(run) }}</div>
            <div class="hg-ops" @click.stop>
              <button
                class="hg-op"
                :class="{ on: isPinned(run, i) }"
                :disabled="busyKey === `${run.stamp}:${img}:pin`"
                :title="isPinned(run, i) ? t('gallery.pinOff') : t('gallery.pinOn')"
                @click="togglePin(run, img, i)"
              >
                {{ isPinned(run, i) ? '★' : '☆' }}
              </button>
              <button v-if="props.type === 'voice-design' && isAudioFile(img)" class="hg-op" :title="t('gallery.saveVoice')" @click="onSaveVoice(run, img)">💾</button>
              <button v-if="!isVideoFile(img) && !isAudioFile(img)" class="hg-op" :title="t('gallery.gotoUpscale')" @click="goto('upscale', run, img)">🔍</button>
              <button v-if="!isVideoFile(img) && !isAudioFile(img)" class="hg-op" :title="t('gallery.gotoEdit')" @click="goto('edit', run, img)">✂</button>
              <button
                v-if="run.task_id || run.task"
                class="hg-op"
                :title="t('gallery.log')"
                @click="openLog(run)"
              >
                📋
              </button>
              <button class="hg-op" :title="t('gallery.download')" @click="onDownload(run, img)">⬇</button>
              <button
                class="hg-op hg-del"
                :class="{ confirm: confirmDel[`${run.stamp}:${img}`] }"
                :title="confirmDel[`${run.stamp}:${img}`] ? t('gallery.delConfirmTitle') : t('gallery.delImage')"
                @click="remove(run, img)"
              >
                {{ confirmDel[`${run.stamp}:${img}`] ? '确认?' : '🗑' }}
              </button>
            </div>
          </div>
        </div>
      </div>
      <div v-if="visibleCount < filteredRuns.length" ref="sentinelRef" class="hg-sentinel"></div>
    </div>

    <LogModal v-model="logVisible" :task="logTask" :task-id="logTaskId" />
  </div>
</template>

<style scoped>
.history-gallery {
  display: flex;
  flex-direction: column;
  min-height: 0;
  height: 100%;
}
.hg-head {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-bottom: 8px;
  flex-shrink: 0;
}
.hg-head-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.hg-head-left {
  display: flex;
  align-items: center;
  gap: 8px;
}
.hg-title {
  font-size: 14px;
  font-weight: 600;
}
.hg-filters {
  display: flex;
  align-items: center;
  gap: 8px;
}
.hg-model-select {
  flex: none;
  width: 150px;
}
.hg-keyword {
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid var(--border);
  border-radius: 8px;
  color: var(--text);
  font-size: 12px;
  padding: 4px 8px;
  flex: 1;
  min-width: 0;
}
.hg-count {
  font-size: 12px;
  color: var(--text-faint);
  background: rgba(255, 255, 255, 0.06);
  border-radius: 10px;
  padding: 1px 8px;
}
.hg-sentinel {
  height: 1px;
}
.btn-sm {
  padding: 4px 10px;
  font-size: 12px;
}
.hg-empty {
  color: var(--text-faint);
  font-size: 13px;
  padding: 16px 0;
  text-align: center;
}
.hg-list {
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding-right: 4px;
}
.hg-run {
  padding: 6px 0;
  border-top: 1px solid var(--border);
}
.hg-item {
  display: flex;
  gap: 12px;
  height: 128px;
  padding: 8px 6px;
  border-radius: 10px;
  cursor: pointer;
  transition: background 0.15s;
  align-items: stretch;
  overflow: hidden;
  box-sizing: border-box;
}
.hg-item:hover {
  background: rgba(255, 255, 255, 0.04);
}
.hg-item.selected {
  background: var(--primary-soft);
}
.hg-thumb {
  width: 88px;
  height: 112px; /* hg-item 128px - 上下 padding 16px，显式高度保证内部 1fr/百分比可用 */
  flex-shrink: 0;
  align-self: stretch;
  border-radius: 8px;
  overflow: hidden;
  border: 1px solid var(--border);
  background: var(--bg-elev);
}
.hg-thumb.dual {
  display: flex;
  align-items: stretch;
}
/* 右侧结果图（dual 直接子 img） */
.hg-thumb.dual > img {
  flex: 1;
  min-width: 0;
  width: auto;
  object-fit: contain;
  align-self: stretch;
  background: #000;
}
.hg-thumb-sep {
  width: 2px;
  flex-shrink: 0;
  background: var(--border-strong);
}
/* 多图融合素材网格（左半）：flex 竖直等分，高度由内联样式显式指定，contain 显示全图 */
.hg-src-grid {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 1px;
  padding: 1px;
  box-sizing: border-box;
  position: relative;
  overflow: hidden;
}
.hg-src-grid.many {
  flex-direction: row;
  flex-wrap: wrap;
}
.hg-src-grid img {
  width: 100%;
  flex-shrink: 0;
  object-fit: contain;
  display: block;
  background: #000;
}
.hg-src-grid.many img {
  width: 50%;
}
.hg-src-count {
  position: absolute;
  top: 3px;
  right: 3px;
  z-index: 2;
  padding: 0 5px;
  border-radius: 6px;
  background: rgba(15, 20, 25, 0.65);
  color: #fff;
  font-size: 10px;
  line-height: 16px;
  pointer-events: none;
}
/* 单图缩略图 */
.hg-thumb:not(.dual) img {
  width: 100%;
  height: 100%;
  object-fit: contain;
  display: block;
  background: #000;
}
.hg-media {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
  background: #000;
}
.hg-thumb.dual .hg-media {
  flex: 1;
  min-width: 0;
  width: auto;
  object-fit: cover;
}
/* 音频卡片：隐藏原生控件，仅播放/暂停图标 + 时长 */
.audio-thumb {
  position: relative;
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #000;
  cursor: pointer;
}
.audio-thumb audio {
  display: none;
}
.audio-play-icon {
  width: 38px;
  height: 38px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--gradient-brand);
  color: #fff;
  font-size: 15px;
  flex-shrink: 0;
}
.audio-thumb.playing .audio-play-icon {
  background: rgba(255, 255, 255, 0.16);
  border: 1px solid var(--glass-border);
}
.audio-dur {
  position: absolute;
  bottom: 6px;
  right: 6px;
  font-size: 11px;
  color: #fff;
  background: rgba(0, 0, 0, 0.55);
  padding: 1px 6px;
  border-radius: 6px;
  font-variant-numeric: tabular-nums;
}
.hg-item-live {
  opacity: 1;
}
.hg-item-live .hg-thumb {
  border: none;
  background: transparent;
}
.hg-thumb-ph {
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  background: linear-gradient(160deg, rgba(59, 130, 246, 0.08), rgba(139, 92, 246, 0.1));
  border: 1px dashed var(--border-strong);
  border-radius: 8px;
  box-sizing: border-box;
}
.hg-thumb-ph .ph-status {
  font-size: 11px;
  color: var(--primary);
  font-weight: 600;
  white-space: nowrap;
}
.hg-thumb-ph .ph-bar {
  width: 70%;
  height: 4px;
  border-radius: 4px;
  background: rgba(59, 130, 246, 0.15);
  overflow: hidden;
}
.hg-thumb-ph .ph-bar-fill {
  height: 100%;
  border-radius: 4px;
  background: var(--primary);
  transition: width 0.6s ease;
}
.hg-live-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 24px;
  padding: 0 10px;
  border-radius: 999px;
  background: rgba(245, 158, 11, 0.12);
  border: 1px solid rgba(245, 158, 11, 0.4);
  color: #d97706;
  font-size: 11.5px;
  font-weight: 600;
}
.hg-live-badge::first-letter {
  color: inherit;
}
.hg-thumb-ph .ph-error {
  width: 80%;
  font-size: 11px;
  color: var(--danger);
  text-align: center;
  line-height: 1.4;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.hg-item-live.is-terminal .hg-thumb-ph {
  background: linear-gradient(160deg, rgba(239, 68, 68, 0.06), rgba(92, 106, 120, 0.08));
}
.hg-live-badge.failed {
  background: rgba(239, 68, 68, 0.12);
  border-color: rgba(239, 68, 68, 0.4);
  color: var(--danger);
}
.hg-live-badge.cancelled {
  background: rgba(92, 106, 120, 0.14);
  border-color: rgba(92, 106, 120, 0.4);
  color: var(--text-dim);
}
.hg-item-live.is-failed {
  border-left: 2px solid var(--danger);
}
.hg-info {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
  justify-content: space-between;
}
.hg-info-top {
  display: flex;
  justify-content: flex-start;
  align-items: baseline;
  font-size: 12px;
  color: var(--text-dim);
}
.hg-stamp {
  font-size: 11px;
}
.hg-date {
  font-size: 11px;
  color: var(--text-faint);
}
.hg-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 11px;
  color: var(--text-dim);
  overflow: hidden;
}
.hg-meta-parts {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.hg-dur {
  flex-shrink: 0;
  color: var(--primary);
  font-weight: 600;
}
.hg-engine {
  display: flex;
  align-items: center;
  gap: 6px;
}
.hg-engine-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 10.5px;
  background: rgba(64, 169, 124, 0.12);
  border: 1px solid rgba(64, 169, 124, 0.35);
  color: #1F7A4D;
  font-weight: 600;
  line-height: 1.5;
}
.hg-caption {
  font-size: 11.5px;
  color: var(--text-faint);
  overflow: hidden;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  line-height: 1.45;
}
.hg-caption-sub {
  color: var(--text-dim);
  -webkit-line-clamp: 1;
}
.hg-ops {
  display: flex;
  gap: 4px;
  margin-top: auto;
  padding-top: 2px;
  flex-wrap: wrap;
}
.hg-op {
  height: 22px;
  min-width: 22px;
  padding: 0 5px;
  border-radius: 6px;
  border: 1px solid var(--border-strong);
  background: transparent;
  color: var(--text-dim);
  font-size: 11.5px;
  line-height: 1;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: background 0.15s, border-color 0.15s, transform 0.1s;
}
.hg-op:hover {
  background: var(--primary);
  border-color: var(--primary);
  color: #fff;
  transform: scale(1.05);
}
.hg-op.on {
  color: #f59e0b;
  border-color: rgba(245, 158, 11, 0.5);
}
.hg-op:disabled {
  opacity: 0.5;
  cursor: default;
}
.hg-op.hg-del {
  color: #ef4444;
  border-color: rgba(239, 68, 68, 0.4);
}
.hg-op.hg-del:hover {
  background: #ef4444;
  border-color: #ef4444;
  color: #fff;
}
.hg-op.hg-del.confirm {
  background: #ef4444;
  border-color: #ef4444;
  color: #fff;
}
.hg-op.hg-cancel {
  color: #ef4444;
  border-color: rgba(239, 68, 68, 0.4);
}
.hg-op.hg-cancel:hover:not(:disabled) {
  background: #ef4444;
  border-color: #ef4444;
  color: #fff;
}
.hg-op.hg-cancel:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

@media (max-width: 640px) {
  .history-gallery {
    height: auto;
  }
  .hg-list {
    overflow: visible;
    max-height: none;
  }
  .hg-filters {
    flex-wrap: wrap;
  }
  .hg-model-select {
    width: 120px;
  }
  .hg-item {
    height: auto;
    min-height: 104px;
  }
  .hg-thumb {
    width: 72px;
    height: auto;
  }
}
</style>
