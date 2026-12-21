<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api, assetUrl } from '@/api/client'
import { useTaskStore } from '@/stores/task'
import FieldGroup from '@/components/FieldGroup.vue'
import ParamNumberField from '@/components/ParamNumberField.vue'
import Badge from '@/components/Badge.vue'
import HistoryGallery from '@/components/HistoryGallery.vue'
import type { NovelCharacter, NovelSegment, NovelStats, OutputRun, VoiceProfile } from '@/types'

const store = useTaskStore()

// ---------- 通用 ----------
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

type CharRow = NovelCharacter & { aliasesText: string }

const speakers = ref<{ value: string; label: string }[]>([])
const voices = ref<VoiceProfile[]>([])
const LANG_LABELS: Record<string, string> = {
  chinese: '中文',
  english: '英语',
  japanese: '日语',
  korean: '韩语',
  german: '德语',
  french: '法语',
  italian: '意大利语',
  portuguese: '葡萄牙语',
  spanish: '西班牙语',
  russian: '俄语',
}

const langs = ref<{ value: string; label: string }[]>([
  { value: 'chinese', label: '中文' },
  { value: 'english', label: '英语' },
  { value: 'japanese', label: '日语' },
  { value: 'korean', label: '韩语' },
])

const step = ref(0)
const error = ref('')
const notices = ref<string[]>([])

const audioEl = ref<HTMLAudioElement | null>(null)
const playingKey = ref('')

function playUrl(url: string, key = 'main') {
  if (!url) return
  if (audioEl.value) {
    audioEl.value.src = assetUrl(url)
    playingKey.value = key
    void audioEl.value.play().catch(() => {})
  }
}

async function waitOutput(taskId: string, timeoutMs = 300000): Promise<string> {
  const t0 = Date.now()
  while (Date.now() - t0 < timeoutMs) {
    await sleep(1200)
    const d = await api.task(taskId)
    if (d.status === 'succeeded') return (d.outputs || [])[0] || ''
    if (d.status === 'failed' || d.status === 'cancelled')
      throw new Error(d.error || d.message || '任务失败')
  }
  throw new Error('试听超时（>5 分钟）')
}

// ---------- ① 角色分析 ----------
const text = ref('')
const characterHint = ref(6)
const analyzeChars = ref(6000)
const temperature = ref(0.4)
const voiceStrategy = ref<'preset' | 'design'>('preset')
const includeNarrator = ref(true)
const lang = ref('chinese')

const characters = ref<CharRow[]>([]);
const analyzeBusy = ref(false)
const analyzeStats = ref<NovelStats | null>(null)

function toRow(c: NovelCharacter): CharRow {
  return { ...c, aliasesText: (c.aliases || []).join('、'), voice: { ...c.voice } }
}

function fromRow(c: CharRow): NovelCharacter {
  const aliases = c.aliasesText
    .split(/[,，、/\s]+/)
    .map((s) => s.trim())
    .filter(Boolean)
  return {
    id: c.id,
    name: c.name || `角色${c.id}`,
    aliases,
    gender: c.gender,
    age: c.age,
    persona: c.persona,
    narrator: c.narrator,
    voice: c.voice,
  }
}

async function runAnalyze() {
  if (text.value.trim().length < 20) {
    error.value = '正文至少 20 字才能分析角色'
    return
  }
  error.value = ''
  notices.value = []
  analyzeBusy.value = true
  try {
    const res = await api.novelAnalyze({
      text: text.value,
      max_chars: analyzeChars.value,
      temperature: temperature.value,
      character_hint: characterHint.value,
      include_narrator: includeNarrator.value,
      voice_strategy: voiceStrategy.value,
      lang: lang.value,
    })
    characters.value = (res.characters || []).map(toRow)
    analyzeStats.value = res.stats
    notices.value = res.warnings || []
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    analyzeBusy.value = false
  }
}

function addCharacter() {
  const n = characters.value.length + 1
  characters.value.push(
    toRow({
      id: `c${Date.now().toString().slice(-4)}`,
      name: `角色${n}`,
      aliases: [],
      gender: 'female',
      age: '青年',
      persona: '',
      narrator: false,
      voice: { mode: 'preset', speaker: speakers.value[1]?.value || 'serena', lang: lang.value },
    }),
  )
}

function removeCharacter(c: CharRow) {
  if (c.narrator) return
  characters.value = characters.value.filter((x) => x.id !== c.id)
  // 该角色的分段回落到旁白
  const narr = narratorId.value
  segments.value.forEach((s) => {
    if (s.speaker === c.id) s.speaker = narr
  })
}

