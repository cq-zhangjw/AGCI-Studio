<script setup lang="ts">
// 一键环境配置弹窗：提交安装任务后轮询阶段与日志，完成后通知父级刷新模型状态。
import { nextTick, onScopeDispose, ref, watch } from 'vue'
import { api } from '@/api/client'
import { useI18n } from '@/i18n'

const { t } = useI18n()

const props = defineProps<{
  modelValue: boolean
  /** 安装分组 key（图像模型 id 或 video/audio/upscale/llm/decide） */
  installKey: string
  /** 展示在标题中的名称 */
  modelName: string
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
  (e: 'done'): void
}>()

const installId = ref('')
const status = ref<'pending' | 'running' | 'succeeded' | 'failed'>('pending')
const stage = ref('')
const logs = ref<string[]>([])
const error = ref('')
const bodyRef = ref<HTMLElement | null>(null)
let timer: ReturnType<typeof setInterval> | null = null

function stageLabel(stageValue: string): string {
  if (stageValue === 'cli') return t('setup.stage.cli')
  if (stageValue === 'model') return t('setup.stage.model')
  return t('setup.stage.preparing')
}

async function scrollToBottom() {
  await nextTick()
  if (bodyRef.value) bodyRef.value.scrollTop = bodyRef.value.scrollHeight
}

function stopPolling() {
  if (timer) {
    clearInterval(timer)
    timer = null
  }
}

async function poll() {
  if (!installId.value) return
  try {
    const detail = await api.setupInstallStatus(installId.value)
    status.value = detail.status
    stage.value = detail.stage || ''
    logs.value = detail.logs ?? []
    error.value = detail.error ?? ''
    await scrollToBottom()
    if (detail.status === 'succeeded' || detail.status === 'failed') {
      stopPolling()
      emit('done')
    }
  } catch (e) {
    error.value = (e as Error).message || t('setup.status.failed')
  }
}

async function start() {
  stopPolling()
  installId.value = ''
  status.value = 'pending'
  stage.value = ''
  logs.value = []
  error.value = ''
  if (!props.installKey) return
  try {
    const res = await api.setupInstall(props.installKey)
    installId.value = res.install_id
    status.value = 'running'
    timer = setInterval(poll, 1500)
    await poll()
  } catch (e) {
    status.value = 'failed'
    error.value = (e as Error).message || t('setup.status.failed')
  }
}

function close() {
  emit('update:modelValue', false)
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) {
      // 已有未结束任务则继续轮询，避免重复提交；否则重新发起。
      const alive = status.value === 'pending' || status.value === 'running'
      if (alive && installId.value) {
        timer = setInterval(poll, 1500)
      } else {
        start()
      }
    } else {
      stopPolling()
    }
  },
)

onScopeDispose(stopPolling)
</script>

<template>
  <div v-if="modelValue" class="install-mask" @click.self="close">
    <div class="install-modal card">
      <div class="install-head">
        <h3>{{ t('setup.modalTitle', { name: modelName }) }}</h3>
        <div class="install-head-actions">
          <span
            class="install-state"
            :class="status"
          >
            <span class="stage">{{ stageLabel(stage) }}</span>
            <span class="state-text">{{
              status === 'running' || status === 'pending'
                ? t('setup.status.running')
                : status === 'succeeded'
                  ? t('setup.status.succeeded')
                  : t('setup.status.failed')
            }}</span>
          </span>
          <button class="close" :title="t('setup.close')" @click="close">×</button>
        </div>
      </div>

      <div ref="bodyRef" class="install-body">
        <div v-if="error" class="install-error">{{ error }}</div>
        <div v-if="!logs.length && !error" class="install-empty">{{ t('setup.starting') }}</div>
        <div v-for="(line, i) in logs" :key="i" class="install-line" :class="{ error: line.includes('[ERROR]') }">
          {{ line }}
        </div>
      </div>

      <div class="install-foot">{{ t('setup.pathHint') }}</div>
    </div>
  </div>
</template>

<style scoped>
.install-mask {
  position: fixed;
  inset: 0;
  background: rgba(0, 0, 0, 0.6);
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 100;
  padding: 20px;
}
.install-modal {
  width: 72vw;
  height: 72vh;
  max-height: 72vh;
  display: flex;
  flex-direction: column;
  gap: 12px;
  background: var(--panel);
}
.install-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.install-head h3 {
  margin: 0;
  font-size: 16px;
}
.install-head-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}
.install-state {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 12px;
  background: var(--bg-elev);
  color: var(--text-dim);
}
.install-state.succeeded {
  color: var(--success);
  background: color-mix(in srgb, var(--success) 14%, transparent);
}
.install-state.failed {
  color: var(--danger);
  background: color-mix(in srgb, var(--danger) 14%, transparent);
}
.install-state.running .state-text {
  color: var(--primary);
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
.install-body {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  background: var(--bg-elev);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 12px;
  font-family: 'JetBrains Mono', Consolas, monospace;
  font-size: 12px;
  line-height: 1.6;
}
.install-empty,
.install-error {
  color: var(--text-dim);
}
.install-error {
  color: var(--danger);
  margin-bottom: 8px;
}
.install-line {
  color: var(--text);
  white-space: pre-wrap;
  word-break: break-all;
}
.install-line.error {
  color: var(--danger);
}
.install-foot {
  font-size: 12px;
  color: var(--text-dim);
}
</style>
