import { createRouter, createWebHashHistory } from 'vue-router'

const router = createRouter({
  history: createWebHashHistory(),
  routes: [
    {
      path: '/',
      name: 'home',
      component: () => import('@/views/HomeView.vue'),
    },
    {
      path: '/video',
      name: 'video-home',
      component: () => import('@/views/VideoHomeView.vue'),
    },
    {
      path: '/workspace',
      component: () => import('@/views/WorkspaceView.vue'),
      children: [
        { path: '', redirect: '/workspace/text-to-image' },
        { path: 'text-to-image', name: 'text-to-image', component: () => import('@/views/TextToImageView.vue') },
        { path: 'edit', name: 'edit', component: () => import('@/views/EditImageView.vue') },
        { path: 'refine', name: 'refine', component: () => import('@/views/RefineView.vue') },
        { path: 'koutu', name: 'koutu', component: () => import('@/views/KoutuView.vue') },
        { path: 'upscale', name: 'upscale', component: () => import('@/views/UpscaleView.vue') },
        { path: 'outpaint', name: 'outpaint', component: () => import('@/views/OutpaintView.vue') },
      ],
    },
    {
      path: '/workspace/video',
      component: () => import('@/views/VideoWorkspaceView.vue'),
      children: [
        { path: '', redirect: '/workspace/video/text-to-video' },
        { path: 'text-to-video', name: 'text-to-video', component: () => import('@/views/VideoTextToVideoView.vue') },
        { path: 'image-to-video', name: 'image-to-video', component: () => import('@/views/VideoImageToVideoView.vue') },
        { path: 'motion', name: 'video-motion', component: () => import('@/views/VideoMotionView.vue') },
        { path: 'upscale', name: 'video-upscale', component: () => import('@/views/VideoUpscaleView.vue') },
      ],
    },
    {
      path: '/audio',
      name: 'audio-home',
      component: () => import('@/views/AudioHomeView.vue'),
    },
    {
      path: '/workspace/audio',
      component: () => import('@/views/AudioWorkspaceView.vue'),
      children: [
        { path: '', redirect: '/workspace/audio/text-to-speech' },
        { path: 'text-to-speech', name: 'text-to-speech', component: () => import('@/views/AudioTextToSpeechView.vue') },
        { path: 'voice-design', name: 'voice-design', component: () => import('@/views/AudioVoiceDesignView.vue') },
        { path: 'voice-clone', name: 'voice-clone', component: () => import('@/views/AudioVoiceCloneView.vue') },
        { path: 'voice-library', name: 'voice-library', component: () => import('@/views/AudioVoiceLibraryView.vue') },
        { path: 'novel-dub', name: 'novel-dub', component: () => import('@/views/AudioNovelDubView.vue') },
      ],
    },
    // 旧路由兼容：重定向到工作台子页
    { path: '/text-to-image', redirect: '/workspace/text-to-image' },
    { path: '/edit', redirect: '/workspace/edit' },
    { path: '/refine', redirect: '/workspace/refine' },
    { path: '/upscale', redirect: '/workspace/upscale' },
    { path: '/outpaint', redirect: '/workspace/outpaint' },
  ],
})

export default router
