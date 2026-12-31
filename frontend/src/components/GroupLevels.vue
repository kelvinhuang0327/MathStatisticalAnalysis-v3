<script setup lang="ts">
import { computed, ref } from 'vue'

import { useRequest, type LevelsPage } from '../api'
import { percent, points } from '../format'
import GroupActualRate from './GroupActualRate.vue'

const props = defineProps<{ category: string; selectedGroups: number | null }>()
const emit = defineEmits<{ choose: [groups: number] }>()

const open = ref(false)
const targetText = ref('50')
const totalGroupsText = ref('10')
const path = computed(() => (open.value ? `/api/levels?category=${props.category}` : null))
const { data, problem, loading, load } = useRequest<LevelsPage>(() => path.value)

const result = computed(() => (data.value?.category === props.category ? data.value : null))
const inputError = computed(() => {
  const value = targetText.value.trim()
  if (!value) return '請輸入 1 到 99.9 之間的數字。'
  if (!/^\d+(?:\.\d+)?$/.test(value)) return '請輸入有效的數字。'
  const number = Number(value)
  if (number < 1 || number > 99.9) return '達標率範圍是 1% 到 99.9%。'
  return null
})
const target = computed(() => (inputError.value ? null : Number(targetText.value) / 100))
const totalGroupsError = computed(() => {
  const value = totalGroupsText.value.trim()
  if (!value) return '請輸入總組數（1 到 1,000,000 的整數）。'
  if (/^\d+\.\d+$/.test(value)) return '總組數必須是整數，請移除小數。'
  if (!/^\d+$/.test(value)) return '請輸入有效的正整數。'
  const number = Number(value)
  if (number < 1) return '總組數至少要 1。'
  if (!Number.isSafeInteger(number) || number > 1_000_000)
    return '總組數不可超過 1,000,000。'
  return null
})
const totalGroups = computed(() =>
  totalGroupsError.value ? null : Number(totalGroupsText.value.trim()),
)
const plans = computed(() => {
  if (!result.value || totalGroups.value === null) return []
  return result.value.levels
    .filter((item) => item.expected !== null && totalGroups.value! % item.groups === 0)
    .map((item) => {
      const periods = totalGroups.value! / item.groups
      return {
        groups: item.groups,
        periods,
        probability: item.expected!,
        atLeastOnce: 1 - (1 - item.expected!) ** periods,
        expectedPeriods: periods * item.expected!,
      }
    })
    .sort((a, b) => a.groups - b.groups)
})
const bestAtLeastOnce = computed(() =>
  plans.value.reduce<(typeof plans.value)[number] | null>(
    (best, item) => (!best || item.atLeastOnce > best.atLeastOnce ? item : best),
    null,
  ),
)
const bestExpectedPeriods = computed(() =>
  plans.value.reduce<(typeof plans.value)[number] | null>(
    (best, item) => (!best || item.expectedPeriods > best.expectedPeriods ? item : best),
    null,
  ),
)
const planningPercent = (value: number) => `${(value * 100).toFixed(1)}%`
const targetMessage = computed(() => {
  if (target.value === null || !result.value) return null
  const available = result.value.levels.filter((item) => item.expected !== null)
  const enough = available
    .filter((item) => item.expected! >= target.value!)
    .sort((a, b) => a.groups - b.groups)[0]
  if (enough) return `最少 ${enough.groups} 組，期望達標率 ${percent(enough.expected)}`
  const highest = available.sort(
    (a, b) => b.expected! - a.expected! || a.groups - b.groups,
  )[0]
  return highest
    ? `目前最高是 ${percent(highest.expected)}（${highest.groups} 組）`
    : '目前沒有完整的策略，無法計算最高期望達標率。'
})
</script>

