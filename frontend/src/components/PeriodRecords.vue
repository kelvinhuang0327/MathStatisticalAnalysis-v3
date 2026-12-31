<script setup lang="ts">
import { ref } from 'vue'

import { read, type PeriodRecord } from '../api'
import ProblemNote from './ProblemNote.vue'

const props = defineProps<{ code: string }>()

const records = ref<PeriodRecord[]>([])
const more = ref(true)
const loading = ref(false)
const problem = ref<string | null>(null)
const open = ref<number | null>(null)

async function load() {
  if (loading.value) return
  loading.value = true
  problem.value = null
  const oldest = records.value[records.value.length - 1]
  try {
    const page = await read<{ records: PeriodRecord[]; more: boolean }>(
      `/api/strategies/${props.code}/periods${oldest ? `?before=${oldest.period}` : ''}`,
    )
    records.value.push(...page.records)
    more.value = page.more
  } catch (error) {
    problem.value = error instanceof Error ? error.message : String(error)
  }
  loading.value = false
}

const outcome = (record: PeriodRecord) =>
  record.numbers.join(' ') + (record.second === null ? '' : ` ＋ ${record.second}`)
const reached = (record: PeriodRecord) => record.groups.filter((group) => group.success).length
const matches = (record: PeriodRecord, number: number) => record.numbers.includes(number)
</script>

<template>
  <div v-if="records.length" class="scroll-x" role="region" aria-label="逐期紀錄完整欄位" tabindex="0">
    <table>
      <thead>
        <tr>
          <th scope="col">期號</th>
          <th scope="col">日期</th>
          <th scope="col">實際結果</th>
          <th scope="col">成績</th>
          <th scope="col"><span class="hidden">組合</span></th>
        </tr>
      </thead>
      <tbody>
        <template v-for="record in records" :key="record.period">
          <tr>
            <td>{{ record.period }}</td>
            <td>
              {{ record.date
              }}<template v-if="record.origin"
                ><br /><span class="soft">{{ record.origin }}</span></template
              >
            </td>
            <td>{{ outcome(record) }}</td>
            <td v-if="record.success === null">{{ record.state }}</td>
            <td v-else-if="record.success">✓ 達標 {{ reached(record) }} 組</td>
            <td v-else class="soft">未達標</td>
            <td class="number">
              <button
                v-if="record.groups.length"
                type="button"
                class="link"
                :aria-expanded="open === record.period"
                @click="open = open === record.period ? null : record.period"
              >
                {{ open === record.period ? '收起' : `看 ${record.groups.length} 組` }}
              </button>
            </td>
          </tr>
          <tr v-if="open === record.period">
            <td colspan="5">
              <ol class="groups">
                <li v-for="(group, index) in record.groups" :key="index">
                  <span
                    v-for="number in group.numbers"
                    :key="number"
                    class="ball"
                    :class="{ hit: matches(record, number) }"
                    >{{ number }}</span
                  >
                  <span v-if="group.second !== null" class="ball" :class="{ hit: group.second_hit }"
                    >＋{{ group.second }}</span
                  >
                  <span class="soft">
                    相符 {{ group.hits }} 個{{ group.second_hit ? '，另一個號碼也相符' : ''
                    }}{{ group.success ? '，達標' : '' }}
                  </span>
                </li>
              </ol>
            </td>
          </tr>
        </template>
      </tbody>
    </table>
  </div>
  <ProblemNote v-if="problem" :message="problem" @retry="load" />
  <p v-else-if="!more && !records.length" class="empty">還沒有逐期紀錄。</p>
  <button v-else-if="more" type="button" class="quiet" :disabled="loading" @click="load">
    {{ loading ? '讀取中…' : records.length ? '再讀取 20 期' : '讀取逐期紀錄' }}
  </button>
</template>
