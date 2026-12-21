<script setup lang="ts">
// 运行日志弹窗：所有任务模式（图像/视频/音频/超分/音色）通用。
// 可直接传入已加载的 task（占位卡片），也可只传 taskId 由弹窗按 ID 拉取。
import { nextTick, ref, watch } from 'vue'
import { api } from '@/api/client'
import { useI18n } from '@/i18n'
import type { TaskDetail } from '@/types'

const { t } = useI18n()

const props = defineProps<{
  modelValue: boolean
  /** 已在内存中的任务（优先使用其 logs，避免重复请求） */
  task?: TaskDetail | null
  /** 任务 ID（无 task 对象时按 ID 拉取日志） */
  taskId?: string | null
  /** 现成日志行（历史批次无任务 ID 时，由调用方拉 /api/outputs/{stamp}/log 传入） */
  lines?: string[] | null
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
}>()

const logs = ref<string[]>([])
const loading = ref(false)
const loadError = ref('')
const copied = ref(false)
const bodyRef = ref<HTMLElement | null>(null)

function levelOf(line: string): 'info' | 'warn' | 'error' {
  if (line.includes('[ERROR]')) return 'error'
  if (line.includes('[WARN]')) return 'warn'
  return 'info'
}

async function loadLogs() {
  logs.value = []
  loadError.value = ''
  copied.value = false
  // 已加载任务：直接用其内存日志
  if (props.task && Array.isArray(props.task.logs)) {
    logs.value = props.task.logs
    await scrollToBottom()
    return
  }
  // 调用方已备好日志（历史批次兜底）：直接展示
  if (Array.isArray(props.lines)) {
    logs.value = props.lines
    await scrollToBottom()
    return
  }
  const id = props.taskId || props.task?.id
  if (!id) {
    loadError.value = t('log.noTask')
    return
  }
  loading.value = true
  try {
    const detail = await api.task(id)
    logs.value = detail.logs ?? []
  } catch (e) {
    loadError.value = (e as Error).message || t('log.loadFailed')
  } finally {
    loading.value = false
    await scrollToBottom()
  }
}

async function scrollToBottom() {
  await nextTick()
  if (bodyRef.value) bodyRef.value.scrollTop = bodyRef.value.scrollHeight
}

async function copyAll() {
  if (!logs.value.length) return
  try {
    await navigator.clipboard.writeText(logs.value.join('\n'))
    copied.value = true
    setTimeout(() => (copied.value = false), 1600)
  } catch {
    /* 剪贴板不可用时忽略 */
  }
}

function close() {
  emit('update:modelValue', false)
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) loadLogs()
  },
)

// 兜底日志是异步拉回来的：任务 ID / 日志行到达后重新载入
watch(
  () => [props.taskId, props.lines],
  () => {
    if (props.modelValue && Array.isArray(props.lines)) loadLogs()
  },
)
</script>

<template>
  <div v-if="modelValue" class="log-mask" @click.self="close">
    <div class="log-modal card">
      <div class="log-head">
        <h3>{{ t('log.title') }}</h3>
        <div class="log-head-actions">
          <button
            class="btn btn-secondary btn-sm"
            :disabled="!logs.length"
            @click="copyAll"
          >
            {{ copied ? t('log.copied') : t('log.copyAll') }}
          </button>
          <button class="close" :title="t('opt.close')" @click="close">×</button>
        </div>
      </div>

      <div ref="bodyRef" class="log-body">
        <div v-if="loading" class="log-empty">{{ t('log.loading') }}</div>
        <div v-else-if="loadError" class="log-empty log-error">{{ loadError }}</div>
        <div v-else-if="!logs.length" class="log-empty">{{ t('log.empty') }}</div>
        <div v-else class="log-lines">
          <div
            v-for="(line, i) in logs"
            :key="i"
            class="log-line"
            :class="levelOf(line)"
          >
            {{ line }}
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.log-mask {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.6);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 100;
  padding: 20px;
}
.log-modal {
  width: 72vw;
  height: 72vh;
  max-height: 72vh;
  display: flex;
  flex-direction: column;
  gap: 12px;
  background: var(--panel);
}
.log-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.log-head h3 {
  margin: 0;
  font-size: 16px;
}
.log-head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.close {
  background: transparent;
  border: none;
  color: var(--text-dim);
  font-size: 22px;
  line-height: 1;
  cursor: pointer;
}
.close:hover {
  color: var(--text);
}
.log-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  background: var(--bg-elev);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 10px 12px;
}
.log-empty {
  color: var(--text-dim);
  font-size: 13px;
  padding: 20px 4px;
}
.log-error {
  color: var(--danger);
}
.log-lines {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-family: var(--font-mono);
  font-size: 12.5px;
  line-height: 1.6;
}
.log-line {
  color: var(--text);
  word-break: break-all;
  white-space: pre-wrap;
}
.log-line.warn {
  color: var(--warn);
}
.log-line.error {
  color: var(--danger);
}
@media (max-width: 900px) {
  .log-modal {
    width: 92vw;
    height: 76vh;
  }
}
</style>
