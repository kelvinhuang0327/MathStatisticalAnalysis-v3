<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { useRequest, type StrategyPage } from '../api'
import DistinctGroups from './DistinctGroups.vue'
import { percent, probability } from '../format'
import GainExplanation from './GainExplanation.vue'
import GainValue from './GainValue.vue'
import PeriodRecords from './PeriodRecords.vue'
import ProblemNote from './ProblemNote.vue'
import TrendChart from './TrendChart.vue'

const props = defineProps<{ code: string }>()
const emit = defineEmits<{ close: []; open: [code: string] }>()

const dialog = ref<HTMLDialogElement | null>(null)
const { data, problem, load } = useRequest<StrategyPage>(() => `/api/strategies/${props.code}`)

/** 有成績卻沒有名次的原因。各期間的原因通常相同，只列一次。 */
const unranked = computed(() => {
  const results = data.value?.windows.map((item) => item.result) ?? []
  return [...new Set(results.filter((r) => r.rank === null && r.rate !== null).map((r) => r.reason))]
})
const hasRepeatedGroups = computed(() =>
  data.value?.windows.some(
    (item) =>
      item.result.distinct_groups !== null && item.result.distinct_groups < data.value!.groups * 0.95,
  ) ?? false,
)

onMounted(() => dialog.value?.showModal())

function span(first: number, last: number | null): string {
  if (last === null) return `${first} 起`
  return first === last ? String(first) : `${first} – ${last}`
}

/** 點抽屜外面的陰影時，事件的目標就是 dialog 本身。 */
function outside(event: MouseEvent) {
  if (event.target === dialog.value) emit('close')
}
</script>

