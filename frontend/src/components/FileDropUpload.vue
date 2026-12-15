<script setup lang="ts">
import { ref, watch } from 'vue'
import { useI18n } from '@/i18n'

const { t } = useI18n()

const props = withDefaults(
  defineProps<{
    accept?: string
    /** 外部预览 URL（服务端带入图等），变化时同步显示 */
    previewUrl?: string
    /** 隐藏"点击或拖拽上传图片"提示文字（如九宫格多图融合组件） */
    hideHint?: boolean
    /** 填满容器（固定方格）：图片按 scale-down 完整缩放显示，不溢出（多图融合九宫格） */
    fill?: boolean
    /** 上传素材类型：image 图片 / audio 音频（音色克隆参考音频） */
    kind?: 'image' | 'audio'
  }>(),
  { hideHint: false, fill: false, kind: 'image' },
)

const emit = defineEmits<{
  file: [file: File]
  clear: []
}>()

const preview = ref<string>('')
const broken = ref(false)
const dragging = ref(false)
const inputRef = ref<HTMLInputElement | null>(null)

// 外部带入的预览（如历史跳转 src 图）优先显示；用户重新上传时由 handleFile 覆盖
watch(
  () => props.previewUrl,
  (v) => {
    broken.value = false
    if (v) preview.value = v
  },
  { immediate: true },
)

function onClear() {
  preview.value = ''
  broken.value = false
  emit('clear')
}

// 引用图已被删除（404）时给出友好占位，避免破图
function onPreviewError() {
  broken.value = true
  preview.value = ''
}

function handleFile(file: File | undefined | null) {
  if (!file) return
  const isAudio = props.kind === 'audio'
  const mimeOk = isAudio ? file.type.startsWith('audio/') : file.type.startsWith('image/')
  if (!mimeOk) {
    alert(isAudio ? t('upload.requireAudio') : t('upload.requireImage'))
    return
  }
  broken.value = false
  preview.value = URL.createObjectURL(file)
  emit('file', file)
}

function onDrop(e: DragEvent) {
  dragging.value = false
  handleFile(e.dataTransfer?.files?.[0])
}

function onPick(e: Event) {
  const input = e.target as HTMLInputElement
  handleFile(input.files?.[0])
  input.value = ''
}
</script>

<template>
  <div
    class="drop"
    :class="{ dragging, fill: props.fill }"
    @dragover.prevent="dragging = true"
    @dragleave.prevent="dragging = false"
    @drop.prevent="onDrop"
    @click="inputRef?.click()"
  >
    <input
      ref="inputRef"
      type="file"
      :accept="accept ?? (kind === 'audio' ? 'audio/*' : 'image/*')"
      style="display: none"
      @change="onPick"
    />
    <button v-if="preview" class="clear-btn" type="button" :title="t('upload.clear')" @click.stop="onClear">✕</button>
    <audio v-if="kind === 'audio' && preview" :src="preview" controls class="preview audio-preview" />
    <img v-else-if="preview" :src="preview" alt="preview" class="preview" @error="onPreviewError" />
    <div v-else-if="broken" class="broken">{{ kind === 'audio' ? t('upload.brokenAudio') : t('upload.brokenImage') }}</div>
    <template v-else>
      <div class="icon">{{ kind === 'audio' ? '🎤' : '🖼' }}</div>
      <div v-if="!props.hideHint" class="hint">{{ kind === 'audio' ? t('upload.hintAudio') : t('upload.hintImage') }}</div>
    </template>
  </div>
</template>

<style scoped>
.drop {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  min-height: 120px;
  border: 1px dashed var(--border-strong);
  border-radius: var(--radius);
  background: var(--bg-elev);
  cursor: pointer;
  transition: border-color 0.15s, background 0.15s;
  overflow: hidden;
  position: relative;
}
.drop.dragging {
  border-color: var(--primary);
  background: var(--primary-soft);
}
.icon {
  font-size: 24px;
}
.hint {
  font-size: 12px;
  color: var(--text-faint);
}
.preview {
  max-width: 100%;
  max-height: 200px;
  object-fit: contain;
}
.audio-preview {
  width: 90%;
}
.broken {
  font-size: 12px;
  color: var(--warn, #d97706);
  padding: 8px;
  text-align: center;
}
.clear-btn {
  position: absolute;
  top: 8px;
  right: 8px;
  width: 26px;
  height: 26px;
  border-radius: 50%;
  border: 1px solid var(--glass-border);
  background: rgba(15, 20, 25, 0.7);
  color: #fff;
  font-size: 13px;
  line-height: 1;
  cursor: pointer;
  z-index: 2;
}
.clear-btn:hover {
  background: rgba(239, 68, 68, 0.85);
  border-color: transparent;
}
/* 固定方格（九宫格）：方形容器，图片 scale-down 完整缩放不溢出 */
.drop.fill {
  min-height: 0;
  aspect-ratio: 1 / 1;
}
.drop.fill .preview {
  width: 100%;
  height: 100%;
  max-width: none;
  max-height: none;
  object-fit: scale-down;
}
.drop.fill .icon {
  font-size: 20px;
}
</style>
