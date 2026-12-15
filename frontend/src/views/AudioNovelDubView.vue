<script setup lang="ts">
import FieldGroup from '@/components/FieldGroup.vue'
import Badge from '@/components/Badge.vue'

const placeholderText = ''
</script>

<template>
  <div class="workspace">
    <section class="panel card">
      <h2 class="panel-title">
        小说配音
        <Badge type="warn" :dot="true">待开发</Badge>
      </h2>

      <FieldGroup title="小说文本">
        <textarea
          :value="placeholderText"
          rows="6"
          disabled
          placeholder="长文本分段合成、多角色音色分配与音轨拼接，将在后续版本开放"
        />
      </FieldGroup>

      <div class="execute">
        <button class="btn generate" disabled>待开发</button>
        <p class="queue-hint">规划能力：按句/段切分（≤200 字/段）逐段合成 → 拼接音轨；多角色音色映射、段落停顿与语速控制；合并为单部 WAV / 分章专辑。</p>
      </div>
    </section>

    <section class="panel card result-panel">
      <h2 class="panel-title">
        结果
        <Badge type="idle">空闲</Badge>
      </h2>
      <div class="preview-area">
        <div class="preview-placeholder">小说配音功能待开发，敬请期待</div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.workspace {
  display: grid;
  grid-template-columns: 360px 1fr;
  gap: 16px;
  align-items: start;
}
.panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.panel-title {
  margin: 0 0 4px;
  font-size: 15px;
  display: flex;
  align-items: center;
  gap: 8px;
}
textarea {
  width: 100%;
  padding: 9px 11px;
  border: 1px solid var(--border);
  border-radius: var(--radius);
  background: var(--bg-elev);
  color: var(--text);
  resize: vertical;
}
.execute {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 4px;
}
.btn.generate {
  width: 100%;
}
.queue-hint {
  font-size: 12px;
  color: var(--text-faint);
  line-height: 1.6;
}
.result-panel {
  min-width: 0;
}
.preview-area {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-height: 0;
  border: 1px dashed var(--border);
  border-radius: 12px;
  padding: 12px;
  background: rgba(255, 255, 255, 0.02);
  overflow: hidden;
}
.preview-placeholder {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 220px;
  color: var(--text-faint);
  font-size: 13px;
}

@media (max-width: 640px) {
  .workspace {
    grid-template-columns: 1fr;
    gap: 12px;
  }
  .result-split,
  .two-col,
  .fields-grid {
    grid-template-columns: 1fr;
  }
  .result-split,
  .history-area {
    height: auto;
    min-height: 0;
  }
  .preview-area {
    min-height: 280px;
  }
}
</style>
