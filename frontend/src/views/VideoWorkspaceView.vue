<script setup lang="ts">
import { useRoute } from 'vue-router'
import { useI18n } from '@/i18n'
import SetupBadge from '@/components/SetupBadge.vue'

const route = useRoute()
const { t } = useI18n()

const subTabs = [
  { labelKey: 'ws.video.t2v', icon: '🎬', to: '/workspace/video/text-to-video', key: 'text-to-video' },
  { labelKey: 'ws.video.i2v', icon: '🖼', to: '/workspace/video/image-to-video', key: 'image-to-video' },
  { labelKey: 'ws.video.motion', icon: '🏃', to: '/workspace/video/motion', key: 'motion' },
  { labelKey: 'ws.video.upscale', icon: '🔍', to: '/workspace/video/upscale', key: 'upscale' },
]

function activeKey(): string {
  return route.path.split('/')[3] ?? 'text-to-video'
}
</script>

<template>
  <div class="workspace">
    <!-- 工作台子 tab 条（与图像工作台同风格） -->
    <div class="ws-tabs">
      <RouterLink
        v-for="tab in subTabs"
        :key="tab.to"
        :to="tab.to"
        class="ws-tab"
        :class="{ active: activeKey() === tab.key }"
      >
        <span class="ws-icon">{{ tab.icon }}</span>
        {{ t(tab.labelKey) }}
      </RouterLink>
    </div>

    <div class="ws-body">
      <aside class="sidebar card">
        <section>
          <h3 class="sec-title">{{ t('sidebar.videoModel') }}</h3>
          <div class="model-row">
            <div class="model-name mono">MiniMax-H3</div>
            <SetupBadge setup-key="video" :model-name="t('setup.label.video')" />
          </div>
          <p class="side-hint">{{ t('video.hint') }}</p>
        </section>
        <section>
          <h3 class="sec-title">{{ t('sidebar.note') }}</h3>
          <p class="side-hint">{{ t('video.note') }}</p>
        </section>
      </aside>
      <main class="ws-main">
        <RouterView />
      </main>
    </div>
  </div>
</template>

<style scoped>
.workspace {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
}
.ws-tabs {
  position: relative;
  display: flex;
  gap: 8px;
  padding: 18px 16px 10px;
  background: var(--glass-bg);
  backdrop-filter: blur(10px);
  -webkit-backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--border);
  flex-shrink: 0;
}
.ws-tabs::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  bottom: -1px;
  height: 1px;
  background: linear-gradient(90deg, var(--primary), transparent 70%);
  opacity: 0.4;
}
.ws-tab {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 7px 16px;
  border-radius: 999px;
  color: var(--text-dim);
  text-decoration: none;
  font-size: 13px;
  border: 1px solid transparent;
  transition: all 0.15s;
}
.ws-tab:hover {
  color: var(--text);
  background: rgba(255, 255, 255, 0.06);
  border-color: var(--glass-border);
}
.ws-tab.active {
  color: #fff;
  background: var(--gradient-brand);
  border-color: transparent;
  box-shadow: 0 4px 14px rgba(99, 102, 241, 0.35);
}
.ws-icon {
  font-size: 14px;
  line-height: 1;
}
.ws-body {
  display: flex;
  flex: 1;
  min-height: 0;
  gap: 16px;
  padding: 16px;
}
.sidebar {
  width: 240px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  gap: 16px;
  align-self: flex-start;
}
.sec-title {
  margin: 0 0 8px;
  font-size: 13px;
  color: var(--text-dim);
}
.model-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.model-name {
  font-size: 13px;
}
.side-hint {
  margin: 8px 0 0;
  font-size: 12px;
  color: var(--text-faint);
  line-height: 1.5;
}
.ws-main {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

@media (max-width: 640px) {
  .ws-body {
    flex-direction: column;
    padding: 12px;
    gap: 12px;
  }
  .sidebar {
    display: none;
  }
  .ws-tabs {
    padding: 12px 12px 8px;
    overflow-x: auto;
  }
  .ws-tab {
    white-space: nowrap;
  }
}
</style>
