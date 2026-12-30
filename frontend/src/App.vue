<script setup lang="ts">
import { watchEffect } from 'vue'

import { PAGES, usePage } from './page'
import { useTheme } from './theme'
import NextView from './views/NextView.vue'
import RankingView from './views/RankingView.vue'
import StatusView from './views/StatusView.vue'

const page = usePage()
const { theme, toggle } = useTheme()
const views = { ranking: RankingView, next: NextView, status: StatusView }
watchEffect(() => {
  document.title = `${PAGES.find((item) => item.id === page.value)?.label} · MSA`
})
</script>

<template>
  <header class="bar">
    <nav aria-label="主要頁面">
      <a
        v-for="item in PAGES"
        :key="item.id"
        :href="`#/${item.id}`"
        :aria-current="item.id === page ? 'page' : undefined"
        >{{ item.label }}</a
      >
    </nav>
    <button type="button" class="quiet" @click="toggle">
      {{ theme === 'dark' ? '改用淺色' : '改用深色' }}
    </button>
  </header>
  <main>
    <component :is="views[page]" />
  </main>
</template>