<template>
  <section class="levels">
    <button
      class="toggle"
      type="button"
      :aria-expanded="open"
      aria-controls="group-levels-panel"
      @click="open = !open"
    >
      組數對照
    </button>
    <div v-if="open" id="group-levels-panel" class="panel">
      <p class="explanation">
        各組數只列近 {{ result?.periods ?? 750 }} 期資料完整、期望達標率最高的策略。結構增益是最高期望達標率比隨機基準高多少。這是排法的期望值，不是預測；實際結果會上下浮動。
      </p>

      <label class="target">
        想要的達標率
        <span class="input-wrap">
          <input
            v-model="targetText"
            name="target-rate"
            type="text"
            inputmode="decimal"
            autocomplete="off"
            aria-describedby="target-rate-help"
            :aria-invalid="inputError !== null"
          />
          <span aria-hidden="true">%</span>
        </span>
      </label>
      <p id="target-rate-help" v-if="inputError" class="problem" role="alert">
        {{ inputError }}
      </p>
      <p v-else-if="targetMessage" class="answer" role="status">{{ targetMessage }}</p>

      <section v-if="result" class="planning" aria-labelledby="planning-title">
        <h3 id="planning-title">同樣的總組數，集中一期或分散多期</h3>
        <label class="total-groups" for="total-groups">
          總組數 N
          <input
            id="total-groups"
            v-model="totalGroupsText"
            name="total-groups"
            type="text"
            inputmode="numeric"
            autocomplete="off"
            aria-describedby="total-groups-help"
            :aria-invalid="totalGroupsError !== null"
          />
        </label>
        <p id="total-groups-help" v-if="totalGroupsError" class="problem" role="alert">
          {{ totalGroupsError }}
        </p>
        <template v-else>
          <p v-if="plans.length === 0" class="soft" role="status">
            目前沒有能整除 {{ totalGroups }} 組、且有期望達標率的分法。
          </p>
          <div v-else class="plan-list" role="list" aria-label="總組數分法試算">
            <article
              v-for="plan in plans"
              :key="`${plan.groups}:${plan.periods}`"
              class="plan-option"
              role="listitem"
            >
              <h4>每期 {{ plan.groups }} 組，共 {{ plan.periods }} 期</h4>
              <dl>
                <div>
                  <dt>每期最高期望達標率</dt>
                  <dd>{{ planningPercent(plan.probability) }}</dd>
                </div>
                <div>
                  <dt>至少達標一次</dt>
                  <dd>{{ planningPercent(plan.atLeastOnce) }}</dd>
                </div>
                <div>
                  <dt>平均達標期數</dt>
                  <dd>{{ plan.expectedPeriods.toFixed(2) }} 期</dd>
                </div>
              </dl>
              <div class="best-labels" aria-label="最佳分法">
                <span v-if="plan === bestAtLeastOnce">至少一次最高</span>
                <span v-if="plan === bestExpectedPeriods">平均期數最高</span>
              </div>
            </article>
          </div>
          <p class="planning-note">
            兩個最佳分法可能不同：至少一次會累積多期機會，平均達標期數則把各期機率相加。這是排法的期望值，不是預測。
          </p>
        </template>
      </section>

      <p v-if="loading && !result" class="soft" role="status">讀取中…</p>
      <p v-else-if="problem" class="problem" role="alert">
        {{ problem }}
        <button type="button" class="retry" @click="load">重新讀取</button>
      </p>
      <div
        v-if="result"
        class="mobile-metrics group-metrics"
        aria-label="各組數比較重點"
      >
        <article
          v-for="item in result.levels"
          :key="`${result.category}:${item.groups}:${result.periods}:${item.code}:${item.expected}`"
          class="metric-card"
        >
          <div class="metric-heading">
            <button
              class="group-button"
              type="button"
              :aria-label="`${item.groups} 組${item.groups === selectedGroups ? '，目前選擇' : ''}`"
              @click="emit('choose', item.groups)"
            >
              {{ item.groups }} 組<small v-if="item.groups === selectedGroups">目前選擇</small>
            </button>
            <span class="soft">{{ item.strategies }} 個策略</span>
          </div>
          <dl class="metric-grid">
            <div>
              <dt>隨機基準</dt>
              <dd>{{ percent(item.baseline) }}</dd>
            </div>
            <div>
              <dt>最高期望達標率</dt>
              <dd>{{ percent(item.expected) }}</dd>
            </div>
            <GroupActualRate :category="result.category" :periods="result.periods" :item="item" />
            <div>
              <dt>結構增益</dt>
              <dd>
                {{ points(item.structure_gain) }}<span v-if="item.structure_gain !== null"> 個百分點</span>
              </dd>
            </div>
            <div class="metric-strategy">
              <dt>達到最高值的策略</dt>
              <dd>
                <template v-if="item.code && item.title">{{ item.title }}（{{ item.code }}）</template>
                <span v-else>{{ item.note }}</span>
              </dd>
            </div>
          </dl>
        </article>
      </div>
      <p v-if="result" class="table-help">完整欄位在下表；左右滑動可查看策略數等資訊。</p>
      <div
        v-if="result"
        class="table-wrap"
        role="region"
        aria-label="組數對照表"
        tabindex="0"
      >
        <table>
          <thead>
            <tr>
              <th scope="col">組數</th>
              <th scope="col">隨機基準</th>
              <th scope="col">最高期望達標率</th>
              <th scope="col">結構增益</th>
              <th scope="col">策略</th>
              <th scope="col">策略數</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="item in result.levels"
              :key="item.groups"
              :class="{ selected: item.groups === selectedGroups }"
              :aria-current="item.groups === selectedGroups ? 'true' : undefined"
              @click="emit('choose', item.groups)"
            >
              <th scope="row">
                <button
                  class="group-button"
                  type="button"
                  :aria-label="`${item.groups} 組${item.groups === selectedGroups ? '，目前選擇' : ''}`"
                  @click.stop="emit('choose', item.groups)"
                >
                  {{ item.groups }} 組<small v-if="item.groups === selectedGroups">目前選擇</small>
                </button>
              </th>
              <td>{{ percent(item.baseline) }}</td>
              <td>{{ percent(item.expected) }}</td>
              <td>
                {{ points(item.structure_gain) }}<span v-if="item.structure_gain !== null"> 個百分點</span>
              </td>
              <td>
                <template v-if="item.code && item.title">{{ item.title }}（{{ item.code }}）</template>
                <span v-else>{{ item.note }}</span>
              </td>
              <td>{{ item.strategies }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>
</template>

<style scoped>
.levels {
  margin: 12px 0 16px;
  min-width: 0;
}

.toggle,
.retry {
  color: var(--accent);
}

.toggle {
  min-height: 36px;
  padding: 4px 0;
  border: 0;
  background: transparent;
  font: inherit;
  font-weight: 600;
  text-align: left;
  cursor: pointer;
}

.toggle::before {
  content: '＋';
  display: inline-block;
  width: 1.5em;
}

.toggle[aria-expanded='true']::before {
  content: '−';
}

.panel {
  min-width: 0;
}

.planning {
  min-width: 0;
  margin: 16px 0;
  padding: 12px;
  border: 1px solid var(--line);
  border-radius: 6px;
  background: var(--surface);
}

.planning h3 {
  margin: 0 0 8px;
}

.total-groups {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.plan-list {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 220px), 1fr));
  gap: 8px;
  margin-top: 12px;
}

