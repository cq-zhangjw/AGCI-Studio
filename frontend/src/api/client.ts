// API 客户端：fetch 封装 + SSE 订阅

import type {
  CategoriesResponse,
  InstallStatus,
  ModelsResponse,
  NovelCharacter,
  NovelPresets,
  NovelSegment,
  NovelStats,
  NovelVoice,
  OutputsResponse,
  StatsResponse,
  TaskDetail,
  VoiceProfile,
} from '@/types'

export const API_BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? ''

export function assetUrl(path: string): string {
  if (!path) return ''
  if (path.startsWith('http')) return path
  return `${API_BASE}${path}`
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, init)
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`
    try {
      const body = await res.json()
      detail = body?.detail?.message ?? body?.detail ?? JSON.stringify(body)
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  return (await res.json()) as T
}

export function getJSON<T>(path: string): Promise<T> {
  return request<T>(path)
}

export function postJSON<T>(path: string, body: unknown): Promise<T> {
  return request<T>(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

export function postForm<T>(path: string, form: FormData): Promise<T> {
  return request<T>(path, { method: 'POST', body: form })
}

// ---- 具体接口 ----

export const api = {
  health: () => getJSON<{ status: string }>('/api/health'),
  models: () => getJSON<ModelsResponse>('/api/models'),
  categories: () => getJSON<CategoriesResponse>('/api/categories'),
  stats: (limit = 50) => getJSON<StatsResponse>(`/api/models/stats?limit=${limit}`),
  outputs: (limit = 30, pinned?: 0 | 1, category?: string, type?: string) =>
    getJSON<OutputsResponse>(
      `/api/outputs?limit=${limit}${pinned != null ? `&pinned=${pinned}` : ''}${category ? `&category=${category}` : ''}${type ? `&type=${type}` : ''}`,
    ),
  task: (id: string) => getJSON<TaskDetail>(`/api/tasks/${id}`),
  listPoses: (group?: string) =>
    getJSON<{ poses: Array<{ name: string; group: string; thumb_url: string }> }>(
      group ? `/api/poses?group=${encodeURIComponent(group)}` : '/api/poses',
    ),
  tasks: (limit = 20) => getJSON<{ tasks: TaskDetail[] }>(`/api/tasks?limit=${limit}`),
  submitTextToImage: (body: {
    prompt: string
    negative_prompt?: string
    model?: string
    category?: string
    width: number
    height: number
    num_inference_steps: number
    seed?: number | null
    guidance_scale?: number
    use_pe?: boolean
  }) => postJSON<{ task_id: string }>('/api/tasks/text-to-image', body),
  submitEdit: (form: FormData) => postForm<{ task_id: string }>('/api/tasks/edit', form),
  submitKoutu: (form: FormData) => postForm<{ task_id: string }>('/api/tasks/koutu', form),
  submitOutpaint: (form: FormData) => postForm<{ task_id: string }>('/api/tasks/outpaint', form),
  submitUpscale: (form: FormData) => postForm<{ task_id: string }>('/api/tasks/upscale', form),
  submitTextToVideo: (body: {
    prompt: string
    prompt_en?: string
    model?: string
    category?: string
    width: number
    height: number
    frames: number
    seconds?: number | null
    steps: number
    seed?: number | null
    ratio?: string
  }) => postJSON<{ task_id: string }>('/api/tasks/text-to-video', body),
  submitImageToVideo: (form: FormData) => postForm<{ task_id: string }>('/api/tasks/image-to-video', form),
  submitVideoMotion: (form: FormData) => postForm<{ task_id: string }>('/api/tasks/video-motion', form),
  submitTextToSpeech: (body: {
    prompt: string
    model?: string
    category?: string
    lang: string
    speaker?: string | null
    instruct?: string | null
    voice_id?: string | null
    temp: number
    seed?: number | null
    top_k: number
    top_p: number
    rep_pen: number
  }) => postJSON<{ task_id: string }>('/api/tasks/text-to-speech', body),
  submitVoiceDesign: (body: {
    prompt: string
    model?: string
    category?: string
    lang: string
    instruct: string
    temp: number
    seed?: number | null
    top_k: number
    top_p: number
    rep_pen: number
  }) => postJSON<{ task_id: string }>('/api/tasks/voice-design', body),
  submitVoiceClone: (form: FormData) => postForm<{ task_id: string }>('/api/tasks/voice-clone', form),
  listVoices: () => getJSON<{ voices: VoiceProfile[] }>('/api/voices'),
  saveVoice: (body: { name: string; source_stamp: string; source_file: string; instruct?: string | null; source_text?: string | null; lang?: string | null }) =>
    postJSON<VoiceProfile>('/api/voices', body),
  deleteVoice: (id: string) => request<{ ok: boolean }>(`/api/voices/${id}`, { method: 'DELETE' }),
  optimizePrompt: (body: { prompt: string; target_model?: string; layout?: boolean }) =>
    postJSON<{
      original: string
      optimized: string
      elapsed_seconds: number
      model: string
      model_load_seconds?: number
      layout?: boolean
    }>('/api/prompt/optimize', body),
  randomPrompt: (body: { category?: string; style?: string; with_text?: boolean; target_model?: string; count?: number }) =>
    postJSON<{
      items: {
        prompt: string
        negative_prompt: string | null
        warnings: string[]
        elapsed_seconds: number
        category: string
        with_text: boolean
        model: string
      }[]
    }>('/api/prompt/random', body),
  translatePrompt: (body: { prompt: string }) =>
    postJSON<{
      translated: string
      elapsed_seconds: number
      model: string
      model_load_seconds?: number
    }>('/api/prompt/translate', body),
  pinImage: (stamp: string, image: string) => postJSON<{ ok: boolean }>('/api/gallery/pin', { stamp, image }),
  unpinImage: (stamp: string, image: string) =>
    postJSON<{ ok: boolean }>('/api/gallery/unpin', { stamp, image }),
  setCategory: (stamp: string, category: string) =>
    postJSON<{ ok: boolean }>('/api/gallery/category', { stamp, category }),
  deleteImage: (stamp: string, image: string) =>
    request<{ ok: boolean }>(`/api/gallery/${stamp}/${encodeURIComponent(image)}`, { method: 'DELETE' }),
  deleteTask: (id: string) => request<{ ok: boolean }>(`/api/tasks/${id}`, { method: 'DELETE' }),

  /** 单批次运行记录（历史记录兜底日志：参数 + 产物清单） */
  outputLog: (stamp: string) =>
    getJSON<{ stamp: string; lines: string[] }>(`/api/outputs/${encodeURIComponent(stamp)}/log`),

  // ---- 一键环境配置 ----
  setupCheck: (key: string) =>
    getJSON<{ key: string; label: string; kind: string; ready: boolean; missing: string[] }>(
      `/api/setup/check?key=${encodeURIComponent(key)}`,
    ),
  setupStatus: () => getJSON<{ groups: Array<{ key: string; label: string; ready: boolean; missing: string[] }> }>('/api/setup/status'),
  setupInstall: (key: string) => postJSON<{ install_id: string }>('/api/setup/install', { key }),
  setupInstallStatus: (installId: string) => getJSON<InstallStatus>(`/api/setup/install/${installId}`),

  // ---- 小说配音 ----
  novelPresets: () => getJSON<NovelPresets>('/api/novel/presets'),
  novelAnalyze: (body: {
    text: string
    max_chars?: number
    temperature?: number
    character_hint?: number
    include_narrator?: boolean
    voice_strategy?: 'preset' | 'design'
    lang?: string
  }) => postJSON<{ characters: NovelCharacter[]; stats: NovelStats; warnings: string[] }>('/api/novel/analyze', body),
  novelSplit: (body: {
    text: string
    characters: NovelCharacter[]
    unit?: 'sentence' | 'clause' | 'paragraph'
    max_chars?: number
    keep_quotes?: boolean
    drop_narration?: boolean
    merge_same_speaker?: boolean
  }) => postJSON<{ segments: NovelSegment[]; stats: NovelStats; warnings: string[] }>('/api/novel/split', body),
  novelPreview: (body: { text: string; voice: NovelVoice; temp?: number; seed?: number | null }) =>
    postJSON<{ task_id: string; status: string }>('/api/novel/preview', body),
  novelDub: (body: {
    title: string
    characters: NovelCharacter[]
    segments: NovelSegment[]
    settings: Record<string, unknown>
  }) => postJSON<{ task_id: string; status: string }>('/api/novel/dub', body),
  novelEstimate: (body: {
    title?: string
    characters: NovelCharacter[]
    segments: NovelSegment[]
    settings?: Record<string, unknown>
  }) => postJSON<{
    total_chars: number
    segment_count: number
    audio_seconds: number
    compute_seconds: number
    batches: number
  }>('/api/novel/estimate', body),
}

// ---- SSE ----

export type SseHandlers = {
  onProgress?: (d: {
    step: number
    total: number
    percent: number
    phase: string
    status: string
    preview_url?: string | null
  }) => void
  onStatus?: (d: {
    status: string
    outputs: string[]
    elapsed_seconds?: number | null
    steps_per_second?: number | null
    model_load_seconds?: number | null
    error?: string | null
  }) => void
  onDone?: (d: { task_id: string }) => void
  onError?: (e: Event) => void
}

export function subscribeTask(taskId: string, handlers: SseHandlers): EventSource {
  const es = new EventSource(`${API_BASE}/api/tasks/${taskId}/events`)
  if (handlers.onProgress) es.addEventListener('progress', (e) => handlers.onProgress!(JSON.parse((e as MessageEvent).data)))
  if (handlers.onStatus) es.addEventListener('status', (e) => handlers.onStatus!(JSON.parse((e as MessageEvent).data)))
  if (handlers.onDone) es.addEventListener('done', (e) => handlers.onDone!(JSON.parse((e as MessageEvent).data)))
  if (handlers.onError) es.onerror = handlers.onError
  return es
}