const narratorId = computed(() => characters.value.find((c) => c.narrator)?.id || characters.value[0]?.id || '')

const charById = computed<Record<string, CharRow>>(() => {
  const m: Record<string, CharRow> = {}
  for (const c of characters.value) m[c.id] = c
  return m
})

async function previewCharacter(c: CharRow) {
  const sample = '这是一段试听，用来确认音色是否适合这个角色。'
  await previewVoice(sample, c, `preview:${c.id}`)
}

async function previewSegment(s: NovelSegment, idx: number) {
  const c = charById.value[s.speaker]
  if (!c) return
  await previewVoice(s.text.slice(0, 200), c, `seg:${idx}`)
}

async function previewVoice(sample: string, c: CharRow, key: string) {
  error.value = ''
  playingKey.value = key
  try {
    const res = await api.novelPreview({
      text: sample,
      voice: c.voice,
      temp: dubSettings.value.temp,
      seed: dubSettings.value.seed,
    })
    const url = await waitOutput(res.task_id)
    playUrl(url, key)
  } catch (e) {
    error.value = `试听失败：${(e as Error).message}`
  } finally {
    playingKey.value = ''
  }
}

// ---------- ② 小说拆解 ----------
const unit = ref<'sentence' | 'clause' | 'paragraph'>('sentence')
const segMaxChars = ref(80)
const keepQuotes = ref(false)
const dropNarration = ref(false)
const mergeSame = ref(true)

const segments = ref<NovelSegment[]>([])
const splitStats = ref<NovelStats | null>(null)
const splitBusy = ref(false)

async function runSplit() {
  if (!characters.value.length) {
    error.value = '请先完成角色分析'
    return
  }
  error.value = ''
  splitBusy.value = true
  try {
    const res = await api.novelSplit({
      text: text.value,
      characters: characters.value.map(fromRow),
      unit: unit.value,
      max_chars: segMaxChars.value,
      keep_quotes: keepQuotes.value,
      drop_narration: dropNarration.value,
      merge_same_speaker: mergeSame.value,
    })
    segments.value = res.segments || []
    splitStats.value = res.stats
    notices.value = res.warnings || []
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    splitBusy.value = false
  }
}

function mergeUp(i: number) {
  if (i <= 0) return
  const cur = segments.value[i]
  const prev = segments.value[i - 1]
  prev.text = `${prev.text}${cur.text}`
  segments.value.splice(i, 1)
}

function splitSegment(i: number) {
  const seg = segments.value[i]
  const parts = seg.text
    .split(/(?<=[。！？!?…])/)
    .map((s) => s.trim())
    .filter(Boolean)
  if (parts.length < 2) return
  const rows: NovelSegment[] = parts.map((p) => ({ ...seg, text: p, id: null }))
  segments.value.splice(i, 1, ...rows)
}

// ---------- ③ 一键配音 ----------
const title = ref('未命名小说')
const dubSettings = ref({
  lang: 'chinese',
  pause_ms: 350,
  chapter_pause_ms: 900,
  batch_size: 12,
  keep_segments: true,
  temp: 0.7,
  seed: null as number | null,
  top_k: 50,
  top_p: 1.0,
  rep_pen: 1.05,
  category: 'work',
})
const showSampling = ref(false)
const dubTaskId = ref('')
const dubBusy = ref(false)
const estimate = ref<{ audio_seconds: number; compute_seconds: number; batches: number } | null>(null)

const dubTask = computed(() => (dubTaskId.value ? store.tasks[dubTaskId.value] : null))
const dubRunning = computed(() => {
  const s = dubTask.value?.status
  return s === 'queued' || s === 'running'
})
const dubOutputs = computed(() => dubTask.value?.outputs || [])
const mainOutput = computed(() => dubOutputs.value.find((o) => o.includes('dub_full')) || dubOutputs.value[0] || '')
const segOutputs = computed(() => dubOutputs.value.filter((o) => o.includes('seg_')))

async function refreshEstimate() {
  if (!segments.value.length || !characters.value.length) {
    estimate.value = null
    return
  }
  try {
    const r = await api.novelEstimate({
      title: title.value,
      characters: characters.value.map(fromRow),
      segments: segments.value,
      settings: { ...dubSettings.value },
    })
    estimate.value = { audio_seconds: r.audio_seconds, compute_seconds: r.compute_seconds, batches: r.batches }
  } catch {
    estimate.value = null
  }
}

