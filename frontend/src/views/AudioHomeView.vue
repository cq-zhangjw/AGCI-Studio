<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api, assetUrl } from '@/api/client'
import { downloadImage } from '@/utils/download'
import { useReuseStore } from '@/stores/reuse'
import type { GalleryItem } from '@/types'

const router = useRouter()
const reuse = useReuseStore()

const items = ref<GalleryItem[]>([])
const loading = ref(false)
const activeFilter = ref('all')
const lightboxIndex = ref<number | null>(null)
const delConfirm = ref<Record<string, boolean>>({})

const FILTERS = [
  { id: 'all', label: '全部作品' },
  { id: 'work', label: '工作' },
  { id: 'portrait', label: '人物' },
  { id: 'food', label: '美食' },
  { id: 'anime', label: '动漫' },
  { id: 'design', label: '设计' },
]

const CATEGORY_LABELS: Record<string, string> = Object.fromEntries(
  FILTERS.filter((f) => f.id !== 'all').map((f) => [f.id, f.label]),
)

const AUDIO_TYPES = 'text-to-speech,voice-design,voice-clone'

const filtered = computed(() => {
  let list = items.value
  if (activeFilter.value !== 'all') list = list.filter((it) => it.category === activeFilter.value)
  return list
})

const stats = ref({ total: 0, models: 1 })

function typeLabel(t?: string | null): string {
  const map: Record<string, string> = {
    'text-to-speech': '文本朗读',
    'voice-design': '音色设计',
    'voice-clone': '音色克隆',
  }
  return t ? (map[t] ?? t) : ''
}

function metaLabel(p?: Record<string, any> | null): string[] {
  if (!p) return []
  const parts: string[] = []
  if (p.lang) parts.push(String(p.lang))
  if (p.speaker) parts.push(String(p.speaker))
  if (p.output_size) parts.push(String(p.output_size))
  return parts
}

function imgNameOf(it: GalleryItem): string {
  return it.url.split('/').pop()?.split('?')[0] ?? ''
}

async function load() {
  loading.value = true
  try {
    const out = await api.outputs(500, 1, activeFilter.value === 'all' ? undefined : activeFilter.value, AUDIO_TYPES)
    const list: GalleryItem[] = []
    for (const run of out.runs) {
      for (const img of run.images) {
        list.push({
          url: `${assetUrl(`${run.path}/${img}`)}?t=${run.stamp}`,
          prompt: run.prompt,
          stamp: run.stamp,
          created_at: run.created_at,
          model: 'qwen3-tts',
          type: run.type ?? null,
          status: null,
          params: run.params ?? null,
          category: run.category ?? null,
        })
      }
    }
    items.value = list
    stats.value.total = out.total != null ? out.total : list.length
  } finally {
    loading.value = false
  }
}

// ---- 卡片音频：图标 toggle 播放/暂停 + 时长（同时只播一个）----
const homeAudioMap = new Map<string, HTMLAudioElement>()
const playingUrl = ref('')
const homeDurations = ref<Record<string, number>>({})

function onHomeAudioRef(el: unknown, url: string) {
  if (el instanceof HTMLAudioElement) homeAudioMap.set(url, el)
  else homeAudioMap.delete(url)
}
function onHomeAudioMeta(url: string, ev: Event) {
  const a = ev.target as HTMLAudioElement
  if (Number.isFinite(a.duration)) homeDurations.value[url] = a.duration
}
function onHomeAudioEnded(url: string) {
  if (playingUrl.value === url) playingUrl.value = ''
}
function fmtHomeClock(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return ''
  const m = Math.floor(sec / 60)
  const s = Math.floor(sec % 60)
  return `${m}:${String(s).padStart(2, '0')}`
}
function toggleHomeAudio(url: string, ev: Event) {
  ev.stopPropagation()
  const el = homeAudioMap.get(url)
  if (!el) return
  if (playingUrl.value === url) {
    el.pause()
    playingUrl.value = ''
    return
  }
  for (const [k, a] of homeAudioMap) {
    if (k !== url) a.pause()
  }
  playingUrl.value = url
  void el.play()
}

function openLightbox(idx: number) {
  lightboxIndex.value = idx
}
function closeLightbox() {
  lightboxIndex.value = null
}
function stepLightbox(dir: 1 | -1) {
  const n = filtered.value.length
  if (!n) return
  const cur = lightboxIndex.value ?? 0
  lightboxIndex.value = (cur + dir + n) % n
}

async function doDelete(it: GalleryItem) {
  const name = imgNameOf(it)
  const key = `${it.stamp}:${name}`
  if (!delConfirm.value[key]) {
    delConfirm.value[key] = true
    window.setTimeout(() => (delConfirm.value[key] = false), 2500)
    return
  }
  try {
    await api.deleteImage(it.stamp, name)
    items.value = items.value.filter((x) => !(x.stamp === it.stamp && imgNameOf(x) === name))
  } catch {
    /* ignore */
  }
}