.plan-option {
  min-width: 0;
  padding: 10px;
  border: 1px solid var(--line);
  border-radius: 4px;
}

.plan-option h4 {
  margin: 0 0 8px;
  font-size: 15px;
}

.plan-option dl {
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 4px 8px;
  font-size: 14px;
}

.plan-option dd {
  text-align: right;
}

.best-labels {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  margin-top: 8px;
}

.best-labels span {
  padding: 1px 6px;
  border-radius: 10px;
  background: color-mix(in srgb, var(--accent) 15%, var(--surface));
  color: var(--accent);
  font-size: 12px;
  font-weight: 600;
}

.planning-note {
  margin: 12px 0 0;
  color: var(--ink-soft);
  font-size: 14px;
}

.explanation,
.answer {
  margin: 8px 0;
}

.target {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 4px;
}

.input-wrap {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

input {
  box-sizing: border-box;
  width: 78px;
  min-height: 36px;
  padding: 4px 8px;
  border: 1px solid var(--line);
  border-radius: 4px;
  background: var(--surface);
  color: var(--ink);
  font: inherit;
}

.table-wrap {
  max-width: 100%;
  margin-top: 12px;
  overflow-x: auto;
}

table {
  width: 100%;
  min-width: 680px;
  border-collapse: collapse;
  text-align: left;
}

th,
td {
  padding: 8px;
  border-bottom: 1px solid var(--line);
  vertical-align: top;
}

th {
  color: var(--ink-soft);
  font-size: 13px;
}

tr.selected > * {
  background: color-mix(in srgb, var(--accent) 9%, var(--surface));
}

.group-button {
  min-height: 32px;
  padding: 2px 4px;
  border: 0;
  background: transparent;
  color: var(--accent);
  font: inherit;
  cursor: pointer;
}

.group-button small {
  display: block;
  color: var(--ink-soft);
  font-size: 11px;
}

.soft {
  color: var(--ink-soft);
}

.problem {
  color: var(--below);
}

.retry {
  margin-left: 8px;
  border: 0;
  background: transparent;
  font: inherit;
  text-decoration: underline;
  cursor: pointer;
}
</style>
