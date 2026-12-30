<script setup lang="ts">
import { computed, ref, watch } from 'vue'

import { useRequest, type NextPage, type Proposed } from '../api'
import ChoiceRow from '../components/ChoiceRow.vue'
import GainValue from '../components/GainValue.vue'
import ProblemNote from '../components/ProblemNote.vue'
import { moment, percent } from '../format'
import { useQuery } from '../page'

const CATEGORIES = ['B649', 'P638', 'T539']
const START_GROUPS = 5

const { values: query, set } = useQuery()
const category = computed(
  () => CATEGORIES.find((item) => item === query.value.category) ?? CATEGORIES[0]!,
)
const { data, problem, loading, load } = useRequest<NextPage>(
  () => `/api/next?category=${category.value}`,
)

const sizes = computed(() =>
  [...new Set(data.value?.proposals.map((item) => item.groups))].sort((a, b) => a - b),
)
const groups = computed(() => {
  const wanted = Number(query.value.groups) || START_GROUPS
  return sizes.value.find((item) => item === wanted) ?? sizes.value[0] ?? null
})
/** 精確期望達標率高的在前；一樣時照原本的順序。 */
const shown = computed(() =>
  (data.value?.proposals ?? [])
    .filter((item) => item.groups === groups.value)
    .sort((a, b) => b.expected - a.expected),
)

const copied = ref<string | null>(null)
const failed = ref(false)
watch([category, groups], () => {
  copied.value = null
  failed.value = false
})
const two = (number: number) => String(number).padStart(2, '0')
async function copy(item: Proposed) {
  try {
    await navigator.clipboard.writeText(
      item.numbers.map((group) => group.map(two).join(' ')).join('\n'),
    )
    copied.value = item.title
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
      @choose="(id) => set({ category: id })"
    />
    <ChoiceRow
      v-if="sizes.length && !problem"
      label="組數"
      name="groups"
      :choices="sizes.map((id) => ({ id, label: String(id) }))"
      :chosen="groups ?? 0"
      @choose="(id) => set({ groups: String(id) })"
    />
  </div>

  <ProblemNote v-if="problem" :message="problem" @retry="load" />
  <p v-else-if="!data" class="empty">讀取中…</p>
  <p v-else-if="data.source === null" class="empty">
    {{ data.category }} 的下期組合尚未產生。目前只有 B649 由舊系統自動產生。
  </p>
  <section v-else :class="{ stale: loading }" :aria-busy="loading">
    <p v-if="data.expired" class="notice" role="status">
      第 {{ data.period }} 期已經過了更新時間，下一期的組合還沒有產生。以下是舊的組合。
    </p>
    <p class="facts">
      第 <strong>{{ data.period }}</strong> 期，{{ moment(data.scheduled_at!) }} 更新。<br />
      <span class="soft"
        >來源：{{ data.source }}，{{ moment(data.produced_at!) }} 產生，只用到
        {{ data.seen_until }} 期以前的資料。</span
      >
    </p>
    <p class="soft">
      依目前的研究，沒有策略能預測下一期。組合之間的差別只來自排法：排得越分散，期望達標率越高。
    </p>

    <article v-for="item in shown" :key="item.title" class="proposal">
      <header>
        <h2>
          <a
            v-if="item.code"
            :href="`#/ranking?category=${data.category}&groups=${item.groups}&strategy=${item.code}`"
            >{{ item.title }}</a
          >
          <template v-else>{{ item.title }}</template>
        </h2>
        <button type="button" @click="copy(item)">
          {{ copied === item.title ? '已複製' : `複製 ${item.groups} 組` }}
        </button>
      </header>
      <p class="soft">
        期望達標率 {{ percent(item.expected) }}，隨機基準 {{ percent(item.baseline) }}，結構增益
        <GainValue :value="item.structure_gain" /> 個百分點
      </p>
      <ol class="numbers">
        <li v-for="(group, index) in item.numbers" :key="index">
          <span v-for="number in group" :key="number" class="ball">{{ two(number) }}</span>
        </li>
      </ol>
    </article>
    <p v-if="failed" role="alert" class="problem">
      瀏覽器不允許複製。請直接選取上面的號碼。
    </p>
  </section>
</template>