let estTimer: ReturnType<typeof setTimeout> | null = null
watch(
  [step, segments, () => dubSettings.value.batch_size],
  () => {
    if (estTimer) clearTimeout(estTimer)
    estTimer = setTimeout(() => void refreshEstimate(), 400)
  },
  { deep: true },
)

async function runDub() {
  if (!segments.value.length) {
    error.value = '还没有分段，请先完成拆解'
    return
  }
  if (!characters.value.length) {
    error.value = '角色表为空'
    return
  }
  error.value = ''
  dubBusy.value = true
  try {
    const res = await api.novelDub({
      title: title.value || '未命名',
      characters: characters.value.map(fromRow),
      segments: segments.value,
      settings: { ...dubSettings.value },
    })
    dubTaskId.value = res.task_id
    store.track(res.task_id, 'novel-dub')
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    dubBusy.value = false
  }
}

// ---------- 历史回看 ----------
const historyRef = ref<InstanceType<typeof HistoryGallery> | null>(null)

async function findTaskByStamp(stamp: string) {
  const inStore = Object.values(store.tasks).find(
    (t) => t.type === 'novel-dub' && (t.outputs || []).some((o) => o.includes(stamp)),
  )
  if (inStore) return inStore
  try {
    const res = await api.tasks(200)
    return res.tasks.find((t) => t.type === 'novel-dub' && (t.outputs || []).some((o) => o.includes(stamp))) || null
  } catch {
    return null
  }
}

async function onHistorySelect(p: { url: string; stamp: string; path: string; image: string }) {
  const task = await findTaskByStamp(p.stamp)
  const params = (task?.params || {}) as Record<string, any>
  const fullTrack =
    (task?.outputs || []).find((o) => o.includes('dub_full')) || (task?.outputs || [])[0] || ''
  if (p.url) playUrl(`${p.path}/${p.image}`, p.stamp)
  else if (fullTrack) playUrl(fullTrack, p.stamp)
  if (params.characters?.length) {
    characters.value = (params.characters as NovelCharacter[]).map(toRow)
    if (params.segments?.length) segments.value = params.segments as NovelSegment[]
    if (params.settings) dubSettings.value = { ...dubSettings.value, ...params.settings }
    if (params.title) title.value = String(params.title)
    if (task) dubTaskId.value = task.id
    step.value = 2
  }
}

function onHistoryLoaded(runs: OutputRun[]) {
  // 只在用户点击历史时恢复，进入页面不自动套用旧脚本
  if (!runs.length && !dubTaskId.value) {
    /* 空历史：保持当前空态 */
  }
}

// ---------- 步骤切换 ----------
const canGoStep1 = computed(() => characters.value.length > 0)
const canGoStep2 = computed(() => canGoStep1.value && segments.value.length > 0)

const steps = computed(() => [
  { title: '角色分析', desc: '分配音色与人设', count: characters.value.length ? `${characters.value.length} 个角色` : '' },
  { title: '小说拆解', desc: '切句与说话人匹配', count: segments.value.length ? `${segments.value.length} 段` : '' },
  { title: '一键配音', desc: '分批合成与拼接', count: mainOutput.value ? '已生成' : '' },
])

function go(i: number) {
  if (i === 1 && !canGoStep1.value) return
  if (i === 2 && !canGoStep2.value) return
  step.value = i
}

// ---------- 初始化 ----------
onMounted(async () => {
  store.startPolling(3000)
  try {
    const p = await api.novelPresets()
    speakers.value = p.speakers || []
    if (p.langs?.length) {
      langs.value = p.langs.map((v) => ({ value: v, label: LANG_LABELS[v] || v }))
    }
    if (p.defaults) {
      if (p.defaults.max_chars) segMaxChars.value = Number(p.defaults.max_chars)
      if (p.defaults.pause_ms != null) dubSettings.value.pause_ms = Number(p.defaults.pause_ms)
      if (p.defaults.chapter_pause_ms != null) dubSettings.value.chapter_pause_ms = Number(p.defaults.chapter_pause_ms)
      if (p.defaults.batch_size) dubSettings.value.batch_size = Number(p.defaults.batch_size)
    }
  } catch {
    /* 预设失败不阻塞 */
  }
  try {
    const v = await api.listVoices()
    voices.value = v.voices || []
  } catch {
    voices.value = []
  }
})

onBeforeUnmount(() => {
  if (estTimer) clearTimeout(estTimer)
})

const totalChars = computed(() => segments.value.reduce((n, s) => n + (s.text || '').length, 0))
const dialogueCount = computed(() => segments.value.filter((s) => s.kind === 'dialogue').length)
</script>

