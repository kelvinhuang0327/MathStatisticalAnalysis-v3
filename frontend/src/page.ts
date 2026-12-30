import { onMounted, onUnmounted, ref } from 'vue'

export const PAGES = [
  { id: 'ranking', label: '策略排行' },
  { id: 'next', label: '下期組合' },
  { id: 'status', label: '系統狀態' },
] as const

export type PageId = (typeof PAGES)[number]['id']

function current(): PageId {
  const id = window.location.hash.slice(2)
  return PAGES.find((page) => page.id === id)?.id ?? 'ranking'
}

/** 目前頁面跟著網址走，重新整理或按上一頁都會停在正確的頁面。 */
export function usePage() {
  const page = ref<PageId>(current())
  const sync = () => {
    page.value = current()
  }
  onMounted(() => window.addEventListener('hashchange', sync))
  onUnmounted(() => window.removeEventListener('hashchange', sync))
  return page
}
