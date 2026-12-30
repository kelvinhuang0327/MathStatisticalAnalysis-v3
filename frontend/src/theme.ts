import { ref, watchEffect } from 'vue'

const KEY = 'msa-theme'
type Theme = 'dark' | 'light'

function saved(): Theme {
  try {
    return localStorage.getItem(KEY) === 'light' ? 'light' : 'dark'
  } catch {
    return 'dark'
  }
}

/** 預設深色；使用者切換後記住選擇。 */
export function useTheme() {
  const theme = ref<Theme>(saved())
  watchEffect(() => {
    document.documentElement.dataset.theme = theme.value
    try {
      localStorage.setItem(KEY, theme.value)
    } catch {
      // 瀏覽器不允許儲存時，只影響下次開啟的預設值。
    }
  })
  const toggle = () => {
    theme.value = theme.value === 'dark' ? 'light' : 'dark'
  }
  return { theme, toggle }
}
