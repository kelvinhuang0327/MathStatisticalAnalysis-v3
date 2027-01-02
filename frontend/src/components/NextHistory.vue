<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useRequest, type HistoryPage, type PreviousResultPage } from '../api'
import ProblemNote from './ProblemNote.vue'
import { percent } from '../format'

const props = defineProps<{ category: string; groups: number | null }>()

const everyGroup = ref(false)
const resultPath = computed(() => {
  const params = new URLSearchParams({ category: props.category })
  if (props.groups !== null && !everyGroup.value) params.set('groups', String(props.groups))
  return `/api/previous-result?${params}`
})
const result = useRequest<PreviousResultPage>(() => resultPath.value)

const historyOpen = ref(false)
const periodInput = ref('')
const queryError = ref<string | null>(null)
const query = ref<{ period: number | null; before: number | null }>({ period: null, before: null })
const pages = ref<HistoryPage[]>([])
const historyPath = computed(() => {
  if (!historyOpen.value) return null
  const params = new URLSearchParams({ category: props.category })
  if (query.value.period !== null) params.set('period', String(query.value.period))
  else if (query.value.before !== null) params.set('before', String(query.value.before))
  return `/api/history?${params}`
})
const history = useRequest<HistoryPage>(() => historyPath.value)

watch(history.data, (page) => {
  if (!page) return
  if (query.value.period !== null || query.value.before === null) pages.value = [page]
  else pages.value = [...pages.value, page]
})

watch(
  () => props.category,
  () => {
    historyOpen.value = false
    periodInput.value = ''
    queryError.value = null
    query.value = { period: null, before: null }
    pages.value = []
  },
)

const historyRecords = computed(() => pages.value.flatMap((page) => page.records))
const historyMessage = computed(
  () => queryError.value ?? pages.value.at(-1)?.message ?? null,
)
const missingReasons = computed(() =>
  Object.entries(result.data.value?.missing_reasons ?? {}).filter(([, count]) => count > 0),
)

function toggleHistory() {
  if (historyOpen.value) {
    historyOpen.value = false
    return
  }
  queryError.value = null
  pages.value = []
  query.value = { period: null, before: null }
  historyOpen.value = true
}

function look(period: number | null) {
  queryError.value = null
  // 和目前的查詢相同時不會重新讀取，所以不能清掉畫面上的內容。
  if (query.value.period === period && query.value.before === null) return
  pages.value = []
  query.value = { period, before: null }
}

function findPeriod() {
  const period = Number(periodInput.value)
  if (!Number.isSafeInteger(period) || period <= 0) {
    queryError.value = '請輸入有效期號。'
    return
  }
  look(period)
}

function loadMore() {
  const oldest = historyRecords.value.at(-1)?.period
  if (oldest !== undefined) {
    query.value = { period: null, before: oldest }
  }
}

const two = (number: number) => String(number).padStart(2, '0')
const strategyLink = (category: string, groups: number | null, code: string) =>
  `#/ranking?category=${category}&groups=${groups}&strategy=${code}`
</script>

