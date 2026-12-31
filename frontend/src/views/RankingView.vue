<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useRequest, type Options, type RankingPage } from '../api'
import ChoiceRow from '../components/ChoiceRow.vue'
import DistinctGroups from '../components/DistinctGroups.vue'
import GainExplanation from '../components/GainExplanation.vue'
import GainValue from '../components/GainValue.vue'
import ProblemNote from '../components/ProblemNote.vue'
import StrategyDrawer from '../components/StrategyDrawer.vue'
import { percent, probability } from '../format'
import { useQuery } from '../page'

const TOP = 10
const START = { groups: 5, window: '750' }
const BEYOND_LUCK_THRESHOLD = 0.05

const { values: query, set } = useQuery()
const options = useRequest<Options>(() => '/api/options')

const category = computed(() => {
  const all = options.data.value?.categories ?? []
  return all.find((item) => item.category === query.value.category) ?? all[0] ?? null
})
const groups = computed(() => {
  const all = category.value?.groups.map((item) => item.groups) ?? []
  const wanted = Number(query.value.groups) || START.groups
  // 換類別後沒有同樣的組數時，改用最接近的。
  return all.reduce<number | null>(
    (best, item) =>
      best === null || Math.abs(item - wanted) < Math.abs(best - wanted) ? item : best,
    null,
  )
})
const period = computed(() => {
  const all = options.data.value?.windows.map((item) => item.id) ?? []
  return all.find((id) => id === query.value.window) ?? START.window
})
const path = computed(() =>
  category.value && groups.value !== null
    ? `/api/ranking?category=${category.value.category}&groups=${groups.value}&window=${period.value}`
    : null,
)
const ranking = useRequest<RankingPage>(() => path.value)

const everything = ref(false)
const gains = ref(false)
watch(path, () => {
  everything.value = false
})
const ranked = computed(() => ranking.data.value?.rows.filter((row) => row.rank !== null) ?? [])
const unranked = computed(() => ranking.data.value?.rows.filter((row) => row.rank === null) ?? [])
/** 組合完全相同的策略只佔一個名次；平常收成一列，看全部時才逐一列出。 */
const distinct = computed(() => ranked.value.filter((row) => row.same_as === null))
const visible = computed(() => (everything.value ? ranked.value : distinct.value.slice(0, TOP)))
const hasUnknownLuck = computed(() => distinct.value.some((row) => row.luck_chance === null))
/** 只有畫面上看得到標示時才說明；被收起來的策略不算。 */
const hasRepeatedGroups = computed(() =>
  [...visible.value, ...unranked.value].some(
    (row) => row.distinct_groups !== null && row.distinct_groups < (groups.value ?? 0) * 0.95,
  ),
)
const twins = (code: string) => ranked.value.filter((row) => row.same_as === code).length
const beyondLuck = (value: number | null) => value !== null && value < BEYOND_LUCK_THRESHOLD
const open = (code: string) => set({ strategy: code }, true)
const close = () => set({ strategy: null })
</script>

