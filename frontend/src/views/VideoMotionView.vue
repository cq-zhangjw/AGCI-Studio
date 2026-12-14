<script setup lang="ts">
import Badge from '@/components/Badge.vue'
</script>

<template>
  <div class="placeholder card">
    <Badge type="warn" :dot="false">预留功能</Badge>
    <h2>视频动作迁移</h2>
    <p>上传参考视频，将其中的动作迁移到目标画面（H3 ref2va + 参考视频）。</p>
    <p class="sub">接口与页面已预留，引擎联调完成后开放提交。</p>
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
