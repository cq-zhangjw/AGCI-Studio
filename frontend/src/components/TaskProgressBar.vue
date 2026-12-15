<script setup lang="ts">
import { computed } from 'vue'
import type { TaskDetail } from '@/types'
import { useI18n } from '@/i18n'

const props = defineProps<{ task: TaskDetail }>()
const { t } = useI18n()

const percent = computed(() => props.task.progress.percent ?? 0)

const statusMeta = computed(() => {
  switch (props.task.status) {
    case 'succeeded':
      return { cls: 'badge-ok', label: t('status.done') }
    case 'failed':
      return { cls: 'badge-danger', label: t('status.failed') }
    case 'cancelled':
      return { cls: 'badge-idle', label: t('status.cancelled') }
    case 'running':
      return { cls: 'badge-warn', label: t('status.running') }
    default:
      return { cls: 'badge-idle', label: t('status.queued') }
  }
})

const typeLabel: Record<string, string> = {
  'text-to-image': 'type.text-to-image',
  edit: 'type.edit',
  outpaint: 'type.outpaint',
  upscale: 'type.upscale',
  'upscale-folder': 'type.upscale-folder',
}

function typeOf(type: string): string {
  const key = typeLabel[type]
  return key ? t(key) : type
}
</script>

<template>
  <div class="task-card card">
    <div class="task-head">
      <span class="task-type">{{ typeOf(task.type) }}</span>
      <span class="badge" :class="statusMeta.cls">{{ statusMeta.label }}</span>
    </div>
    <div class="task-id mono">{{ task.id }}</div>
    <div class="task-phase">{{ task.message || task.progress.phase }}</div>
    <div class="bar-wrap">
      <div class="bar" :style="{ width: percent + '%' }"></div>
    </div>
    <div class="task-meta">
      <span class="mono">{{ task.progress.step }}/{{ task.progress.total }} · {{ percent }}%</span>
      <span v-if="task.elapsed_seconds != null" class="mono">{{ task.elapsed_seconds.toFixed(1) }}s</span>
    </div>
    <div v-if="task.error" class="task-error">{{ task.error }}</div>
    <div v-if="task.outputs.length" class="task-outputs">
      <a
        v-for="(o, i) in task.outputs"
        :key="o"
        :href="o"
        target="_blank"
        class="out-link"
      >{{ t('progress.result', { n: i + 1 }) }}</a>
    </div>
  </div>
</template>

<style scoped>
.task-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.task-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.task-type {
  font-size: 13px;
  font-weight: 600;
}
.task-id {
  font-size: 11px;
  color: var(--text-faint);
}
.task-phase {
  font-size: 12px;
  color: var(--text-dim);
}
.bar-wrap {
  height: 6px;
  border-radius: 3px;
  background: var(--bg-elev);
  overflow: hidden;
}
.bar {
  height: 100%;
  background: var(--primary);
  transition: width 0.4s;
}
.task-meta {
  display: flex;
  justify-content: space-between;
  font-size: 11px;
  color: var(--text-faint);
}
.task-error {
  font-size: 12px;
  color: var(--danger);
  word-break: break-all;
}
.task-outputs {
  display: flex;
  gap: 8px;
}
.out-link {
  font-size: 12px;
  color: var(--primary);
}
</style>
