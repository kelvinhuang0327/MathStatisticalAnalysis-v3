<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'

import { useRequest, type GroupLevel, type RankingPage } from '../api'
import { percent } from '../format'

const props = defineProps<{ category: string; periods: number; item: GroupLevel }>()
const card = ref<HTMLElement | null>(null)
const visible = ref(false)
const hasObserver = typeof IntersectionObserver !== 'undefined'
const available = computed(() => props.item.code && props.item.expected !== null)

// 組數對照只回傳期望值。卡片進入畫面才讀取同期間的排行，避免一次要求所有組數。
let observer: IntersectionObserver | undefined
onMounted(() => {
  if (!available.value || !hasObserver || !card.value) return
  observer = new IntersectionObserver((entries) => {
    if (entries.some((entry) => entry.isIntersecting)) {
      visible.value = true
      observer?.disconnect()
    }
  })
  observer.observe(card.value)
})
onUnmounted(() => observer?.disconnect())

const { data, problem, loading, load } = useRequest<RankingPage>(() =>
  visible.value && available.value
    ? `/api/ranking?category=${encodeURIComponent(props.category)}&groups=${props.item.groups}&window=750`
    : null,
)

// 最高期望策略不一定排第一。比對失敗時不顯示其他策略或舊期間的數字。
const row = computed(() => {
  const page = data.value
  if (
    !page ||
    page.category !== props.category ||
    page.groups !== props.item.groups ||
    page.window !== '750' ||
    page.periods !== props.periods
  ) return null
  return page.rows.find(
    (candidate) => candidate.code === props.item.code && candidate.expected === props.item.expected,
  )
})
</script>

<template>
  <div ref="card" class="metric-actual">
    <dt>實際達標率</dt>
    <dd v-if="!available">沒有可對照的完整策略</dd>
    <dd v-else-if="!hasObserver && !visible">
      <button type="button" class="quiet" @click="visible = true">載入實際達標率</button>
    </dd>
    <dd v-else-if="!visible || loading" class="soft">讀取中…</dd>
    <dd v-else-if="problem || !row" class="rate-error">
      {{ problem ?? '排行資料和組數對照不一致，未顯示實際達標率。' }}
      <button type="button" class="quiet" @click="load">重新讀取</button>
    </dd>
    <dd v-else-if="row.rate === null">目前沒有實際達標率資料</dd>
    <dd v-else>{{ percent(row.rate) }}</dd>
  </div>
</template>

<style scoped>
.rate-error {
  color: var(--problem);
}
</style>