<template>
  <h1>策略排行</h1>
  <ProblemNote v-if="options.problem.value" :message="options.problem.value" @retry="options.load" />
  <p v-else-if="!options.data.value || !category" class="empty">讀取中…</p>
  <template v-else>
    <div class="choices">
      <ChoiceRow
        label="類別"
        name="category"
        :choices="
          options.data.value.categories.map((item) => ({ id: item.category, label: item.category }))
        "
        :chosen="category.category"
        @choose="(id) => set({ category: id })"
      />
      <ChoiceRow
        label="組數"
        name="groups"
        :choices="category.groups.map((item) => ({ id: item.groups, label: String(item.groups) }))"
        :chosen="groups ?? 0"
        @choose="(id) => set({ groups: String(id) })"
      />
      <ChoiceRow
        label="期間"
        name="window"
        :choices="options.data.value.windows"
        :chosen="period"
        @choose="(id) => set({ window: id })"
      />
    </div>

    <ProblemNote
      v-if="ranking.problem.value"
      :message="ranking.problem.value"
      @retry="ranking.load"
    />
    <p v-else-if="!ranking.data.value" class="empty">讀取中…</p>
    <section v-else :class="{ stale: ranking.loading.value }" :aria-busy="ranking.loading.value">
      <p class="facts">
        隨機基準 <strong>{{ percent(ranking.data.value.baseline) }}</strong
        >，隨機起伏約在基準上下 <strong>±{{ (ranking.data.value.margin * 100).toFixed(2) }}</strong>
        個百分點。<br />
        <span class="soft"
          >每個策略都用相同的 {{ ranking.data.value.periods.toLocaleString() }} 期（{{
            ranking.data.value.first
          }}
          – {{ ranking.data.value.last }}）比較。</span
        >
      </p>
      <GainExplanation />
      <p v-if="hasRepeatedGroups" class="soft">
        標有「實際不同的組合約 N 組」的策略有重複的組合，重複的不會增加達標機會。
      </p>

      <template v-if="ranked.length">
        <p class="luck-summary">
          <template v-if="ranking.data.value.beyond_luck === 0 && hasUnknownLuck">
            有策略缺少修正後運氣機率，無法判斷是否超過運氣範圍。
          </template>
          <template v-else-if="ranking.data.value.beyond_luck === 0">
            這張排行沒有策略的修正後運氣機率低於 5%，名次先後可能只是碰巧。
          </template>
          <template v-else>
            這張排行有 <strong>{{ ranking.data.value.beyond_luck }}</strong> 個策略的修正後運氣機率低於 5%。
            <span v-if="hasUnknownLuck" class="soft">另有策略缺少機率資料，無法判定。</span>
          </template>
        </p>
        <div class="mobile-metrics" aria-label="排行重點">
          <article v-for="row in visible" :key="row.code" class="metric-card">
            <div class="metric-heading">
              <div class="metric-name">
                <span class="soft">第 {{ row.rank }} 名</span>
                <button type="button" class="link" @click="open(row.code)">{{ row.title }}</button>
                <span class="soft code">{{ row.code }}</span>
              </div>
              <span v-if="beyondLuck(row.luck_chance)" class="beyond-luck">超過運氣範圍</span>
              <span v-else-if="row.luck_chance === null" class="soft">運氣範圍無法判定</span>
            </div>
            <DistinctGroups :average="row.distinct_groups" :nominal="groups ?? 0" />
            <dl class="metric-grid">
              <div>
                <dt>實際達標率</dt>
                <dd>{{ percent(row.rate) }}</dd>
              </div>
              <div>
                <dt>期望達標率</dt>
                <dd>{{ percent(row.expected) }}</dd>
              </div>
              <div>
                <dt>結構增益</dt>
                <dd>
                  <GainValue :value="row.structure_gain" />
                  <span v-if="row.structure_gain !== null"> 個百分點</span>
                </dd>
              </div>
              <div>
                <dt>預測增益</dt>
                <dd>
                  <GainValue :value="row.prediction_gain" />
                  <span v-if="row.prediction_gain !== null"> 個百分點</span>
                </dd>
              </div>
            </dl>
          </article>
        </div>
        <p class="actions">
          <button
            v-if="everything || ranked.length > visible.length"
            type="button"
            class="quiet"
            @click="everything = !everything"
          >
            {{ everything ? `只看前 ${Math.min(TOP, distinct.length)} 個` : `顯示全部 ${ranked.length} 個` }}
          </button>
          <button type="button" class="quiet" :aria-pressed="gains" @click="gains = !gains">
            {{ gains ? '隱藏詳細欄位' : '顯示增益與修正後機率' }}
          </button>
        </p>
        <p class="table-help">
          先按上方按鈕展開詳細欄位，再左右滑動查看名次、達標期數、差值與修正後機率。
        </p>
        <div class="scroll-x ranking-scroll" role="region" aria-label="策略排行完整欄位" tabindex="0">
          <table class="ranking">
            <thead>
              <tr>
                <th scope="col" class="number">名次</th>
                <th scope="col">策略</th>
                <th scope="col" class="number">達標期數</th>
                <th scope="col" class="number">達標率</th>
                <th scope="col" class="number">期望達標率</th>
                <th scope="col" class="number">差值</th>
                <template v-if="gains">
                  <th scope="col" class="number">結構增益</th>
                  <th scope="col" class="number">預測增益</th>
                  <th scope="col" class="number">修正後運氣機率</th>
                </template>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in visible" :key="row.code">
                <td class="number place">{{ row.rank }}</td>
                <td>
                  <button type="button" class="link" @click="open(row.code)">{{ row.title }}</button>
                  <span class="soft code">{{ row.code }}</span>
                  <DistinctGroups :average="row.distinct_groups" :nominal="groups ?? 0" />
                  <span v-if="beyondLuck(row.luck_chance)" class="beyond-luck">超過運氣範圍</span>
                  <span v-if="row.same_as" class="soft code">組合與 {{ row.same_as }} 相同</span>
                  <span v-else-if="twins(row.code) && !everything" class="soft code"
                    >另有 {{ twins(row.code) }} 個策略的組合相同</span
                  >
                </td>
                <td class="number">{{ row.successes }}</td>
                <td class="number">{{ percent(row.rate) }}</td>
                <td class="number">{{ percent(row.expected) }}</td>
                <td class="number"><GainValue :value="row.difference" /></td>
                <template v-if="gains">
                  <td class="number"><GainValue :value="row.structure_gain" /></td>
                  <td class="number"><GainValue :value="row.prediction_gain" /></td>
                  <td class="number">{{ probability(row.luck_chance) }}</td>
                </template>
              </tr>
            </tbody>
          </table>
        </div>
      </template>

      <details v-if="unranked.length" :open="!ranked.length">
        <summary>{{ unranked.length }} 個策略沒有名次</summary>
        <div class="mobile-metrics unranked-metrics" aria-label="沒有名次策略重點">
          <article v-for="row in unranked" :key="row.code" class="metric-card">
            <div class="metric-heading">
              <div class="metric-name">
                <button type="button" class="link" @click="open(row.code)">{{ row.title }}</button>
                <span class="soft code">{{ row.code }}</span>
              </div>
              <span class="soft">沒有名次</span>
            </div>
            <DistinctGroups :average="row.distinct_groups" :nominal="groups ?? 0" />
            <dl class="metric-grid">
              <div>
                <dt>實際達標率</dt>
                <dd>{{ percent(row.rate) }}</dd>
              </div>
              <div>
                <dt>期望達標率</dt>
                <dd>{{ percent(row.expected) }}</dd>
              </div>
              <div>
                <dt>結構增益</dt>
                <dd>
                  <GainValue :value="row.structure_gain" />
                  <span v-if="row.structure_gain !== null"> 個百分點</span>
                </dd>
              </div>
              <div>
                <dt>預測增益</dt>
                <dd>
                  <GainValue :value="row.prediction_gain" />
                  <span v-if="row.prediction_gain !== null"> 個百分點</span>
                </dd>
              </div>
            </dl>
            <p class="reason">原因：{{ row.reason }}</p>
          </article>
        </div>
        <p class="table-help">完整欄位在下表；左右滑動可查看差值與原因。</p>
        <div class="scroll-x" role="region" aria-label="沒有名次策略完整欄位" tabindex="0">
          <table>
            <thead>
              <tr>
                <th scope="col">策略</th>
                <th scope="col" class="number">達標率</th>
                <th scope="col" class="number">差值</th>
                <th scope="col">原因</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in unranked" :key="row.code">
                <td>
                  <button type="button" class="link" @click="open(row.code)">{{ row.title }}</button>
                  <span class="soft code">{{ row.code }}</span>
                  <DistinctGroups :average="row.distinct_groups" :nominal="groups ?? 0" />
                </td>
                <td class="number">{{ percent(row.rate) }}</td>
                <td class="number"><GainValue :value="row.difference" /></td>
                <td class="reason">{{ row.reason }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </details>
    </section>
  </template>
  <StrategyDrawer
    v-if="query.strategy"
    :code="query.strategy"
    @close="close"
    @open="(code) => set({ strategy: code })"
  />
</template>

<style scoped>
.luck-summary {
  margin: 0 0 12px;
}

.beyond-luck {
  display: inline-block;
  margin-left: 8px;
  padding: 1px 6px;
  border: 1px solid var(--above);
  border-radius: 999px;
  color: var(--above);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.4;
  white-space: nowrap;
}
</style>
