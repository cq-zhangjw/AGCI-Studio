<script setup lang="ts">
import { computed, onMounted, onUnmounted } from 'vue'
import { useRoute } from 'vue-router'
import { useModelStore } from '@/stores/model'
import { useI18n, type Locale } from '@/i18n'

const route = useRoute()
const store = useModelStore()
const { t, locale, setLocale, locales } = useI18n()

const tabs = [
  {
    key: 'nav.image',
    to: '/',
    match: (p: string) => p !== '/video' && !p.startsWith('/workspace/video') && p !== '/audio' && !p.startsWith('/workspace/audio'),
  },
  { key: 'nav.video', to: '/video', match: (p: string) => p === '/video' || p.startsWith('/workspace/video') },
  { key: 'nav.audio', to: '/audio', match: (p: string) => p === '/audio' || p.startsWith('/workspace/audio') },
]

function isActive(tab: { match: (p: string) => boolean }): boolean {
  return tab.match(route.path)
}

function onLocaleChange(e: Event) {
  setLocale((e.target as HTMLSelectElement).value as Locale)
}

const gpuOk = computed(() => store.gpu.available === true)

function cpuText(): string {
  return store.cpu.percent != null ? `${store.cpu.percent.toFixed(0)}%` : '--'
}

function memText(): string {
  return store.memory.percent != null ? `${store.memory.percent.toFixed(0)}%` : '--'
}

let timer: number | undefined
onMounted(() => {
  store.refresh()
  timer = window.setInterval(() => store.refresh(), 5000)
})
onUnmounted(() => {
  if (timer) window.clearInterval(timer)
})
</script>

<template>
  <header class="header">
    <div class="logo">
      <span class="logo-mark">AI</span>
      <span class="logo-text">{{ t('app.logo') }}</span>
    </div>
    <nav class="tabs">
      <RouterLink v-for="tab in tabs" :key="tab.to" :to="tab.to" class="tab" :class="{ active: isActive(tab) }">
        {{ t(tab.key) }}
      </RouterLink>
    </nav>
    <div class="header-right">
      <span class="gpu-mini gpu-status" :class="{ ok: gpuOk }" :title="t('status.gpuTitle')">
        <span class="gpu-dot" />
        {{ gpuOk ? t('status.gpuReady') : t('status.gpuOffline') }}
      </span>
      <span class="gpu-mini sys-cpu" :title="t('status.cpuTitle')">{{ t('status.cpu', { val: cpuText() }) }}</span>
      <span class="gpu-mini sys-mem" :title="t('status.memTitle')">{{ t('status.mem', { val: memText() }) }}</span>
      <select class="lang-select" :value="locale" :title="t('lang.label')" @change="onLocaleChange">
        <option v-for="l in locales" :key="l.value" :value="l.value">{{ l.label }}</option>
      </select>
      <span class="icon-btn aux-btn" :title="t('status.settings')">⚙</span>
      <span class="icon-btn aux-btn" :title="t('status.help')">?</span>
    </div>
  </header>
</template>

<style scoped>
.header {
  position: relative;
  display: flex;
  align-items: center;
  gap: 24px;
  padding: 0 20px;
  height: var(--header-h);
  background: var(--bg-elev);
  border-bottom: 1px solid var(--border);
  flex-shrink: 0;
  z-index: 10;
}
.header::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  bottom: -1px;
  height: 1px;
  background: linear-gradient(90deg, var(--primary), transparent 70%);
  opacity: 0.5;
}
.logo {
  display: flex;
  align-items: center;
  gap: 10px;
  font-weight: 700;
  font-size: 15px;
}
.logo-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border-radius: 8px;
  background: var(--gradient-brand);
  color: #fff;
  font-size: 12px;
  font-weight: 800;
  box-shadow: 0 2px 8px rgba(99, 102, 241, 0.35);
}
.logo-text {
  letter-spacing: 0.2px;
}
.tabs {
  display: flex;
  gap: 6px;
  flex: 1;
}
.tab {
  padding: 8px 18px;
  border-radius: 999px;
  color: var(--text-dim);
  text-decoration: none;
  font-size: 14px;
  border: 1px solid transparent;
  transition: all 0.15s;
}
.tab:hover {
  color: var(--text);
  background: rgba(255, 255, 255, 0.06);
  border-color: var(--glass-border);
}
.tab.active {
  color: #fff;
  background: var(--gradient-brand);
  border-color: transparent;
  box-shadow: 0 3px 12px rgba(99, 102, 241, 0.35);
}
.header-right {
  display: flex;
  align-items: center;
  gap: 8px;
}
.gpu-mini {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 12px;
  border-radius: 999px;
  font-size: var(--font-size-xs);
  font-weight: 600;
  color: var(--text-dim);
  background: var(--panel);
  border: 1px solid var(--border);
}
.gpu-mini.ok {
  color: var(--success);
  border-color: rgba(34, 197, 94, 0.35);
  background: rgba(34, 197, 94, 0.08);
}
.gpu-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--text-faint);
}
.gpu-mini.ok .gpu-dot {
  background: var(--success);
  box-shadow: 0 0 6px rgba(34, 197, 94, 0.7);
}
.icon-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 6px;
  color: var(--text-dim);
  cursor: pointer;
}
.icon-btn:hover {
  background: var(--panel);
  color: var(--text);
}
.lang-select {
  display: inline-flex;
  align-items: center;
  padding: 4px 10px;
  border-radius: 999px;
  font-size: var(--font-size-xs);
  font-weight: 600;
  color: var(--text-dim);
  background: var(--panel);
  border: 1px solid var(--border);
  cursor: pointer;
  outline: none;
}
.lang-select option {
  background: var(--bg-elev);
  color: var(--text);
}

@media (max-width: 640px) {
  .header {
    padding: 0 12px;
    gap: 10px;
  }
  .logo-text {
    display: none;
  }
  .tabs {
    gap: 4px;
  }
  .tab {
    padding: 6px 12px;
    font-size: 13px;
  }
  .sys-cpu,
  .sys-mem,
  .aux-btn {
    display: none;
  }
  .gpu-status {
    padding: 3px 10px;
  }
}
</style>