<template>
  <div class="novel">
    <!-- 步进条 -->
    <div class="stepper card">
      <button
        v-for="(s, i) in steps"
        :key="i"
        class="step"
        :class="{ active: step === i, done: i < step }"
        @click="go(i)"
      >
        <span class="dot">{{ i < step ? '✓' : i + 1 }}</span>
        <span class="s-text">
          <b>{{ s.title }}</b>
          <em>{{ s.desc }}</em>
        </span>
        <span v-if="s.count" class="s-count">{{ s.count }}</span>
      </button>
    </div>

    <p v-if="error" class="alert danger">{{ error }}</p>
    <ul v-if="notices.length" class="alert warn">
      <li v-for="(w, i) in notices" :key="i">{{ w }}</li>
    </ul>

    <div class="workspace">
      <section class="panel card main">
        <!-- ========== ① 角色分析 ========== -->
        <template v-if="step === 0">
          <h2 class="panel-title">角色分析 <Badge type="idle" :dot="false">第一步</Badge></h2>

          <FieldGroup title="小说文本">
            <textarea
              v-model="text"
              rows="12"
              placeholder="粘贴小说正文（建议先取 3000–8000 字试跑）。支持引号对白、“X说/道”与后置动作描写。"
            />
            <div class="hint-row">
              <span>{{ text.length }} 字</span>
              <span>取样上限 {{ analyzeChars }} 字 · 超出部分只分析前段</span>
            </div>
          </FieldGroup>

          <div class="grid-2">
            <FieldGroup title="角色数量上限">
              <ParamNumberField v-model="characterHint" :min="0" :max="20" />
            </FieldGroup>
            <FieldGroup title="分析取样字数">
              <ParamNumberField v-model="analyzeChars" :min="500" :max="50000" :step="500" />
            </FieldGroup>
          </div>

          <div class="grid-2">
            <FieldGroup title="温度">
              <ParamNumberField v-model="temperature" :min="0" :max="1.5" :step="0.1" />
            </FieldGroup>
            <FieldGroup title="音色策略">
              <select v-model="voiceStrategy">
                <option value="preset">预设音色（快、稳定）</option>
                <option value="design">音色设计（按人设描述生成）</option>
              </select>
            </FieldGroup>
          </div>

          <div class="inline-row">
            <label class="check"><input v-model="includeNarrator" type="checkbox" /> 包含旁白角色</label>
            <label class="check-lang">
              语言
              <select v-model="lang">
                <option v-for="l in langs" :key="l.value" :value="l.value">{{ l.label }}</option>
              </select>
            </label>
          </div>

          <button class="btn generate" :disabled="analyzeBusy || text.trim().length < 20" @click="runAnalyze">
            {{ analyzeBusy ? '分析中…（LLM 约 5–20 秒）' : '分析角色' }}
          </button>

          <div v-if="analyzeStats" class="stats-line">
            取样 {{ analyzeStats.analyzed_chars }} 字 ·
            {{ analyzeStats.character_count }} 个角色 ·
            {{ analyzeStats.used_llm ? 'LLM 分析' : '规则回退' }}
          </div>

          <div v-if="characters.length" class="chars">
            <div class="block-head">
              <b>角色与音色</b>
              <span class="muted">{{ characters.length }} 个</span>
              <button class="mini" @click="addCharacter">+ 新增角色</button>
            </div>

            <div v-for="c in characters" :key="c.id" class="char-card" :class="{ narrator: c.narrator }">
              <div class="cc-head">
                <span class="tag" :class="c.narrator ? 'n' : c.gender === 'male' ? 'm' : 'f'">
                  {{ c.narrator ? '旁白' : c.gender === 'male' ? '男' : c.gender === 'female' ? '女' : '其他' }}
                </span>
                <input v-model="c.name" class="cc-name" :disabled="c.narrator" />
                <select v-model="c.gender" class="cc-gender" :disabled="c.narrator">
                  <option value="female">女</option>
                  <option value="male">男</option>
                  <option value="unknown">未知</option>
                </select>
                <button
                  class="mini"
                  :class="{ playing: playingKey === `preview:${c.id}` }"
                  @click="previewCharacter(c)"
                >
                  {{ playingKey === `preview:${c.id}` ? '生成中…' : '▶ 试听' }}
                </button>
                <button v-if="!c.narrator" class="mini danger" @click="removeCharacter(c)">删除</button>
              </div>

              <div class="cc-body">
                <label class="inline-field">
                  <span>别名</span>
                  <input v-model="c.aliasesText" placeholder="逗号分隔，如：老陈、陈哥" />
                </label>

                <label class="inline-field">
                  <span>音色</span>
                  <select v-model="c.voice.mode" class="w-mode">
                    <option value="preset">预设</option>
                    <option value="design">设计</option>
                    <option value="clone">我的音色</option>
                  </select>
                  <select v-if="c.voice.mode === 'preset'" v-model="c.voice.speaker" class="w-main">
                    <option v-for="s in speakers" :key="s.value" :value="s.value">{{ s.label }}</option>
                  </select>
                  <select v-else-if="c.voice.mode === 'clone'" v-model="c.voice.voice_id" class="w-main">
                    <option value="">选择我的音色…</option>
                    <option v-for="v in voices" :key="v.id" :value="v.id">{{ v.name }}</option>
                  </select>
                </label>

                <label v-if="c.voice.mode === 'design'" class="inline-field col">
                  <span>音色描述</span>
                  <textarea v-model="c.voice.instruct" rows="2" placeholder="如：三十岁女性，声音清冷，语速偏慢" />
                </label>

                <label class="inline-field col">
                  <span>人设</span>
                  <textarea v-model="c.persona" rows="2" placeholder="性格、语气、说话习惯（用于分析拆解与音色设计）" />
                </label>
              </div>
            </div>
          </div>
          <div v-if="characters.length" class="nav-row">
            <button class="btn btn-secondary" @click="go(1)">下一步：小说拆解 →</button>
          </div>
        </template>

        <!-- ========== ② 小说拆解 ========== -->
        <template v-else-if="step === 1">
          <h2 class="panel-title">小说拆解 <Badge type="idle">第二步</Badge></h2>

          <div class="grid-3">
            <FieldGroup title="切分单位">
              <select v-model="unit">
                <option value="sentence">按句</option>
                <option value="clause">按分句</option>
                <option value="paragraph">按段</option>
              </select>
            </FieldGroup>
            <FieldGroup title="每段字数上限">
              <ParamNumberField v-model="segMaxChars" :min="20" :max="300" :step="10" />
            </FieldGroup>
            <FieldGroup title="匹配规则">
              <div class="checks">
                <label class="check"><input v-model="keepQuotes" type="checkbox" /> 保留引号</label>
                <label class="check"><input v-model="dropNarration" type="checkbox" /> 只留对白</label>
                <label class="check"><input v-model="mergeSame" type="checkbox" /> 合并同角色</label>
              </div>
            </FieldGroup>
          </div>

          <button class="btn generate" :disabled="splitBusy || !characters.length" @click="runSplit">
            {{ splitBusy ? '拆解中…' : '开始拆解' }}
          </button>

          <div v-if="segments.length" class="stats-bar">
            <span><b>{{ segments.length }}</b> 段</span>
            <span><b>{{ totalChars }}</b> 字</span>
            <span><b>{{ dialogueCount }}</b> 对白</span>
            <span><b>{{ segments.length - dialogueCount }}</b> 旁白</span>
            <span class="dist">
              <em v-for="d in splitStats?.distribution || []" :key="d.id">{{ d.name }} {{ d.segments }}</em>
            </span>
          </div>

          <div v-if="segments.length" class="seg-list">
            <div v-for="(s, i) in segments" :key="i" class="seg-row" :class="s.kind">
              <span class="idx">{{ i + 1 }}</span>
              <select v-model="s.speaker" class="seg-sp">
                <option v-for="c in characters" :key="c.id" :value="c.id">{{ c.name }}</option>
              </select>
              <span class="kind">{{ s.kind === 'dialogue' ? '对白' : '旁白' }}</span>
              <textarea v-model="s.text" class="seg-text" rows="2" />
              <span class="cnt" :class="{ over: s.text.length > 200 }">{{ s.text.length }}</span>
              <div class="seg-ops">
                <button class="mini" :disabled="playingKey === `seg:${i}`" @click="previewSegment(s, i)">
                  {{ playingKey === `seg:${i}` ? '…' : '▶' }}
                </button>
                <button class="mini" :disabled="i === 0" title="并入上一段" @click="mergeUp(i)">↑</button>
                <button class="mini" title="按句再拆" @click="splitSegment(i)">✂</button>
                <button class="mini danger" title="删除" @click="segments.splice(i, 1)">✕</button>
              </div>
            </div>
          </div>
          <p v-else class="empty-hint">还没有分段。设置规则后点「开始拆解」，拆完可在列表里逐段改说话人与文本。</p>
          <div v-if="segments.length" class="nav-row">
            <button class="btn btn-secondary" @click="go(2)">下一步：一键配音 →</button>
          </div>
        </template>

        <!-- ========== ③ 一键配音 ========== -->
        <template v-else>
          <h2 class="panel-title">一键配音 <Badge type="idle">第三步</Badge></h2>

          <div class="summary" v-if="segments.length">
            <div class="sum-item"><b>{{ segments.length }}</b><span>分段</span></div>
            <div class="sum-item"><b>{{ totalChars }}</b><span>总字数</span></div>
            <div class="sum-item">
              <b>{{ estimate ? Math.round(estimate.audio_seconds / 60 * 10) / 10 : '—' }}</b><span>预估音频（分钟）</span>
            </div>
            <div class="sum-item">
              <b>{{ estimate ? estimate.batches : '—' }}</b><span>合成批次</span>
            </div>
            <div class="sum-item">
              <b>{{ estimate ? Math.round(estimate.compute_seconds) : '—' }}</b><span>预估耗时（秒）</span>
            </div>
          </div>

          <div class="grid-2">
            <FieldGroup title="作品标题">
              <input v-model="title" placeholder="用于作品库命名" />
            </FieldGroup>
            <FieldGroup title="语言">
              <select v-model="dubSettings.lang">
                <option v-for="l in langs" :key="l.value" :value="l.value">{{ l.label }}</option>
              </select>
            </FieldGroup>
          </div>

          <div class="grid-3">
            <FieldGroup title="段间停顿（ms）">
              <ParamNumberField v-model="dubSettings.pause_ms" :min="0" :max="5000" :step="50" />
            </FieldGroup>
            <FieldGroup title="章节停顿（ms）">
              <ParamNumberField v-model="dubSettings.chapter_pause_ms" :min="0" :max="8000" :step="100" />
            </FieldGroup>
            <FieldGroup title="每批段数">
              <ParamNumberField v-model="dubSettings.batch_size" :min="1" :max="40" />
            </FieldGroup>
          </div>

          <div class="inline-row">
            <label class="check"><input v-model="dubSettings.keep_segments" type="checkbox" /> 保留分段音频</label>
            <button class="link" @click="showSampling = !showSampling">
              {{ showSampling ? '收起采样参数' : '展开采样参数' }}
            </button>
          </div>

          <div v-if="showSampling" class="sampling">
            <FieldGroup title="温度">
              <ParamNumberField v-model="dubSettings.temp" :min="0" :max="2" :step="0.05" />
            </FieldGroup>
            <FieldGroup title="Top-K">
              <ParamNumberField v-model="dubSettings.top_k" :min="0" :max="100" />
            </FieldGroup>
            <FieldGroup title="Top-P">
              <ParamNumberField v-model="dubSettings.top_p" :min="0" :max="1" :step="0.05" />
            </FieldGroup>
            <FieldGroup title="重复惩罚">
              <ParamNumberField v-model="dubSettings.rep_pen" :min="0.5" :max="2" :step="0.05" />
            </FieldGroup>
          </div>

          <button class="btn generate" :disabled="dubBusy || dubRunning || !segments.length" @click="runDub">
            {{ dubBusy ? '提交中…' : dubRunning ? '合成中…' : '一键配音' }}
          </button>

          <div v-if="dubTask" class="run-box">
            <div class="run-head">
              <Badge :type="dubTask.status === 'succeeded' ? 'ok' : dubTask.status === 'failed' ? 'danger' : 'warn'" :dot="true">
                {{ dubTask.status }}
              </Badge>
              <span class="muted">{{ dubTask.message || '' }}</span>
              <span class="pct">{{ dubTask.progress?.percent ?? 0 }}%</span>
            </div>
            <div class="bar">
              <i :style="{ width: `${dubTask.progress?.percent ?? 0}%` }" />
            </div>

            <div v-if="mainOutput" class="player">
              <audio controls preload="metadata" :src="assetUrl(mainOutput)" />
              <div class="player-ops">
                <a class="mini" :href="assetUrl(mainOutput)" download>下载整轨</a>
                <span class="muted">{{ segOutputs.length }} 个分段音频</span>
              </div>
            </div>
            <p v-if="dubTask.error" class="alert danger">{{ dubTask.error }}</p>
          </div>

          <p v-if="!segments.length" class="empty-hint">还没有分段，请回到第二步完成拆解。</p>
        </template>
      </section>

      <!-- 侧栏：历史 -->
      <aside class="panel card side">
        <HistoryGallery
          ref="historyRef"
          type="novel-dub"
          title="配音历史"
          @select="onHistorySelect"
          @loaded="onHistoryLoaded"
        />
        <audio ref="audioEl" class="hidden-audio" />
      </aside>
    </div>
  </div>
