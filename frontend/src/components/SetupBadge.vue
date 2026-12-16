<script setup lang="ts">
// 通用「就位状态 / 一键配置」徽标：
// 按配置分组 key 调后端检查 CLI 与模型是否就位；未就位时点击弹出安装进度弹框。
// 复用于视频 / 音频 / 超分等非图像分组，与图像模型侧栏的配置入口保持同一套交互。
import { onMounted, ref } from 'vue'
import { api } from '@/api/client'
import { useI18n } from '@/i18n'
import InstallModal from './InstallModal.vue'

const props = defineProps<{
  /** 安装分组 key：video / audio / upscale / llm / decide 或图像模型 id */
  setupKey: string
  /** 弹框标题中展示的名称 */
  modelName: string
}>()

const { t } = useI18n()
const ready = ref<boolean | null>(null)
const installOpen = ref(false)

async function check() {
  try {
    const res = await api.setupCheck(props.setupKey)
    ready.value = res.ready
  } catch {
    ready.value = null
  }
}

function onDone() {
  installOpen.value = false
  check()
}

onMounted(check)
</script>

<template>
  <InstallModal v-model="installOpen" :install-key="setupKey" :model-name="modelName" @done="onDone" />
  <span v-if="ready === null" class="badge badge-idle">—</span>
  <span v-else-if="ready" class="badge badge-ok">{{ t('setup.ready') }}</span>
  <button v-else class="badge badge-setup" @click="installOpen = true">
    {{ t('setup.configure') }}
  </button>
</template>
