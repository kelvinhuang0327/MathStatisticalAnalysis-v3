<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'

import { send, type Intake, type PeriodContent, type SystemStatus } from '../api'

const props = defineProps<{ status: SystemStatus }>()
const emit = defineEmits<{ changed: [] }>()

const busy = ref(false)
const refused = ref<string | null>(null)
const latest = computed(() => props.status.intake)
const hasPendingConflicts = computed(() => (latest.value?.conflicts.length ?? 0) > 0)

async function post(path: string, content?: object) {
  busy.value = true
  refused.value = null
  try {
    await send<Intake>('POST', path, content)
  } catch (error) {
    refused.value = error instanceof Error ? error.message : String(error)
  }
  busy.value = false
  emit('changed')
}

const summary = computed(() => {
  const added = Object.entries(latest.value?.added ?? {}).filter(([, count]) => count > 0)
  if (!added.length) return '沒有新的期次。'
  return `新增 ${added.map(([category, count]) => `${category} ${count} 期`).join('、')}。`
})

function described(item: PeriodContent) {
  const second = item.second === null ? '' : ` ＋ ${item.second}`
  return `${item.date}　${item.numbers.join('、')}${second}`
}

function choose(item: Intake['conflicts'][number], option: PeriodContent & { source: string }) {
  const current = item.options[0]?.source === '目前使用的'
  const replaces = current && option !== item.options[0]
  const warning = `${item.category} 第 ${item.period} 期會改成新的內容，這一期起的成績全部重算。確定嗎？`
  if (replaces && !window.confirm(warning)) return
  const { category, period, date, numbers, second } = option
  void post('/api/choices', { category, period, date, numbers, second })
}

const SIZES: Record<string, number> = { B649: 6, P638: 6, T539: 5 }
const form = reactive({ category: 'B649', period: '', date: '', numbers: '', second: '' })
const hasSecond = computed(() => form.category !== 'T539')
const nextPeriod = computed(
  () => props.status.categories.find((item) => item.category === form.category)?.next_period,
)
watch(nextPeriod, (period) => (form.period = String(period ?? '')), { immediate: true })

async function enter() {
  const numbers = (form.numbers.match(/\d+/g) ?? []).map(Number)
  if (numbers.length !== SIZES[form.category]) {
    refused.value = `${form.category} 要輸入 ${SIZES[form.category]} 個號碼`
    return
  }
  await post('/api/periods', {
    category: form.category,
    period: Number(form.period),
    date: form.date,
    numbers,
    second: hasSecond.value ? Number(form.second) : null,
  })
  if (refused.value === null) form.numbers = form.second = ''
}
</script>

<template>
  <h2>期次更新</h2>
  <p class="actions">
    <button type="button" :disabled="busy || hasPendingConflicts" @click="post('/api/update')">
      {{ busy ? '更新中…' : '更新到最新' }}
    </button>
    <span class="soft">從官方網站取得，也會讀取放在 data/upload/ 的檔案。完成後自動補算。</span>
  </p>
  <p v-if="refused" class="notice" role="alert">{{ refused }}</p>
  <template v-if="latest">
    <p role="status">{{ summary }}</p>
    <p v-for="problem in latest.problems" :key="problem" class="notice" role="alert">
      {{ problem }}
    </p>
    <p v-for="(period, category) in latest.gaps" :key="category" class="notice" role="alert">
      {{ category }} 缺第 {{ period }} 期，之後的先不加入。可以在下面手動輸入。
    </p>
    <fieldset v-for="item in latest.conflicts" :key="`${item.category}${item.period}`">
      <legend>{{ item.category }} 第 {{ item.period }} 期有不同的內容</legend>
      <p v-if="item.fixed" class="soft">挑選期的資料已經核對過，不能改。</p>
      <p v-for="option in item.options" :key="option.source + described(option)" class="actions">
        <button v-if="!item.fixed" type="button" :disabled="busy" @click="choose(item, option)">
          用這個
        </button>
        <span>{{ option.source }}：{{ described(option) }}</span>
      </p>
    </fieldset>
  </template>

  <details>
    <summary>手動輸入一期</summary>
    <form class="fields" @submit.prevent="enter">
      <label
        >類別
        <select v-model="form.category" name="category">
          <option v-for="(_, category) in SIZES" :key="category">{{ category }}</option>
        </select></label
      >
      <label>期號 <input v-model="form.period" name="period" inputmode="numeric" required /></label>
      <label>日期 <input v-model="form.date" name="date" type="date" required /></label>
      <label
        >號碼
        <input v-model="form.numbers" name="numbers" placeholder="用空格或逗號分開" required
      /></label>
      <label v-if="hasSecond"
        >{{ form.category === 'P638' ? '第二區' : '另外的號碼' }}
        <input v-model="form.second" name="second" inputmode="numeric" required
      /></label>
      <button type="submit" :disabled="busy || hasPendingConflicts">加入</button>
    </form>
  </details>
</template>