</template>

<style scoped>
.novel {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

/* 步进条 */
.stepper {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
  padding: 10px;
}
.step {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 12px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elev);
  color: var(--text-dim);
  cursor: pointer;
  text-align: left;
  transition: all 0.15s;
}
.step:hover {
  border-color: var(--border-strong);
}
.step.active {
  border-color: var(--primary);
  background: var(--primary-soft);
  color: var(--text);
}
.step.done {
  color: var(--text);
}
.step .dot {
  width: 22px;
  height: 22px;
  flex: none;
  display: grid;
  place-items: center;
  border-radius: 50%;
  background: var(--panel-2);
  font-size: 12px;
  font-weight: 600;
}
.step.active .dot {
  background: var(--primary);
  color: #fff;
}
.step.done .dot {
  background: var(--success);
  color: #04180c;
}
.s-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}
.s-text b {
  font-size: 13px;
}
.s-text em {
  font-style: normal;
  font-size: 11px;
  color: var(--text-faint);
}
.s-count {
  margin-left: auto;
  font-size: 11px;
  color: var(--text-faint);
  white-space: nowrap;
}

.workspace {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 340px;
  gap: 14px;
  align-items: start;
}
.panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
}
.panel-title {
  margin: 0;
  font-size: 15px;
  display: flex;
  align-items: center;
  gap: 8px;
}

