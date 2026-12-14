/**
 * 麦克风录音封装。
 *
 * 采集链路：getUserMedia → MediaRecorder(webm/opus) → decodeAudioData 解码 PCM
 * → 重采样到 24kHz 单声道 → 编码 16-bit PCM WAV。
 *
 * 输出 WAV 而非 webm，是为了与 qwentts.cpp 已知兼容的参考音频格式对齐
 * （历史实测 ref.wav 为 24kHz mono 16-bit），避免未验证的封装格式解码问题。
 */

import { onUnmounted, ref } from 'vue'

const TARGET_SAMPLE_RATE = 16000

function encodeWav(samples: Float32Array, sampleRate: number): Blob {
  const buffer = new ArrayBuffer(44 + samples.length * 2)
  const view = new DataView(buffer)
  const writeStr = (offset: number, s: string) => {
    for (let i = 0; i < s.length; i++) view.setUint8(offset + i, s.charCodeAt(i))
  }
  writeStr(0, 'RIFF')
  view.setUint32(4, 36 + samples.length * 2, true)
  writeStr(8, 'WAVE')
  writeStr(12, 'fmt ')
  view.setUint32(16, 16, true)
  view.setUint16(20, 1, true) // PCM
  view.setUint16(22, 1, true) // mono
  view.setUint32(24, sampleRate, true)
  view.setUint32(28, sampleRate * 2, true)
  view.setUint16(32, 2, true)
  view.setUint16(34, 16, true)
  writeStr(36, 'data')
  view.setUint32(40, samples.length * 2, true)
  let offset = 44
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]))
    view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true)
    offset += 2
  }
  return new Blob([buffer], { type: 'audio/wav' })
}

function resampleToMono(audioBuffer: AudioBuffer, targetRate: number): Float32Array {
  // 多声道混到单声道
  const ch0 = audioBuffer.getChannelData(0)
  let mixed: Float32Array = ch0
  if (audioBuffer.numberOfChannels > 1) {
    mixed = new Float32Array(audioBuffer.length)
    for (let c = 0; c < audioBuffer.numberOfChannels; c++) {
      const data = audioBuffer.getChannelData(c)
      for (let i = 0; i < mixed.length; i++) mixed[i] += data[i] / audioBuffer.numberOfChannels
    }
  }
  if (audioBuffer.sampleRate === targetRate) return mixed
  const ratio = targetRate / audioBuffer.sampleRate
  const length = Math.round(audioBuffer.length * ratio)
  const out = new Float32Array(length)
  for (let i = 0; i < length; i++) {
    const x = i / ratio
    const idx = Math.floor(x)
    const frac = x - idx
    const a = mixed[idx] ?? 0
    const b = mixed[Math.min(idx + 1, mixed.length - 1)] ?? 0
    out[i] = a + (b - a) * frac
  }
  return out
}

function pickMimeType(): string {
  const candidates = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg']
  for (const m of candidates) {
    if (typeof MediaRecorder !== 'undefined' && MediaRecorder.isTypeSupported(m)) return m
  }
  return ''
}

export function useMicRecorder() {
  const recording = ref(false)
  const elapsed = ref(0)
  const file = ref<File | null>(null)
  const previewUrl = ref('')
  const error = ref('')

  let stream: MediaStream | null = null
  let recorder: MediaRecorder | null = null
  let chunks: Blob[] = []
  let timer: number | undefined
  let audioCtx: AudioContext | null = null

  function releasePreview() {
    if (previewUrl.value) {
      URL.revokeObjectURL(previewUrl.value)
      previewUrl.value = ''
    }
    file.value = null
  }

  function stopTracks() {
    stream?.getTracks().forEach((t) => t.stop())
    stream = null
  }

  function clear() {
    if (recording.value) stopRecorder()
    stopTracks()
    releasePreview()
    elapsed.value = 0
    error.value = ''
  }

  function stopRecorder() {
    if (timer) {
      window.clearInterval(timer)
      timer = undefined
    }
    if (recorder && recorder.state !== 'inactive') recorder.stop()
    recorder = null
  }

  async function start() {
    error.value = ''
    if (recording.value) return
    if (typeof navigator === 'undefined' || !navigator.mediaDevices?.getUserMedia) {
      error.value = '当前环境不支持麦克风录音（需 localhost 或 HTTPS）'
      return
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      chunks = []
      const mimeType = pickMimeType()
      recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined)
      recorder.ondataavailable = (e) => {
        if (e.data && e.data.size > 0) chunks.push(e.data)
      }
      recorder.onstop = async () => {
        recording.value = false
        stopTracks()
        await finalize()
      }
      recorder.start()
      recording.value = true
      elapsed.value = 0
      timer = window.setInterval(() => {
        elapsed.value += 1
      }, 1000)
    } catch (e) {
      stopTracks()
      error.value = `麦克风不可用：${(e as Error).message}`
    }
  }

  async function finalize() {
    if (chunks.length === 0) return
    const raw = new Blob(chunks, { type: recorder?.mimeType || 'audio/webm' })
    try {
      audioCtx = new AudioContext()
      const arr = await raw.arrayBuffer()
      const decoded = await audioCtx.decodeAudioData(arr)
      const pcm = resampleToMono(decoded, TARGET_SAMPLE_RATE)
      const wav = encodeWav(pcm, TARGET_SAMPLE_RATE)
      releasePreview()
      file.value = new File([wav], 'mic_recording.wav', { type: 'audio/wav' })
      previewUrl.value = URL.createObjectURL(file.value)
    } catch (e) {
      error.value = `录音处理失败：${(e as Error).message}`
    } finally {
      if (audioCtx) {
        await audioCtx.close().catch(() => undefined)
        audioCtx = null
      }
    }
  }

  function stop() {
    if (!recording.value) return
    stopRecorder()
  }

  onUnmounted(() => {
    if (timer) window.clearInterval(timer)
    stopTracks()
    if (audioCtx) audioCtx.close().catch(() => undefined)
    if (previewUrl.value) URL.revokeObjectURL(previewUrl.value)
  })

  return { recording, elapsed, file, previewUrl, error, start, stop, clear }
}
