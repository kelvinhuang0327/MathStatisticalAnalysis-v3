<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useRequest, type NextPage, type Proposed } from '../api'
import ChoiceRow from '../components/ChoiceRow.vue'
import GainValue from '../components/GainValue.vue'
import GroupLevels from '../components/GroupLevels.vue'
import ProblemNote from '../components/ProblemNote.vue'
import { moment, percent } from '../format'
import { useQuery } from '../page'

const CATEGORIES = ['B649', 'P638', 'T539']
const PAGE_SIZE = 10
const SKIPPED_ORDER = ['失敗', '不出組合', '組數不同', '暖機']

const { values: query, set } = useQuery()
const category = computed(
  () => CATEGORIES.find((item) => item === query.value.category) ?? CATEGORIES[0]!,
)
const requestedGroups = computed(() => {
  const raw = query.value.groups
  if (!raw) return null
  const value = Number(raw)
  return Number.isInteger(value) ? value : null
})
const path = computed(() =>
  requestedGroups.value !== null
    ? `/api/next?category=${category.value}&groups=${requestedGroups.value}`
    : `/api/next?category=${category.value}`,
)
const { data, problem, loading, load } = useRequest<NextPage>(() => path.value)

const sizes = computed(() => (data.value?.category === category.value ? data.value.sizes : []))
const chosenGroups = computed(() =>
  requestedGroups.value ?? (data.value?.category === category.value ? data.value.groups : null),
)
const selectedSize = computed(
  () => sizes.value.find((item) => item.groups === data.value?.groups) ?? null,
)
const expanded = ref(false)
const copied = ref<string | null>(null)
const failed = ref(false)

watch([category, () => data.value?.groups], () => {
  expanded.value = false
  copied.value = null
  failed.value = false
})

const visible = computed(() => {
  const all = data.value?.proposals ?? []
  return expanded.value ? all : all.slice(0, PAGE_SIZE)
})

const skippedText = computed(() => {
  const counts = data.value?.skipped ?? {}
  const keys = [
    ...SKIPPED_ORDER.filter((key) => counts[key]),
    ...Object.keys(counts)
      .filter((key) => !SKIPPED_ORDER.includes(key) && counts[key])
      .sort(),
  ]
  return keys.map((key) => `${key} ${counts[key]} 個`).join('、')
})

const two = (number: number) => String(number).padStart(2, '0')
const cardKey = (item: Proposed, prefix: string) =>
  `${prefix}:${item.code ?? item.title}:${item.groups}`
const strategyLink = (categoryName: string, groups: number, code: string) =>
  `#/ranking?category=${categoryName}&groups=${groups}&strategy=${code}`
const lineText = (item: Proposed, group: number[], index: number) => {
  const first = group.map(two).join(' ')
  const second = item.seconds?.[index]
  return second === undefined ? first : `${first} ＋ ${two(second)}`
}

async function copy(item: Proposed, key: string) {
  try {
    await navigator.clipboard.writeText(
      item.numbers.map((group, index) => lineText(item, group, index)).join('\n'),
    )
    copied.value = key
    failed.value = false
  } catch {
    failed.value = true
  }
}
</script>

