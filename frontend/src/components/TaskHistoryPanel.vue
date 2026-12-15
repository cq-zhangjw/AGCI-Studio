<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useTaskStore } from '@/stores/task'
import { assetUrl } from '@/api/client'
import Badge from '@/components/Badge.vue'
import LogModal from '@/components/LogModal.vue'
import type { TaskDetail } from '@/types'
import { useI18n } from '@/i18n'

const { t } = useI18n()
const store = useTaskStore()
const visible = ref(true)

// 运行日志弹窗
const logVisible = ref(false)
const logTask = ref<TaskDetail | null>(null)

function openLog(task: TaskDetail) {
  logTask.value = task
  logVisible.value = true
}

const TYPE_LABEL: Record<string, string> = {
  'text-to-image': 'type.text-to-image',
  edit: 'type.edit',
  outpaint: 'type.outpaint',
  upscale: 'type.upscale',
  'upscale-folder': 'type.upscale-folder',
}

function typeLabel(type: string): string {
  const key = TYPE_LABEL[type]
  return key ? t(key) : type
}

function statusBadgeType(status: string): 'ok' | 'warn' | 'idle' | 'danger' {
  if (status === 'succeeded') return 'ok'
  if (status === 'running' || status === 'queued') return 'warn'
  if (status === 'failed') return 'danger'
  return 'idle' // cancelled / interrupted
}

const tasks = computed(() =>
  store.order
    .map((id) => store.tasks[id])
    .filter(Boolean)
    .slice(0, 30),
)

function fmtTime(iso?: string | null): string {
  if (!iso) return '--'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const p = (n: number) => String(n).padStart(2, '0')
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

function fmtElapsed(v?: number | null): string {
  if (v == null) return '--'
  return `${v.toFixed(1)}s`
}

async function load() {
  await store.loadHistory(30)
}

onMounted(load)
</script>

<template>
  <section class="history card">
    <div class="head">
      <h3>{{ t('hist.title') }}</h3>
      <div class="head-actions">
        <span class="count mono">{{ t('hist.count', { n: tasks.length }) }}</span>
        <button class="btn btn-secondary btn-sm" @click="load">{{ t('output.refresh') }}</button>
        <button class="btn btn-secondary btn-sm" @click="visible = !visible">
          {{ visible ? t('hist.collapse') : t('hist.expand') }}
        </button>
      </div>
    </div>

    <div v-if="!tasks.length" class="empty">{{ t('hist.empty') }}</div>

    <div v-else-if="visible" class="task-list">
      <div v-for="task in tasks" :key="task.id" class="task">
        <div class="task-main">
          <div class="task-line1">
            <Badge :type="statusBadgeType(task.status)">{{ task.status }}</Badge>
            <span class="type">{{ typeLabel(task.type) }}</span>
            <span v-if="task.model" class="model mono">{{ task.model }}</span>
            <span class="time mono">{{ fmtTime(task.created_at) }}</span>
          </div>
          <div v-if="task.prompt" class="task-prompt" :title="task.prompt">{{ task.prompt }}</div>
          <div v-if="task.error" class="task-error" :title="task.error">{{ task.error }}</div>
          <div class="task-line2">
            <span class="meta">{{ t('hist.elapsed', { val: fmtElapsed(task.elapsed_seconds) }) }}</span>
            <span v-if="task.steps_per_second != null" class="meta">
              {{ task.steps_per_second.toFixed(2) }} steps/s
            </span>
            <span v-if="task.model_load_seconds != null" class="meta">
              {{ t('hist.modelLoad', { val: task.model_load_seconds.toFixed(1) }) }}
            </span>
          </div>
        </div>
        <button
          class="btn btn-secondary btn-sm"
          :title="t('hist.viewLog')"
          @click="openLog(task)"
        >
          📋
        </button>
        <button
          class="btn btn-danger btn-sm task-del"
          :title="
            task.status === 'queued' || task.status === 'running' ? t('hist.cancelDelete') : t('hist.delete')
          "
          @click="store.removeTask(task.id)"
        >
          {{ t('hist.deleteAction') }}
        </button>
        <div v-if="task.outputs && task.outputs.length" class="task-thumbs">
          <a
            v-for="img in task.outputs.slice(0, 3)"
            :key="img"
            :href="assetUrl(img)"
            target="_blank"
            class="thumb"
          >
            <img :src="assetUrl(img)" :alt="img" loading="lazy" />
          </a>
          <span v-if="task.outputs.length > 3" class="more mono">+{{ task.outputs.length - 3 }}</span>
        </div>
      </div>
    </div>
    <LogModal v-model="logVisible" :task="logTask" />
  </section>
</template>

<style scoped>
.history {
  max-height: 480px;
  overflow-y: auto;
}
.head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}
.head h3 {
  margin: 0;
  font-size: 14px;
}
.head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}
.count {
  font-size: 11px;
  color: var(--text-faint);
}
.btn-sm {
  padding: 4px 10px;
  font-size: 12px;
}
.empty {
  color: var(--text-faint);
  font-size: 13px;
  padding: 16px 0;
  text-align: center;
}
.task {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  padding: 10px 0;
  border-top: 1px solid var(--border);
}
.task:first-of-type {
  border-top: none;
}
.task-main {
  flex: 1;
  min-width: 0;
}
.task-del {
  flex: none;
  align-self: flex-start;
  margin-top: 2px;
  padding: 3px 8px;
  font-size: 11px;
  opacity: 0.65;
  transition: opacity 0.15s;
}
.task:hover .task-del,
.task-del:focus {
  opacity: 1;
}
.task-line1 {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  font-size: 12px;
}
.type {
  color: var(--text);
  font-weight: 600;
}
.model {
  font-size: 11px;
  color: var(--text-dim);
}
.time {
  font-size: 11px;
  color: var(--text-faint);
  margin-left: auto;
}
.task-prompt {
  margin-top: 4px;
  font-size: 12px;
  color: var(--text-dim);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.task-error {
  margin-top: 4px;
  font-size: 11px;
  color: var(--danger, #ef4444);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.task-line2 {
  margin-top: 4px;
  display: flex;
  gap: 12px;
  font-size: 11px;
  color: var(--text-faint);
}
.task-thumbs {
  display: flex;
  gap: 6px;
  flex-shrink: 0;
  align-items: center;
}
.thumb {
  width: 48px;
  height: 48px;
  border-radius: 6px;
  overflow: hidden;
  border: 1px solid var(--border);
  display: block;
}
.thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.more {
  font-size: 11px;
  color: var(--text-faint);
}
</style>