.grid-2 {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}
.grid-3 {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
}

textarea,
input,
select {
  width: 100%;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elev);
  color: var(--text);
  font: inherit;
  font-size: 13px;
}
textarea {
  resize: vertical;
  line-height: 1.65;
}
select {
  cursor: pointer;
}

.hint-row {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  color: var(--text-faint);
  margin-top: 4px;
}

.inline-row {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  font-size: 12px;
  color: var(--text-dim);
}
.check {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
}
.check input {
  width: auto;
  margin: 0;
}
.check-lang {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.check-lang select {
  width: auto;
  padding: 4px 8px;
}
.checks {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.btn.generate {
  width: 100%;
  padding: 10px;
  font-size: 13px;
}

.stats-line,
.muted {
  font-size: 11px;
  color: var(--text-faint);
}

/* 角色卡片 */
.chars {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 4px;
}
.block-head {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--text-dim);
}
.block-head b {
  color: var(--text);
}
.block-head .mini {
  margin-left: auto;
}
.char-card {
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elev);
  padding: 9px 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.char-card.narrator {
  border-style: dashed;
}
.cc-head {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.cc-name {
  width: 120px;
  padding: 5px 8px;
  font-weight: 600;
}
.cc-gender {
  width: 74px;
  padding: 5px 8px;
}
.tag {
  font-size: 11px;
  padding: 2px 7px;
  border-radius: 20px;
  background: var(--panel-2);
  color: var(--text-dim);
  white-space: nowrap;
}
.tag.f {
  background: rgba(236, 72, 153, 0.16);
  color: #f9a8d4;
}
.tag.m {
  background: rgba(59, 130, 246, 0.16);
  color: #93c5fd;
}
.tag.n {
  background: rgba(148, 163, 184, 0.16);
  color: #cbd5e1;
}
.cc-body {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.inline-field {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--text-dim);
}
.inline-field > span {
  flex: none;
  width: 52px;
}
.inline-field.col {
  align-items: flex-start;
}
.inline-field.col > span {
  padding-top: 6px;
}
.w-mode {
  width: 84px;
  flex: none;
  padding: 5px 6px;
}
.w-main {
  flex: 1;
  padding: 5px 8px;
  min-width: 0;
}

.mini {
  padding: 3px 9px;
  font-size: 11px;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-sm);
  background: var(--panel-2);
  color: var(--text-dim);
  cursor: pointer;
  white-space: nowrap;
}
.mini:hover:not(:disabled) {
  color: var(--text);
  border-color: var(--primary);
}
.mini:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.mini.danger:hover {
  color: #fca5a5;
  border-color: var(--danger);
}
.mini.playing {
  color: var(--warn);
}
.link {
  background: none;
  border: none;
  color: var(--primary);
  cursor: pointer;
  font-size: 12px;
  padding: 0;
}

/* 统计条 */
.stats-bar {
  display: flex;
  align-items: center;
  gap: 14px;
  flex-wrap: wrap;
  padding: 8px 10px;
  border-radius: var(--radius);
  background: var(--bg-elev);
  border: 1px solid var(--border);
  font-size: 12px;
  color: var(--text-dim);
}
.stats-bar b {
  color: var(--text);
  font-size: 14px;
}
.dist {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-left: auto;
}
.dist em {
  font-style: normal;
  font-size: 11px;
  padding: 2px 7px;
  border-radius: 20px;
  background: var(--panel-2);
}

/* 分段列表 */
.seg-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  max-height: 62vh;
  overflow: auto;
  padding-right: 4px;
}
.seg-row {
  display: grid;
  grid-template-columns: 30px 96px 40px minmax(0, 1fr) 34px 152px;
  gap: 6px;
  align-items: start;
  padding: 6px;
  border: 1px solid var(--border);
  border-left: 3px solid var(--border-strong);
  border-radius: var(--radius);
  background: var(--bg-elev);
}
.seg-row.dialogue {
  border-left-color: var(--primary);
}
.seg-row.narration {
  border-left-color: #475569;
}
.idx {
  font-size: 11px;
  color: var(--text-faint);
  text-align: center;
  padding-top: 8px;
}
.seg-sp {
  padding: 5px 6px;
  font-size: 12px;
}
.kind {
  font-size: 10px;
  color: var(--text-dim);
  text-align: center;
  padding: 3px 0;
  margin-top: 4px;
  border-radius: 20px;
  background: var(--panel-2);
  white-space: nowrap;
}
.seg-row.dialogue .kind {
  color: #93c5fd;
  background: rgba(59, 130, 246, 0.16);
}
.seg-text {
  min-height: 46px;
  font-size: 12.5px;
  line-height: 1.6;
  padding: 6px 8px;
}
.cnt {
  font-size: 11px;
  color: var(--text-faint);
  padding-top: 8px;
  text-align: right;
}
.cnt.over {
  color: var(--warn);
}
.seg-ops {
  display: flex;
  gap: 4px;
  flex-wrap: nowrap;
  justify-content: flex-end;
  align-items: center;
  padding-top: 6px;
}