<template>
  <h1>下期組合</h1>
  <div class="choices">
    <ChoiceRow
      label="類別"
      name="category"
      :choices="CATEGORIES.map((id) => ({ id, label: id }))"
      :chosen="category"
      @choose="(id) => set({ category: id, groups: null })"
    />
    <ChoiceRow
      v-if="sizes.length && !problem"
      label="組數"
      name="groups"
      :choices="sizes.map((item) => ({ id: item.groups, label: String(item.groups) }))"
      :chosen="data?.groups ?? 0"
      @choose="(id) => set({ groups: String(id) })"
    />
  </div>

  <GroupLevels
    :category="category"
    :selected-groups="chosenGroups"
    @choose="(groups) => set({ category, groups: String(groups) })"
  />

  <ProblemNote v-if="problem" :message="problem" @retry="load" />
  <p v-else-if="!data" class="empty">讀取中…</p>
  <p v-else-if="data.period === null" class="empty">
    {{ data.category }} 目前還沒有切換後的下一期。
  </p>
  <section v-else :class="{ stale: loading }" :aria-busy="loading">
    <p v-if="data.expired" class="notice" role="status">
      第 {{ data.period }} 期已過截止時間（{{ moment(data.closes_at!) }}）。
      <template v-if="data.source !== null">
        這是已固定的組合，結果公布後要到 <a href="#/status">系統狀態</a> 頁按「更新到最新」，才會有下一期。
      </template>
    </p>

    <p v-if="data.source === null" class="empty">
      {{ data.category }} 第 {{ data.period }} 期還沒有事前固定的組合。
      請到 <a href="#/status">系統狀態</a> 頁按「更新到最新」。
    </p>

    <template v-else>
      <p class="facts">
        第 <strong>{{ data.period }}</strong> 期，{{ moment(data.closes_at!) }} 截止。<br />
        <span class="soft">
          {{ moment(data.fixed_at!) }} 固定，只用到 {{ data.seen_until }} 期以前的資料。
          <template v-if="selectedSize">
            {{ selectedSize.groups }} 組共 {{ selectedSize.strategies }} 個策略<template
              v-if="data.proposals.length !== selectedSize.strategies"
              >，合併相同號碼後 {{ data.proposals.length }} 列</template
            >。
          </template>
        </span>
      </p>

      <p v-if="skippedText" class="notice" role="status">
        這一期另有策略沒有可用組合：{{ skippedText }}。
      </p>

      <p class="soft">
        依目前的研究，沒有策略能預測下一期。組合之間的差別只來自排法：排得越分散，期望達標率越高。
      </p>

      <p v-if="!data.proposals.length" class="empty">這一期沒有可用的組合。</p>

      <article
        v-for="item in visible"
        :key="cardKey(item, 'db')"
        class="proposal"
      >
        <header>
          <h2>
            <a
              v-if="(item.strategies?.length ?? 0) === 1"
              :href="strategyLink(data.category, item.groups, item.strategies![0]!.code)"
              >{{ item.strategies![0]!.title }}</a
            >
            <template v-else-if="(item.strategies?.length ?? 0) > 1">
              {{ item.strategies!.length }} 個策略的組合相同
            </template>
            <template v-else>{{ item.title }}</template>
          </h2>
          <button type="button" @click="copy(item, cardKey(item, 'db'))">
            {{ copied === cardKey(item, 'db') ? '已複製' : `複製 ${item.groups} 組` }}
          </button>
        </header>
        <p v-if="(item.strategies?.length ?? 0) === 1 && item.strategies![0]!.reason" class="reason">
          沒有名次：{{ item.strategies![0]!.reason }}
        </p>
        <ul v-else-if="(item.strategies?.length ?? 0) > 1" class="strategy-list">
          <li v-for="member in item.strategies" :key="member.code">
            <a :href="strategyLink(data.category, item.groups, member.code)">{{ member.title }}</a>
            <span v-if="member.reason" class="soft">（沒有名次：{{ member.reason }}）</span>
          </li>
        </ul>
        <p class="soft">
          期望達標率 {{ percent(item.expected) }}，隨機基準 {{ percent(item.baseline) }}，結構增益
          <GainValue :value="item.structure_gain" /> 個百分點
        </p>
        <ol class="numbers">
          <li v-for="(group, index) in item.numbers" :key="index">
            <span v-for="number in group" :key="number" class="ball">{{ two(number) }}</span>
            <span v-if="item.seconds?.[index] !== undefined" class="ball second"
              >＋{{ two(item.seconds[index]!) }}</span
            >
          </li>
        </ol>
      </article>

      <p v-if="data.proposals.length > PAGE_SIZE" class="actions">
        <button
          type="button"
          class="quiet"
          @click="expanded = !expanded"
        >
          {{
            expanded
              ? `只看前 ${PAGE_SIZE} 列`
              : `顯示更多（還有 ${data.proposals.length - visible.length} 列）`
          }}
        </button>
      </p>
    </template>

    <p v-if="data.legacy_note" class="soft legacy-note">{{ data.legacy_note }}</p>
    <div v-if="data.legacy.length" class="legacy-section">
      <h2 class="section-heading">來源：舊系統</h2>
      <article
        v-for="item in data.legacy"
        :key="cardKey(item, 'legacy')"
        class="proposal"
      >
        <header>
          <h2>{{ item.title }}</h2>
          <button type="button" @click="copy(item, cardKey(item, 'legacy'))">
            {{ copied === cardKey(item, 'legacy') ? '已複製' : `複製 ${item.groups} 組` }}
          </button>
        </header>
        <p class="soft">
          來源：舊系統。期望達標率 {{ percent(item.expected) }}，隨機基準
          {{ percent(item.baseline) }}，結構增益
          <GainValue :value="item.structure_gain" /> 個百分點
        </p>
        <ol class="numbers">
          <li v-for="(group, index) in item.numbers" :key="index">
            <span v-for="number in group" :key="number" class="ball">{{ two(number) }}</span>
            <span v-if="item.seconds?.[index] !== undefined" class="ball second"
              >＋{{ two(item.seconds[index]!) }}</span
            >
          </li>
        </ol>
      </article>
    </div>

    <p v-if="failed" role="alert" class="problem">
      瀏覽器不允許複製。請直接選取上面的號碼。
    </p>
  </section>
</template>

<style scoped>
.proposal {
  min-width: 0;
  overflow-wrap: anywhere;
}

.strategy-list {
  margin: 6px 0 8px;
  padding-left: 20px;
  font-size: 14px;
}

.reason {
  margin: 6px 0 8px;
  font-size: 14px;
  color: var(--ink-soft);
  overflow-wrap: anywhere;
}

.numbers {
  padding-left: 2.5em;
}

.numbers li {
  overflow-wrap: anywhere;
}

.ball.second {
  margin-left: 4px;
  color: var(--accent);
}

.legacy-note {
  margin-top: 16px;
}

.section-heading {
  margin: 24px 0 8px;
  font-size: 16px;
  color: var(--ink-soft);
}
</style>