<template>
  <dialog
    ref="dialog"
    class="drawer"
    aria-label="策略詳情"
    @cancel.prevent="emit('close')"
    @click="outside"
  >
    <div class="inside">
      <button type="button" class="quiet close" @click="emit('close')">關閉</button>
      <ProblemNote v-if="problem" :message="problem" @retry="load" />
      <p v-else-if="!data" class="empty">讀取中…</p>
      <template v-else>
        <h2>{{ data.title }}</h2>
        <p class="soft">{{ data.code }} · {{ data.category }} · {{ data.groups }} 組</p>
        <p v-if="data.about">{{ data.about }}</p>

        <h3>成績</h3>
        <p v-for="reason in unranked" :key="reason ?? ''" class="reason">沒有名次：{{ reason }}</p>
        <GainExplanation />
        <p v-if="hasRepeatedGroups" class="soft">
          這個策略有重複的組合，重複的不會增加達標機會。
        </p>
        <div class="mobile-metrics" aria-label="各期間成績重點">
          <article v-for="item in data.windows" :key="item.window" class="metric-card">
            <div class="metric-heading">
              <strong>{{ item.label }}</strong>
              <span class="soft">
                {{ item.result.rank === null ? '沒有名次' : `${item.result.rank} / ${item.ranked} 名` }}
              </span>
            </div>
            <DistinctGroups :average="item.result.distinct_groups" :nominal="data.groups" />
            <p v-if="item.result.rate === null" class="reason">{{ item.result.reason }}</p>
            <dl v-else class="metric-grid">
              <div>
                <dt>實際達標率</dt>
                <dd>{{ percent(item.result.rate) }}</dd>
              </div>
              <div>
                <dt>期望達標率</dt>
                <dd>{{ percent(item.result.expected) }}</dd>
              </div>
              <div>
                <dt>結構增益</dt>
                <dd>
                  <GainValue :value="item.result.structure_gain" />
                  <span v-if="item.result.structure_gain !== null"> 個百分點</span>
                </dd>
              </div>
              <div>
                <dt>預測增益</dt>
                <dd>
                  <GainValue :value="item.result.prediction_gain" />
                  <span v-if="item.result.prediction_gain !== null"> 個百分點</span>
                </dd>
              </div>
              <div>
                <dt>隨機基準浮動約</dt>
                <dd>±{{ (item.margin * 100).toFixed(2) }} 個百分點</dd>
              </div>
              <div>
                <dt>修正後運氣機率</dt>
                <dd>{{ probability(item.result.luck_chance) }}</dd>
              </div>
            </dl>
          </article>
        </div>
        <p class="table-help">完整欄位在下表；左右滑動可查看名次、基準與差值。</p>
        <div class="scroll-x detail-scroll" role="region" aria-label="策略各期間完整欄位" tabindex="0">
          <table>
            <thead>
              <tr>
                <th scope="col">期間</th>
                <th scope="col" class="number">名次</th>
                <th scope="col" class="number">達標率</th>
                <th scope="col" class="number">基準</th>
                <th scope="col" class="number">差值</th>
                <th scope="col" class="number">結構增益</th>
                <th scope="col" class="number">預測增益</th>
                <th scope="col" class="number">隨機基準浮動約</th>
                <th scope="col" class="number">修正後運氣機率</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in data.windows" :key="item.window">
                <th scope="row">
                  {{ item.label }}
                  <DistinctGroups :average="item.result.distinct_groups" :nominal="data.groups" />
                </th>
                <td v-if="item.result.rate === null" colspan="8" class="reason">
                  {{ item.result.reason }}
                </td>
                <template v-else>
                  <td class="number">
                    {{ item.result.rank === null ? '—' : `${item.result.rank} / ${item.ranked}` }}
                  </td>
                  <td class="number">{{ percent(item.result.rate) }}</td>
                  <td class="number">{{ percent(item.baseline) }}</td>
                  <td class="number"><GainValue :value="item.result.difference" /></td>
                  <td class="number"><GainValue :value="item.result.structure_gain" /></td>
                  <td class="number"><GainValue :value="item.result.prediction_gain" /></td>
                  <td class="number">±{{ (item.margin * 100).toFixed(2) }}</td>
                  <td class="number">{{ probability(item.result.luck_chance) }}</td>
                </template>
              </tr>
            </tbody>
          </table>
        </div>
        <h3>累積走勢</h3>
        <TrendChart v-if="data.curve.length" :curve="data.curve" />
        <p v-else class="empty">有成績的期數太少，還畫不出走勢。</p>

        <template v-if="data.related.length">
          <h3>相關策略（{{ data.windows[0]?.label }}）</h3>
          <div class="scroll-x" role="region" aria-label="相關策略完整欄位" tabindex="0">
            <table>
              <thead>
                <tr>
                  <th scope="col">關係</th>
                  <th scope="col">策略</th>
                  <th scope="col" class="number">組數</th>
                  <th scope="col" class="number">達標率</th>
                  <th scope="col" class="number">差值</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in data.related" :key="item.result.code">
                  <th scope="row">{{ item.relation }}</th>
                  <td>
                    <button type="button" class="link" @click="emit('open', item.result.code)">
                      {{ item.result.title }}
                    </button>
                    <span v-if="item.result.reason" class="soft code">{{ item.result.reason }}</span>
                  </td>
                  <td class="number">{{ item.groups }}</td>
                  <td class="number">{{ percent(item.result.rate) }}</td>
                  <td class="number"><GainValue :value="item.result.difference" /></td>
                </tr>
              </tbody>
            </table>
          </div>
          <p v-if="data.related.some((item) => item.groups !== data?.groups)" class="soft">
            組數不同時，達標率不能直接比較，只看差值。
          </p>
        </template>

        <h3>期間分段</h3>
        <dl>
          <template v-for="item in data.segments" :key="item.phase">
            <dt>{{ item.phase }}</dt>
            <dd>
              {{ item.note }}<br /><span class="soft">{{ span(item.first, item.last) }}</span>
            </dd>
          </template>
        </dl>

        <h3>逐期紀錄</h3>
        <PeriodRecords :key="data.code" :code="data.code" />
      </template>
    </div>
  </dialog>
</template>
