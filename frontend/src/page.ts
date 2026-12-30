import { computed, onMounted, onUnmounted, readonly, ref } from 'vue'

export const PAGES = [
  { id: 'ranking', label: '策略排行' },
  { id: 'next', label: '下期組合' },
  { id: 'status', label: '系統狀態' },
] as const

export type PageId = (typeof PAGES)[number]['id']

const hash = ref(window.location.hash)
const sync = () => {
  hash.value = window.location.hash
}

function split(value: string): [string, URLSearchParams] {
  const [id = '', query = ''] = value.replace(/^#\//, '').split('?')
  return [id, new URLSearchParams(query)]
}

/** 目前頁面跟著網址走，重新整理或按上一頁都會停在正確的頁面。 */
export function usePage() {
  onMounted(() => {
    sync()
    window.addEventListener('hashchange', sync)
  })
  onUnmounted(() => window.removeEventListener('hashchange', sync))
  return computed<PageId>(() => {
    const [id] = split(hash.value)
    return PAGES.find((page) => page.id === id)?.id ?? 'ranking'
  })
}

/** 網址裡的條件。`add` 為真時留下一筆瀏覽紀錄，按上一頁可以回到原狀。 */
export function useQuery() {
  const values = computed(() => Object.fromEntries(split(hash.value)[1]) as Record<string, string>)
  function set(changes: Record<string, string | null>, add = false) {
    const [id, query] = split(window.location.hash)
    for (const [key, value] of Object.entries(changes)) {
      if (value === null) query.delete(key)
      else query.set(key, value)
    }
    const next = `#/${id || 'ranking'}${query.size ? `?${query}` : ''}`
    if (add) window.history.pushState(null, '', next)
    else window.history.replaceState(null, '', next)
    sync()
  }
  return { values: readonly(values), set }
}
