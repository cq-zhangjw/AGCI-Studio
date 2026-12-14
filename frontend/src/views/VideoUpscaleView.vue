<script setup lang="ts">
import Badge from '@/components/Badge.vue'
</script>

<template>
  <div class="placeholder card">
    <Badge type="warn" :dot="false">预留功能</Badge>
    <h2>视频超分放大</h2>
    <p>对已有视频进行超分放大，支持倍数与帧数对齐。</p>
    <p class="sub">超分引擎待接入，开放后可在本页提交。</p>
  </div>
</template>

<style scoped>
.placeholder {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-height: 320px;
  align-items: flex-start;
  justify-content: center;
  padding: 32px;
}
h2 {
  margin: 4px 0 0;
  font-size: 18px;
}
p {
  margin: 0;
  color: var(--text-dim);
  font-size: 13px;
}
.sub {
  color: var(--text-faint);
  font-size: 12px;
}
</style>