function doReuse(it: GalleryItem) {
  reuse.setPending(it.type ?? 'text-to-speech', (it.params as Record<string, any>) ?? {})
  const routeMap: Record<string, string> = {
    'voice-design': '/workspace/audio/voice-design',
    'voice-clone': '/workspace/audio/voice-clone',
    'text-to-speech': '/workspace/audio/text-to-speech',
  }
  router.push(routeMap[it.type ?? ''] ?? '/workspace/audio/text-to-speech')
}

onMounted(load)
</script>

<template>
  <div class="home">
    <section class="hero">
      <div class="hero-grid" aria-hidden="true" />
      <div class="hero-glow glow-a" aria-hidden="true" />
      <div class="hero-glow glow-b" aria-hidden="true" />
      <div class="hero-inner">
        <h1 class="hero-title">AI 音频创作平台</h1>
        <p class="hero-sub">文本朗读、音色设计、音色克隆，本地 Qwen3-TTS 推理，语音一键生成</p>
        <div class="hero-stats">
          <div class="stat-chip glass">
            <span class="stat-num mono">{{ stats.total }}</span>
            <span class="stat-label">作品</span>
          </div>
          <div class="stat-chip glass">
            <span class="stat-num mono">{{ stats.models }}</span>
            <span class="stat-label">模型</span>
          </div>
        </div>
        <div class="hero-actions">
          <button class="cta-btn" @click="router.push('/workspace/audio/text-to-speech')">进入工作台</button>
          <button class="ghost-btn" @click="router.push('/workspace/audio/voice-clone')">音色克隆</button>
        </div>
      </div>
    </section>

    <div class="filter-bar">
      <button
        v-for="f in FILTERS"
        :key="f.id"
        class="chip"
        :class="{ active: activeFilter === f.id }"
        @click="activeFilter = f.id"
      >
        {{ f.label }}
      </button>
      <button class="chip chip-refresh" :disabled="loading" @click="load">刷新</button>
    </div>

    <section v-if="loading && !items.length" class="masonry">
      <div v-for="ci in 4" :key="ci" class="mcol">
        <div v-for="i in 2" :key="i" class="card skeleton"></div>
      </div>
    </section>

    <section v-else-if="!filtered.length" class="empty">
      <p>暂无音频作品，去工作台生成第一条吧</p>
      <button class="cta-btn" @click="router.push('/workspace/audio/text-to-speech')">开始创作</button>
    </section>

    <section v-else class="masonry">
      <div v-for="(it, idx) in filtered" :key="`${it.stamp}:${imgNameOf(it)}`" class="card">
        <div class="card-frame" @click="openLightbox(idx)">
          <div
            class="audio-card"
            :class="{ playing: playingUrl === it.url }"
            @click="toggleHomeAudio(it.url, $event)"
          >
            <audio
              :ref="(el) => onHomeAudioRef(el, it.url)"
              :src="it.url"
              preload="metadata"
              @loadedmetadata="onHomeAudioMeta(it.url, $event)"
              @ended="onHomeAudioEnded(it.url)"
            />
            <span class="audio-play-icon">{{ playingUrl === it.url ? '⏸' : '▶' }}</span>
            <span class="audio-dur">{{ homeDurations[it.url] != null ? fmtHomeClock(homeDurations[it.url]) : '--:--' }}</span>
          </div>
        </div>
        <div class="card-info">
          <div class="card-prompt" :title="it.prompt">{{ it.prompt }}</div>
          <div class="card-meta">
            <span v-if="it.category && CATEGORY_LABELS[it.category]" class="meta-cat">{{ CATEGORY_LABELS[it.category] }}</span>
            <span v-if="it.type" class="meta-tag">{{ typeLabel(it.type) }}</span>
            <span v-for="m in metaLabel(it.params)" :key="m" class="meta-param mono">{{ m }}</span>
            <span class="meta-grow"></span>
            <button class="reuse-mini" title="一键复制参数去生成同款" @click.stop="doReuse(it)">✦ 做同款</button>
            <button class="dl-mini" title="下载音频" @click.stop="downloadImage(it.url, `speech_${it.stamp}.wav`)">⬇</button>
            <button
              class="del-mini"
              :class="{ 'del-confirm': delConfirm[`${it.stamp}:${imgNameOf(it)}`] }"
              :title="delConfirm[`${it.stamp}:${imgNameOf(it)}`] ? '再次点击确认删除' : '从主页删除该音频'"
              @click.stop="doDelete(it)"
            >
              {{ delConfirm[`${it.stamp}:${imgNameOf(it)}`] ? '确认删除' : '删除' }}
            </button>
          </div>
        </div>
      </div>
    </section>

    <Teleport to="body">
      <div v-if="lightboxIndex !== null" class="lightbox" @click.self="closeLightbox">
        <div class="lightbox-inner">
          <audio
            v-if="filtered[lightboxIndex]"
            :src="filtered[lightboxIndex].url"
            class="lightbox-media"
            controls
            preload="metadata"
          />
          <div class="lightbox-meta">
            <div class="lightbox-tags">
              <span v-if="filtered[lightboxIndex]?.type" class="meta-tag">{{ typeLabel(filtered[lightboxIndex]?.type ?? null) }}</span>
              <span class="mono stamp">{{ filtered[lightboxIndex]?.stamp }}</span>
            </div>
            <p class="lightbox-prompt">{{ filtered[lightboxIndex]?.prompt }}</p>
          </div>
          <button class="lb-close" @click="closeLightbox">✕</button>
          <button class="lb-prev" @click="stepLightbox(-1)">‹</button>
          <button class="lb-next" @click="stepLightbox(1)">›</button>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.home {
  display: flex;
  flex-direction: column;
  gap: 24px;
  align-self: flex-start;
  width: 100%;
  box-sizing: border-box;
}
.hero {
  position: relative;
  flex-shrink: 0;
  height: 320px;
  padding: 52px 48px;
  overflow: hidden;
  border: 1px solid rgba(255, 255, 255, 0.1);
  background:
    radial-gradient(ellipse 70% 90% at 18% 8%, rgba(59, 130, 246, 0.3), transparent 62%),
    radial-gradient(ellipse 55% 75% at 85% 92%, rgba(139, 92, 246, 0.26), transparent 60%),
    linear-gradient(160deg, #141b26 0%, #0f1419 100%);
}
.hero ~ * {
  padding: 0 20px;
}
.hero-grid {
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(var(--grid-line) 1px, transparent 1px),
    linear-gradient(90deg, var(--grid-line) 1px, transparent 1px);
  background-size: 44px 44px;
  mask-image: radial-gradient(ellipse 80% 70% at 50% 20%, #000 30%, transparent 78%);
  -webkit-mask-image: radial-gradient(ellipse 80% 70% at 50% 20%, #000 30%, transparent 78%);
}
.hero-glow {
  position: absolute;
  border-radius: 50%;
  filter: blur(70px);
  opacity: 0.5;
  pointer-events: none;
}
.glow-a {
  width: 300px;
  height: 300px;
  left: -60px;
  top: -80px;
  background: rgba(59, 130, 246, 0.4);
}
.glow-b {
  width: 260px;
  height: 260px;
  right: 8%;
  bottom: -90px;
  background: rgba(139, 92, 246, 0.42);
}
.hero-inner {
  position: relative;
  z-index: 1;
  max-width: 720px;
  height: 100%;
  display: flex;
  flex-direction: column;
  justify-content: center;
}
.hero-title {
  margin: 0 0 14px;
  font-size: 42px;
  font-weight: 800;
  letter-spacing: 0.5px;
  line-height: 1.15;
  color: #fff;
}
.hero-sub {
  margin: 0 0 26px;
  font-size: 15px;
  color: var(--text-dim);
}
.hero-stats {
  display: flex;
  gap: 14px;
  margin-bottom: 28px;
}
.glass {
  background: var(--glass-bg);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  border: 1px solid var(--glass-border);
}
.stat-chip {
  display: flex;
  align-items: baseline;
  gap: 8px;
  padding: 10px 18px;
  border-radius: 999px;
}
.stat-num {
  font-size: 19px;
  font-weight: 700;
  color: #fff;
}
.stat-label {
  font-size: 12px;
  color: var(--text-faint);
}
.hero-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}
.cta-btn {
  padding: 11px 24px;
  border: none;
  border-radius: 999px;
  background: var(--gradient-brand);
  color: #fff;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  box-shadow: 0 6px 20px rgba(99, 102, 241, 0.4);
}
.ghost-btn {
  padding: 11px 22px;
  border-radius: 999px;
  border: 1px solid var(--glass-border);
  background: var(--glass-bg);
  color: var(--text);
  font-size: 14px;
  cursor: pointer;
}
.filter-bar {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
}
.chip {
  padding: 7px 16px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--panel);
  color: var(--text-dim);
  font-size: 13px;
  cursor: pointer;
}
.chip.active {
  color: #fff;
  background: var(--gradient-brand);
  border-color: transparent;
}
.chip-refresh {
  margin-left: auto;
}
.masonry {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
  align-items: start;
}
.card {
  border-radius: var(--radius-lg);
  overflow: hidden;
  background: var(--bg-elev);
  border: 1px solid var(--border);
}
.card-frame {
  position: relative;
  background: #000;
  padding: 10px;
}
.audio-card {
  position: relative;
  width: 100%;
  height: 160px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #000;
  cursor: pointer;
}
.audio-card audio {
  display: none;
}
.audio-play-icon {
  width: 40px;
  height: 40px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--gradient-brand);
  color: #fff;
  font-size: 16px;
}
.audio-card.playing .audio-play-icon {
  background: rgba(255, 255, 255, 0.16);
  border: 1px solid var(--glass-border);
}
.audio-dur {
  position: absolute;
  bottom: 8px;
  right: 8px;
  font-size: 11px;
  color: #fff;
  background: rgba(0, 0, 0, 0.55);
  padding: 1px 6px;
  border-radius: 6px;
  font-variant-numeric: tabular-nums;
}
.card-info {
  padding: 12px 14px 14px;
}
.card-prompt {
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--text-dim);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  margin-bottom: 10px;
  min-height: 38px;
}
.card-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.meta-tag {
  flex-shrink: 0;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  color: #fff;
  background: var(--gradient-brand);
}
.meta-cat {
  font-size: 11px;
  color: #a5f3fc;
  background: rgba(6, 182, 212, 0.14);
  border: 1px solid rgba(6, 182, 212, 0.35);
  border-radius: 6px;
  padding: 2px 7px;
  white-space: nowrap;
}
.meta-param {
  font-size: 11px;
  color: var(--text-faint);
  background: var(--panel);
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 2px 7px;
  white-space: nowrap;
}
.meta-grow {
  flex: 1;
}
.reuse-mini,
.dl-mini {
  padding: 4px 10px;
  border: none;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  cursor: pointer;
  flex-shrink: 0;
}
.reuse-mini {
  background: var(--gradient-brand);
  color: #fff;
}
.dl-mini {
  border: 1px solid var(--border-strong);
  background: transparent;
  color: var(--text-dim);
}
.del-mini {
  padding: 4px 10px;
  border: 1px solid rgba(239, 68, 68, 0.45);
  border-radius: 999px;
  background: transparent;
  color: #ef4444;
  font-size: 11.5px;
  font-weight: 600;
  cursor: pointer;
  flex-shrink: 0;
}
.del-confirm {
  background: #ef4444 !important;
  border-color: #ef4444 !important;
  color: #fff !important;
}
.empty {
  text-align: center;
  padding: 80px 0;
  color: var(--text-faint);
  font-size: 14px;
}
.empty .cta-btn {
  margin-top: 16px;
}
.lightbox {
  position: fixed;
  inset: 0;
  z-index: 1000;
  background: rgba(4, 6, 12, 0.9);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 40px;
}
.lightbox-inner {
  position: relative;
  max-width: min(900px, 92vw);
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.lightbox-media {
  max-width: 100%;
  border-radius: var(--radius-lg);
  box-shadow: 0 24px 70px rgba(0, 0, 0, 0.65);
}
.lightbox-meta {
  padding: 12px 16px;
  border-radius: var(--radius-lg);
  background: var(--glass-bg);
  border: 1px solid var(--glass-border);
}
.lightbox-tags {
  display: flex;
  align-items: center;
  gap: 8px;
}
.lightbox-tags .stamp {
  color: var(--text-faint);
  font-size: 12px;
  margin-left: auto;
}
.lightbox-prompt {
  margin: 8px 0 0;
  font-size: 13px;
  line-height: 1.6;
  color: var(--text-dim);
}
.lb-close {
  position: absolute;
  top: -46px;
  right: 0;
  width: 34px;
  height: 34px;
  border-radius: 50%;
  border: 1px solid var(--glass-border);
  background: rgba(255, 255, 255, 0.07);
  color: #fff;
  cursor: pointer;
}
.lb-prev,
.lb-next {
  position: absolute;
  top: 50%;
  transform: translateY(-50%);
  width: 44px;
  height: 44px;
  border-radius: 50%;
  border: 1px solid var(--glass-border);
  background: rgba(255, 255, 255, 0.07);
  color: #fff;
  font-size: 26px;
  cursor: pointer;
}
.lb-prev {
  left: -64px;
}
.lb-next {
  right: -64px;
}
@media (max-width: 1280px) {
  .masonry {
    grid-template-columns: repeat(3, 1fr);
  }
}
@media (max-width: 900px) {
  .masonry {
    grid-template-columns: repeat(2, 1fr);
  }
}
@media (max-width: 640px) {
  .masonry {
    grid-template-columns: 1fr;
  }
}
</style>
