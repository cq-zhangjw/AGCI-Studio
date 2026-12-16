import { computed, onScopeDispose, ref } from 'vue'
import { messages, type Messages } from './messages'

export type Locale = 'zh' | 'en' | 'ja'

export const LOCALES: { value: Locale; label: string }[] = [
  { value: 'zh', label: '简体中文' },
  { value: 'en', label: 'English' },
  { value: 'ja', label: '日本語' },
]

const STORAGE_KEY = 'agci-locale'

/** 依据浏览器语言前缀匹配受支持语种，无法识别时回退中文。 */
function detectLocale(): Locale {
  if (typeof localStorage !== 'undefined') {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (saved === 'zh' || saved === 'en' || saved === 'ja') return saved
  }
  if (typeof navigator !== 'undefined') {
    const nav = (navigator.language || 'zh').toLowerCase()
    if (nav.startsWith('zh')) return 'zh'
    if (nav.startsWith('en')) return 'en'
    if (nav.startsWith('ja')) return 'ja'
  }
  return 'zh'
}

let current: Locale = detectLocale()

/** 响应式订阅：locale 切换后通知所有 useI18n() 订阅者。 */
const listeners = new Set<() => void>()

function emit() {
  listeners.forEach((fn) => fn())
}

export function getLocale(): Locale {
  return current
}

export function setLocale(locale: Locale): void {
  if (locale === current) return
  current = locale
  try {
    localStorage.setItem(STORAGE_KEY, locale)
  } catch {
    /* 隐私模式等场景下忽略写入失败 */
  }
  emit()
}

export function subscribeLocale(fn: () => void): () => void {
  listeners.add(fn)
  return () => {
    listeners.delete(fn)
  }
}

type Params = Record<string, string | number>

function interpolate(text: string, params?: Params): string {
  if (!params) return text
  return text.replace(/\{(\w+)\}/g, (_, key: string) =>
    params[key] != null ? String(params[key]) : `{${key}}`,
  )
}

/** 翻译：优先当前语种 → 中文兜底 → 返回 key 本身。 */
export function translate(key: string, params?: Params): string {
  const base = messages[current]
  const hit = base[key] ?? messages.zh[key] ?? key
  return interpolate(hit, params)
}

/** 组件内使用：t(key)、locale、setLocale、可选语种列表。 */
export function useI18n() {
  const locale = ref<Locale>(getLocale())
  const unsubscribe = subscribeLocale(() => {
    locale.value = getLocale()
  })
  onScopeDispose(unsubscribe)

  const t = (key: string, params?: Params): string => {
    // 读取 locale 建立响应式依赖：切换语种后，凡是调用 t() 的组件都会随
    // locale 变化重新渲染，避免出现“切到日语再切回来仍停留旧语种”。
    void locale.value
    return translate(key, params)
  }

  return {
    t,
    locale: computed(() => locale.value),
    setLocale,
    locales: LOCALES,
  }
}

export type { Messages }
