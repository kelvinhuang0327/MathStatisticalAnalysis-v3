<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'

import { send, useRequest, type Backfill, type SystemStatus } from '../api'
import GainValue from '../components/GainValue.vue'
import PeriodIntake from '../components/PeriodIntake.vue'
import ProblemNote from '../components/ProblemNote.vue'
import { daysSince, moment, percent, size } from '../format'

const LOW_SPACE = 2e9
const OLD_DAYS = 7
const REFRESH_MS = 2000

const { data, problem, loading, load } = useRequest<SystemStatus>(() => '/api/status')
const old = computed(
  () =>
    data.value?.categories.filter(
      (item) => item.last_date !== null && daysSince(item.last_date) > OLD_DAYS,
    ) ?? [],
)

const missing = computed(
  () => data.value?.categories.reduce((sum, item) => sum + item.missing, 0) ?? 0,
)
/** 下一期還來得及事前固定的策略。 */
const waiting = computed(
  () => data.value?.categories.reduce((sum, item) => sum + item.waiting, 0) ?? 0,
)
const remaining = computed(() => {
  const parts = []
  if (missing.value) parts.push(`還有 ${missing.value.toLocaleString()} 筆沒有計算`)
  if (waiting.value) parts.push(`下一期還有 ${waiting.value.toLocaleString()} 個策略沒有事前固定`)
  return parts.length ? `${parts.join('，')}。只新增，不會改變已有的結果。` : null
})
const refused = ref<string | null>(null)

async function change(method: 'POST' | 'DELETE') {
  refused.value = null
  try {
    await send<Backfill>(method, '/api/backfill')
  } catch (error) {
    refused.value = error instanceof Error ? error.message : String(error)
  }
  await load()
}

// 補算時持續更新進度。
let timer = 0
watch(data, (status) => {
  window.clearTimeout(timer)
  if (status?.backfill.running) timer = window.setTimeout(load, REFRESH_MS)
})
onUnmounted(() => window.clearTimeout(timer))
</script>

