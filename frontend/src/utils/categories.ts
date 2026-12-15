/**
 * 作品分类共享工具：分类字典来自后端 /api/categories（单一事实源 config/categories.json）。
 * 前端展示、下拉、主页筛选、标签映射统一从这里取，避免各处硬编码。
 *
 * 缓存放在 ref 中，保证异步加载完成后，依赖 cachedCategories() 的 computed
 * （如主页分类筛选条）能自动重算。
 */

import { ref } from 'vue'
import { api } from '@/api/client'
import { translate } from '@/i18n'
import type { CategoryMeta } from '@/types'

const cacheRef = ref<CategoryMeta[]>([])
let defaultKey = ''
let inflight: Promise<CategoryMeta[]> | null = null

/** 加载分类字典（并发去重；命中缓存直接返回）。 */
export function loadCategories(force = false): Promise<CategoryMeta[]> {
  if (cacheRef.value.length && !force) return Promise.resolve(cacheRef.value)
  if (inflight) return inflight
  inflight = api
    .categories()
    .then((res) => {
      cacheRef.value = res.categories
      defaultKey = res.default
      inflight = null
      return cacheRef.value
    })
    .catch(() => {
      inflight = null
      return cacheRef.value
    })
  return inflight
}

/** 已缓存的分类列表（未加载时为空，调用前请先 loadCategories）。 */
export function cachedCategories(): CategoryMeta[] {
  return cacheRef.value
}

export function defaultCategory(): string {
  return defaultKey || 'landscape'
}

/** 按 key 取展示名：优先 i18n 覆盖 → 后端字典 label → 原 key。 */
export function labelOf(key?: string | null, fallback?: string): string {
  if (!key) return fallback ?? ''
  const i18nKey = `category.${key}`
  const localized = translate(i18nKey)
  if (localized && localized !== i18nKey) return localized
  const hit = cacheRef.value.find((c) => c.key === key)
  return hit?.label ?? fallback ?? key
}
