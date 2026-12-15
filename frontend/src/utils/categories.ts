/**
 * 作品分类共享工具：分类字典来自后端 /api/categories（单一事实源 config/categories.json）。
 * 前端展示、下拉、主页筛选、标签映射统一从这里取，避免各处硬编码。
 */

import { api } from '@/api/client'
import type { CategoryMeta } from '@/types'

let cache: CategoryMeta[] | null = null
let defaultKey = ''
let inflight: Promise<CategoryMeta[]> | null = null

/** 加载分类字典（并发去重；命中缓存直接返回）。 */
export function loadCategories(force = false): Promise<CategoryMeta[]> {
  if (cache && !force) return Promise.resolve(cache)
  if (inflight) return inflight
  inflight = api
    .categories()
    .then((res) => {
      cache = res.categories
      defaultKey = res.default
      inflight = null
      return cache
    })
    .catch(() => {
      inflight = null
      return cache ?? []
    })
  return inflight
}

/** 已缓存的分类列表（未加载时为空，调用前请先 loadCategories）。 */
export function cachedCategories(): CategoryMeta[] {
  return cache ?? []
}

export function defaultCategory(): string {
  return defaultKey || 'landscape'
}

/** 按 key 取展示名；未命中返回 fallback（默认原 key）。 */
export function labelOf(key?: string | null, fallback?: string): string {
  if (!key) return fallback ?? ''
  const hit = cache?.find((c) => c.key === key)
  return hit?.label ?? fallback ?? key
}
