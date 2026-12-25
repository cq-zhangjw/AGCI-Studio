// 与后端 schemas.py 对齐的 TS 类型

export type TaskStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled'

export interface TaskProgress {
  step: number
  total: number
  percent: number
  phase: string
  preview_url?: string | null
}

export interface TaskDetail {
  id: string
  type: string
  status: TaskStatus
  progress: TaskProgress
  message: string
  model?: string | null
  prompt?: string | null
  params?: Record<string, any> | null
  outputs: string[]
  elapsed_seconds?: number | null
  steps_per_second?: number | null
  model_load_seconds?: number | null
  error?: string | null
  logs?: string[]
  created_at: string
  finished_at?: string | null
}

export interface StatRecord {
  id: string
  model: string
  elapsed_seconds?: number | null
  steps_per_second?: number | null
  model_load_seconds?: number | null
  created_at: string
  recordType?: string
}

export interface ModelInfo {
  id: string
  name: string
  status: 'ready' | 'loading' | 'loaded'
  loaded: boolean
  load_seconds?: number | null
  /** 模型 CLI 与组件是否已就位（依据后端文件检查） */
  ready?: boolean
  /** 一键配置对应的安装分组 key（默认与模型 id 一致） */
  install_key?: string
  /** 配置下发的默认采样步数（前端兜底用） */
  steps?: number | null
  /** 配置下发的默认 CFG（前端兜底用） */
  cfg?: number | null
}

/** 一键配置安装任务状态 */
export interface InstallStatus {
  id: string
  status: 'pending' | 'running' | 'succeeded' | 'failed'
  /** 当前阶段：cli / model / 空 */
  stage: string
  logs: string[]
  error?: string | null
  started_at?: string | null
  finished_at?: string | null
}

export interface GpuInfo {
  available: boolean
  name?: string | null
  total_mb?: number | null
  used_mb?: number | null
  /** 显存占用百分比（used/total） */
  percent?: number | null
  /** GPU 计算利用率（nvidia-smi utilization.gpu） */
  util?: number | null
  max_allocated_mb?: number | null
}

export interface CpuInfo {
  /** 占用百分比 0-100 */
  percent?: number | null
  /** 逻辑核数 */
  cores?: number | null
}

export interface MemoryInfo {
  total_mb?: number | null
  used_mb?: number | null
  percent?: number | null
}

export interface LastStats {
  elapsed_seconds?: number | null
  steps_per_second?: number | null
  model_load_seconds?: number | null
}

export interface ModelsResponse {
  models: ModelInfo[]
  gpu: GpuInfo
  cpu: CpuInfo
  memory: MemoryInfo
  last_stats: LastStats
}

export interface StatsResponse {
  stats: StatRecord[]
}

export interface OutputRun {
  stamp: string
  path: string
  images: string[]
  pinned: boolean[]
  prompt: string
  params: Record<string, string> | null
  category: string | null
  type?: string | null
  created_at: string
  source?: string
  /** 编辑/放大任务的原图素材列表（多图融合含多张 _input_original 系列） */
  sources?: string[]
  /** 进行中任务的占位引用（HistoryGallery 合并显示时设置） */
  task?: TaskDetail | null
  /** 作品对应的任务 ID（用于回看运行日志；历史遗留作品可能为空） */
  task_id?: string | null
  /** 图像精修标注存档（归一化框 + 描述 + 用户手写提示词） */
  marks?: {
    user?: string
    marks?: { x: number; y: number; w: number; h: number; text: string }[]
  } | null
}

export interface OutputsResponse {
  runs: OutputRun[]
  total?: number
}

/** 小说配音：角色音色映射（预设 / 音色设计 / 我的音色） */
export interface NovelVoice {
  mode: 'preset' | 'design' | 'clone'
  speaker?: string | null
  instruct?: string | null
  voice_id?: string | null
  lang?: string
}

/** 小说配音：角色 */
export interface NovelCharacter {
  id: string
  name: string
  aliases: string[]
  gender: string
  age: string
  persona: string
  narrator: boolean
  voice: NovelVoice
}

/** 小说配音：分段 */
export interface NovelSegment {
  id?: string | null
  speaker: string
  text: string
  kind: 'narration' | 'dialogue'
  emotion?: string
  pause_after_ms?: number | null
  chars?: number | null
}

export interface NovelStats {
  segment_count?: number
  total_chars?: number
  dialogue_count?: number
  narration_count?: number
  max_chars?: number
  source_chars?: number
  analyzed_chars?: number
  character_count?: number
  used_llm?: boolean
  distribution?: { id: string; name: string; segments: number }[]
}

export interface NovelPresets {
  speakers: { value: string; label: string }[]
  langs: string[]
  defaults: Record<string, number>
}

export type TaskType =
  | 'text-to-image'
  | 'edit'
  | 'koutu'
  | 'outpaint'
  | 'upscale'
  | 'upscale-folder'
  | 'text-to-video'
  | 'image-to-video'
  | 'video-motion'
  | 'video-upscale'
  | 'text-to-speech'
  | 'voice-design'
  | 'voice-clone'
  | 'novel-dub'

/** 视频产物扩展名（前端按扩展名识别 <video> 渲染） */
export const VIDEO_EXTENSIONS = ['.webm', '.mp4', '.mkv']

export function isVideoFile(name: string): boolean {
  const lower = name.toLowerCase()
  return VIDEO_EXTENSIONS.some((ext) => lower.endsWith(ext))
}

/** 音频产物扩展名（前端按扩展名识别 <audio> 渲染） */
export const AUDIO_EXTENSIONS = ['.wav', '.mp3', '.flac', '.ogg', '.m4a']

export function isAudioFile(name: string): boolean {
  const lower = name.toLowerCase()
  return AUDIO_EXTENSIONS.some((ext) => lower.endsWith(ext))
}

export interface GalleryItem {
  url: string
  prompt: string
  stamp: string
  created_at: string
  model?: string | null
  type?: string | null
  status?: string | null
  params?: Record<string, any> | null
  category?: string | null
}

/** 我的音色库条目（由音色设计产物沉淀） */
export interface VoiceProfile {
  id: string
  name: string
  source_stamp: string
  source_file: string
  instruct?: string
  source_text?: string
  lang?: string
  file?: string
  created_at: string
  preview_url?: string
}

/** 作品分类元数据（单一事实源 config/categories.json） */
export interface CategoryMeta {
  key: string
  label: string
  desc?: string
}

export interface CategoriesResponse {
  default: string
  categories: CategoryMeta[]
}
