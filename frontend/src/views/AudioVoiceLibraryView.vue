<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api, assetUrl } from '@/api/client'
import type { VoiceProfile } from '@/types'

const voices = ref<VoiceProfile[]>([])
const loading = ref(false)
const error = ref('')
const busyId = ref('')
const delConfirm = ref<Record<string, boolean>>({})

// ---- 音频播放：图标 toggle，同时只播一个 ----
const audioMap = new Map<string, HTMLAudioElement>()
const playingUrl = ref('')
const durations = ref<Record<string, number>>({})

function fmtDate(iso: string): string {
  if (!iso) return ''
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}/${p(d.getMonth() + 1)}/${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

function fmtClock(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return '--:--'
  const m = Math.floor(sec / 60)
  const s = Math.floor(sec % 60)
  return `${m}:${String(s).padStart(2, '0')}`
}

function previewUrl(v: VoiceProfile): string {
  return assetUrl(v.preview_url || '')
}

function onAudioRef(el: unknown, url: string) {
  if (el instanceof HTMLAudioElement) audioMap.set(url, el)
  else audioMap.delete(url)
}

function onAudioMeta(url: string, ev: Event) {
  const a = ev.target as HTMLAudioElement
  if (Number.isFinite(a.duration)) durations.value[url] = a.duration
}

function onAudioEnded(url: string) {
  if (playingUrl.value === url) playingUrl.value = ''
}

function toggle(url: string, ev: Event) {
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

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await api.listVoices()
    voices.value = res.voices || []
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    loading.value = false
  }
}

async function remove(v: VoiceProfile) {
  if (!delConfirm.value[v.id]) {
    delConfirm.value[v.id] = true
    window.setTimeout(() => {
      delConfirm.value[v.id] = false
    }, 2500)
    return
  }
  busyId.value = v.id
  try {
    await api.deleteVoice(v.id)
    if (playingUrl.value === previewUrl(v)) playingUrl.value = ''
    voices.value = voices.value.filter((x) => x.id !== v.id)
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busyId.value = ''
    delConfirm.value[v.id] = false
  }
}

onMounted(load)
</script>

<template>
  <div class="voice-lib">
    <div class="lib-head">
      <div>
        <h2 class="lib-title">我的音色库</h2>
        <p class="lib-sub">由「音色设计」保存的音色，可在文本朗读的「我的音色」中选用。</p>
      </div>
      <button class="btn btn-secondary" :disabled="loading" @click="load">刷新</button>
    </div>

    <div v-if="error" class="error">{{ error }}</div>

    <div v-if="loading && voices.length === 0" class="lib-empty">加载中…</div>
    <div v-else-if="voices.length === 0" class="lib-empty">
      还没有保存音色，可先到「音色设计」生成并点 💾 保存。
    </div>

    <div v-else class="voice-grid">
      <div v-for="v in voices" :key="v.id" class="voice-card">
        <audio
          :ref="(el) => onAudioRef(el, previewUrl(v))"
          :src="previewUrl(v)"
          preload="metadata"
          @loadedmetadata="onAudioMeta(previewUrl(v), $event)"
          @ended="onAudioEnded(previewUrl(v))"
        />
        <div class="card-top">
          <button
            class="play-btn"
            :class="{ playing: playingUrl === previewUrl(v) }"
            :title="playingUrl === previewUrl(v) ? '暂停' : '播放'"
            @click="toggle(previewUrl(v), $event)"
          >
            {{ playingUrl === previewUrl(v) ? '⏸' : '▶' }}
          </button>
          <span class="dur">{{ fmtClock(durations[previewUrl(v)] ?? NaN) }}</span>
          <button
            class="del-btn"
            :class="{ confirm: delConfirm[v.id] }"
            :disabled="busyId === v.id"
            :title="delConfirm[v.id] ? '再次点击确认删除' : '删除音色'"
            @click="remove(v)"
          >
            {{ delConfirm[v.id] ? '确认?' : '🗑' }}
          </button>
        </div>

        <div class="voice-main">
          <div class="voice-name" :title="v.name">{{ v.name }}</div>
          <div v-if="v.source_text" class="voice-line">
            <span class="line-label">朗读</span>
            <span class="line-text" :title="v.source_text">{{ v.source_text }}</span>
          </div>
          <div v-if="v.instruct" class="voice-line">
            <span class="line-label">描述</span>
            <span class="line-text" :title="v.instruct">{{ v.instruct }}</span>
          </div>
          <div class="voice-meta">
            <span class="meta-time">{{ fmtDate(v.created_at) }}</span>
            <span v-if="v.lang" class="meta-lang">{{ v.lang }}</span>
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.voice-lib {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.lib-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}
.lib-title {
  margin: 0 0 4px;
  font-size: 15px;
}
.lib-sub {
  margin: 0;
  font-size: 12px;
  color: var(--text-faint);
}
.error {
  color: var(--danger);
  font-size: 12px;
}
.lib-empty {
  padding: 48px 16px;
  text-align: center;
  font-size: 13px;
  color: var(--text-faint);
  border: 1px dashed var(--border-strong);
  border-radius: var(--radius);
}
.voice-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
}
@media (max-width: 1100px) {
  .voice-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 720px) {
  .voice-grid {
    grid-template-columns: 1fr;
  }
}
.voice-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--panel);
}
.card-top {
  display: flex;
  align-items: center;
  gap: 10px;
}
.play-btn {
  width: 38px;
  height: 38px;
  border-radius: 50%;
  border: 1px solid var(--glass-border);
  background: var(--primary-soft);
  color: #fff;
  font-size: 14px;
  line-height: 1;
  cursor: pointer;
  flex-shrink: 0;
}
.play-btn.playing {
  background: var(--gradient-brand);
  border-color: transparent;
}
.dur {
  font-size: 12px;
  font-family: var(--font-mono);
  color: var(--text-dim);
  flex: 1;
}
.voice-main {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.voice-name {
  font-size: 14px;
  font-weight: 600;
  color: var(--text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.voice-line {
  display: flex;
  gap: 6px;
  font-size: 12px;
  color: var(--text-dim);
  min-width: 0;
}
.line-label {
  flex-shrink: 0;
  color: var(--text-faint);
}
.line-text {
  flex: 1;
  min-width: 0;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.voice-meta {
  display: flex;
  gap: 10px;
  font-size: 11.5px;
  color: var(--text-faint);
  margin-top: 2px;
}
.meta-lang {
  font-family: var(--font-mono);
}
.del-btn {
  width: 30px;
  height: 30px;
  border-radius: 8px;
  border: 1px solid var(--glass-border);
  background: transparent;
  color: var(--text-dim);
  font-size: 13px;
  cursor: pointer;
  flex-shrink: 0;
}
.del-btn:hover {
  background: rgba(239, 68, 68, 0.12);
  color: var(--danger);
  border-color: rgba(239, 68, 68, 0.4);
}
.del-btn.confirm {
  background: var(--danger);
  color: #fff;
  border-color: transparent;
}
</style>