<template>
  <section class="result-panel" aria-labelledby="previous-result-heading">
    <h2 id="previous-result-heading">上一期結果</h2>
    <p class="notice" role="note">只有一期，達標多半是碰巧，不能用來挑策略。</p>
    <ProblemNote v-if="result.problem.value" :message="result.problem.value" @retry="result.load" />
    <p v-else-if="!result.data.value" class="empty">讀取中…</p>
    <p v-else-if="result.data.value.period === null" class="empty">
      {{ result.data.value.message }}
    </p>
    <template v-else>
      <p class="facts">
        第 <strong>{{ result.data.value.period }}</strong> 期，{{ result.data.value.date }}。
        <span v-if="result.data.value.groups !== null">選定 {{ result.data.value.groups }} 組。</span>
        <span v-else>全部組數。</span>
      </p>
      <p v-if="groups !== null" class="actions">
        <button type="button" class="quiet" @click="everyGroup = !everyGroup">
          {{ everyGroup ? `只看 ${groups} 組` : '查看全部組數' }}
        </button>
      </p>
      <p class="result-numbers" aria-label="本期號碼">
        <span v-for="number in result.data.value.numbers" :key="number" class="ball">{{ two(number) }}</span>
        <span v-if="result.data.value.second !== null" class="ball second">＋{{ two(result.data.value.second) }}</span>
      </p>
      <dl class="result-metrics">
        <dt>有成績策略</dt><dd>{{ result.data.value.strategies }}</dd>
        <dt>達標數</dt><dd>{{ result.data.value.successes }} / {{ result.data.value.strategies }}</dd>
        <dt>達標率</dt><dd>{{ percent(result.data.value.rate) }}</dd>
        <dt>平均期望達標率</dt><dd>{{ percent(result.data.value.expected) }}</dd>
        <dt>事前固定</dt><dd>{{ result.data.value.fixed }} 個</dd>
      </dl>
      <p v-if="result.data.value.message" class="empty">{{ result.data.value.message }}</p>
      <template v-if="result.data.value.strategies > 0">
        <p v-if="result.data.value.winners.length" class="result-label">達標策略</p>
        <ul v-if="result.data.value.winners.length" class="winner-list">
          <li v-for="winner in result.data.value.winners" :key="winner.code">
            <a :href="strategyLink(result.data.value.category, winner.groups, winner.code)">
              {{ winner.code }} · {{ winner.title }}
            </a>
          </li>
        </ul>
        <p v-else-if="result.data.value.strategies" class="soft">這一期沒有達標策略。</p>
        <p v-if="result.data.value.missing" class="soft">
          {{ result.data.value.missing }} 個策略沒有成績：
          <span v-for="([reason, count], index) in missingReasons" :key="reason">
            <template v-if="index">、</template>{{ reason }} {{ count }} 個
          </span>。
        </p>
      </template>
    </template>
  </section>

  <section class="history-panel" aria-labelledby="history-heading">
    <h2 id="history-heading">歷期號碼</h2>
    <button type="button" class="quiet" :aria-expanded="historyOpen" @click="toggleHistory">
      {{ historyOpen ? '收起歷期號碼' : '展開歷期號碼' }}
    </button>
    <div v-if="historyOpen" class="history-content">
      <form class="history-search" @submit.prevent="findPeriod">
        <label for="history-period">輸入期號</label>
        <input id="history-period" v-model="periodInput" type="number" min="1" inputmode="numeric" />
        <button type="submit">查找</button>
        <button v-if="query.period !== null || queryError" type="button" class="quiet" @click="look(null)">
          回到最新
        </button>
      </form>
      <ProblemNote v-if="history.problem.value" :message="history.problem.value" @retry="history.load" />
      <p v-else-if="!history.data.value" class="empty">讀取中…</p>
      <p v-else-if="historyMessage" class="empty">{{ historyMessage }}</p>
      <div v-else class="draw-list" aria-live="polite">
        <article v-for="draw in historyRecords" :key="draw.period" class="draw-row">
          <div class="draw-heading"><strong>第 {{ draw.period }} 期</strong><time>{{ draw.date }}</time></div>
          <p class="draw-numbers">
            <span v-for="number in draw.numbers" :key="number" class="ball">{{ two(number) }}</span>
            <span v-if="draw.second !== null" class="ball second">＋{{ two(draw.second) }}</span>
          </p>
        </article>
        <p v-if="history.data.value.more" class="actions">
          <button type="button" class="quiet" @click="loadMore">載入較早期次</button>
        </p>
      </div>
    </div>
  </section>
</template>

<style scoped>
.result-panel,
.history-panel,
.history-content,
.draw-list,
.draw-row {
  min-width: 0;
  max-width: 100%;
}

.result-numbers,
.draw-numbers {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin: 8px 0 16px;
}

.result-metrics {
  grid-template-columns: minmax(9em, max-content) minmax(0, 1fr);
  gap: 6px 16px;
  margin: 12px 0;
}

.result-label {
  margin-bottom: 0;
}

.winner-list {
  margin-top: 4px;
  padding-left: 22px;
  overflow-wrap: anywhere;
}

.history-panel {
  margin-top: 24px;
}

.history-search {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 12px 0;
}

.history-search input {
  width: min(12em, 100%);
  min-height: 36px;
  padding: 4px 8px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: var(--surface);
  color: var(--ink);
  font: inherit;
}

.draw-row {
  padding: 10px 0;
  border-bottom: 1px solid var(--line);
}

.draw-heading {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 16px;
  overflow-wrap: anywhere;
}

.draw-heading time {
  color: var(--ink-soft);
}

.draw-numbers {
  margin: 6px 0 0;
}

.ball.second {
  color: var(--accent);
}

@media (max-width: 600px) {
  .result-metrics {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    gap: 6px 12px;
  }

  .history-search input {
    min-width: 0;
    flex: 1 1 7em;
  }
}
</style>