<template>
  <h1>系統狀態</h1>
  <ProblemNote v-if="problem" :message="problem" @retry="load" />
  <p v-else-if="!data" class="empty">讀取中…</p>
  <section v-else :class="{ stale: loading }" :aria-busy="loading">
    <p v-if="old.length" class="notice" role="status">
      {{ old.map((item) => item.category).join('、') }}
      的資料超過 {{ OLD_DAYS }} 天沒有更新。請按「更新到最新」。
    </p>

    <h2>自動更新</h2>
    <dl v-if="data.nightly">
      <dt>上次結果</dt>
      <dd>
        <span :class="{ 'problem-text': data.nightly.result !== '成功' }">{{
          data.nightly.result
        }}</span>
        <template v-if="data.nightly.at">，{{ moment(data.nightly.at) }}</template>
      </dd>
      <dt>原因</dt>
      <dd>{{ data.nightly.reason }}</dd>
    </dl>
    <p v-if="data.nightly?.overdue" class="notice" role="status">超過 26 小時沒有更新。</p>

    <h2>資料</h2>
    <div class="scroll-x" role="region" aria-label="各類別資料完整欄位" tabindex="0">
      <table>
        <thead>
          <tr>
            <th scope="col">類別</th>
            <th scope="col">更新到</th>
            <th scope="col" class="number">還沒計算</th>
            <th scope="col">日期</th>
            <th scope="col" class="number">期數</th>
            <th scope="col" class="number">啟用的策略</th>
            <th scope="col" class="number">已計分</th>
            <th scope="col">下一期</th>
            <th scope="col" class="number">已事前固定</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in data.categories" :key="item.category">
            <th scope="row">{{ item.category }}</th>
            <td>{{ item.last ?? '還沒有資料' }}</td>
            <td class="number">{{ item.missing.toLocaleString() }}</td>
            <td>{{ item.last_date ?? '—' }}</td>
            <td class="number">{{ item.periods.toLocaleString() }}</td>
            <td class="number">{{ item.strategies.toLocaleString() }}</td>
            <td class="number">{{ item.scored.toLocaleString() }}</td>
            <td>{{ item.next_period ?? '—' }}</td>
            <td class="number">{{ item.ahead.toLocaleString() }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <PeriodIntake :status="data" @changed="load" />

    <h2>補算</h2>
    <template v-if="data.backfill.running">
      <p role="status">
        <template v-if="data.backfill.total === null">正在找出還沒計算的期數…</template>
        <template v-else>
          已完成 {{ data.backfill.done.toLocaleString() }} /
          {{ data.backfill.total.toLocaleString() }} 筆
        </template>
      </p>
      <p class="actions">
        <button type="button" :disabled="data.backfill.stopping" @click="change('DELETE')">
          {{ data.backfill.stopping ? '正在停止…' : '停止' }}
        </button>
        <span class="soft">可以隨時停止，已完成的會保留。</span>
      </p>
    </template>
    <p v-else class="actions">
      <button type="button" :disabled="remaining === null" @click="change('POST')">補算</button>
      <span class="soft">{{ remaining ?? '啟用中的策略每一期都算過了。' }}</span>
    </p>
    <p v-if="refused ?? data.backfill.error" class="notice" role="alert">
      {{ refused ?? data.backfill.error }}
    </p>
    <template v-if="data.backfill.problems.length">
      <p class="notice" role="alert">補算時有 {{ data.backfill.problems.length }} 個問題：</p>
      <ul>
        <li v-for="problem in data.backfill.problems" :key="problem">{{ problem }}</li>
      </ul>
    </template>

    <h2>切換後追蹤</h2>
    <p class="soft">期數還少，策略共用同一批結果，不能用來判斷策略有效。</p>
    <div class="scroll-x" role="region" aria-label="切換後追蹤完整欄位" tabindex="0">
      <table>
        <thead>
          <tr>
            <th scope="col">類別</th>
            <th scope="col" class="number">切換後期數</th>
            <th scope="col" class="number">事前固定</th>
            <th scope="col" class="number">平均達標率</th>
            <th scope="col" class="number">平均期望</th>
            <th scope="col" class="number">差值（百分點）</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in data.tracking" :key="item.category">
            <th scope="row">{{ item.category }}</th>
            <td class="number">{{ item.periods.toLocaleString() }}</td>
            <td class="number">{{ item.fixed.toLocaleString() }}</td>
            <td class="number">{{ percent(item.rate) }}</td>
            <td class="number">{{ percent(item.expected) }}</td>
            <td class="number"><GainValue :value="item.difference" /></td>
          </tr>
        </tbody>
      </table>
    </div>

    <h2>空間</h2>
    <dl>
      <dt>這台電腦剩餘</dt>
      <dd>
        {{ size(data.free_bytes) }}
        <span v-if="data.free_bytes < LOW_SPACE" class="problem-text"
          >▼ 空間偏少，低於 1 GB 就不能補算</span
        >
      </dd>
      <dt>資料庫</dt>
      <dd>{{ size(data.database_bytes) }}，{{ moment(data.database_changed_at) }} 寫入</dd>
    </dl>

    <h2>備份與新舊並行</h2>
    <dl>
      <dt>最近一次備份</dt>
      <dd v-if="data.backup_unavailable">無法讀取備份資料夾</dd>
      <dd v-else-if="data.backup">
        {{ moment(data.backup.time) }}，{{ size(data.backup.size) }}，共 {{ data.backup.count }} 份，最早
        {{ moment(data.backup.oldest) }}
        <span v-if="data.backup.overdue" class="problem-text">▼ 備份已超過 2 天</span>
      </dd>
      <dd v-else>還沒有備份（共 0 份）</dd>
      <dt v-if="data.nightly">另存</dt>
      <dd v-if="data.nightly">
        {{ data.nightly.copy_result }}<template v-if="data.nightly.copy_result_at"
          >，{{ moment(data.nightly.copy_result_at) }}</template
        ><template v-if="data.nightly.copy_result === '另存失敗' && data.nightly.copy_last_success_at"
          >；最近一次成功：{{ moment(data.nightly.copy_last_success_at) }}</template
        >
        <span v-if="data.nightly.copy_overdue" class="problem-text">▼ 另存已超過 2 天</span>
      </dd>
      <dt>新舊並行</dt>
      <dd v-if="data.parallel_day > 14">已滿 14 天，可以執行比對</dd>
      <dd v-else-if="data.parallel_day > 0">第 {{ data.parallel_day }} 天，共 14 天</dd>
      <dd v-else>尚未開始</dd>
    </dl>

    <h2>工作</h2>
    <p v-if="!data.work.length" class="empty">目前沒有執行中或中斷的工作。</p>
    <dl v-else>
      <template v-for="item in data.work" :key="item.title">
        <dt>{{ item.title }}</dt>
        <dd>{{ item.running ? '執行中' : '已中斷，重新執行會接續' }}</dd>
      </template>
    </dl>

    <p class="actions">
      <button type="button" @click="load">重新整理</button>
      <span class="soft">版本 {{ data.version }}</span>
    </p>
  </section>
</template>