/* 汇总 */
.summary {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  gap: 8px;
}
.sum-item {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 2px;
  padding: 10px 6px;
  border-radius: var(--radius);
  background: var(--bg-elev);
  border: 1px solid var(--border);
}
.sum-item b {
  font-size: 18px;
  color: var(--text);
}
.sum-item span {
  font-size: 11px;
  color: var(--text-faint);
  text-align: center;
}
.sampling {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px;
  padding: 10px;
  border-radius: var(--radius);
  background: var(--bg-elev);
  border: 1px solid var(--border);
}

/* 运行面板 */
.run-box {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  background: var(--bg-elev);
}
.run-head {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;
}
.run-head .pct {
  margin-left: auto;
  font-variant-numeric: tabular-nums;
  color: var(--text-dim);
}
.bar {
  height: 6px;
  border-radius: 6px;
  background: var(--panel-2);
  overflow: hidden;
}
.bar i {
  display: block;
  height: 100%;
  background: var(--gradient-brand);
  transition: width 0.3s;
}
.player {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.player audio {
  width: 100%;
}
.player-ops {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 11px;
}
.player-ops a.mini {
  text-decoration: none;
}

.empty-hint {
  font-size: 12px;
  color: var(--text-faint);
  line-height: 1.7;
  padding: 18px;
  border: 1px dashed var(--border);
  border-radius: var(--radius);
  text-align: center;
}

.alert {
  margin: 0;
  padding: 8px 12px;
  border-radius: var(--radius);
  font-size: 12px;
  line-height: 1.7;
}
.alert.danger {
  background: rgba(239, 68, 68, 0.12);
  color: #fca5a5;
}
.alert.warn {
  background: rgba(245, 158, 11, 0.1);
  color: #fcd34d;
  list-style: none;
}
.alert.warn li::before {
  content: '· ';
}

.hidden-audio {
  display: none;
}

.nav-row {
  display: flex;
  justify-content: flex-end;
  margin-top: 2px;
}

.side {
  position: sticky;
  top: 12px;
}

@media (max-width: 1080px) {
  .workspace {
    grid-template-columns: 1fr;
  }
  .side {
    position: static;
  }
}
@media (max-width: 720px) {
  .stepper {
    grid-template-columns: 1fr;
  }
  .grid-2,
  .grid-3,
  .sampling,
  .summary {
    grid-template-columns: 1fr 1fr;
  }
  .seg-row {
    grid-template-columns: 26px 1fr 1fr;
    grid-auto-rows: min-content;
  }
  .seg-text {
    grid-column: 1 / -1;
  }
  .seg-ops {
    grid-column: 1 / -1;
    justify-content: flex-start;
  }
}
</style>
