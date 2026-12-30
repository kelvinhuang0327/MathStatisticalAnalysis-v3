<script setup lang="ts">
import { computed } from 'vue'

import { useRequest, type SystemStatus } from '../api'
import ProblemNote from '../components/ProblemNote.vue'
import { daysSince, moment, size } from '../format'

const LOW_SPACE = 5e9
const OLD_DAYS = 7

const { data, problem, loading, load } = useRequest<SystemStatus>(() => '/api/status')
const old = computed(
  () =>
    data.value?.categories.filter(
      (item) => item.last_date !== null && daysSince(item.last_date) > OLD_DAYS,
    ) ?? [],
)
</script>

<template>
  <h1>系統狀態</h1>
  <ProblemNote v-if="problem" :message="problem" @retry="load" />
  <p v-else-if="!data" class="empty">讀取中…</p>
  <section v-else :class="{ stale: loading }" :aria-busy="loading">
    <p v-if="old.length" class="notice" role="status">
      {{ old.map((item) => item.category).join('、') }}
      的資料超過 {{ OLD_DAYS }} 天沒有更新。每日更新還沒接上，目前只有挑選期的資料。
    </p>

    <h2>資料</h2>
    <div class="scroll-x">
      <table>
        <thead>
          <tr>
            <th scope="col">類別</th>
            <th scope="col">更新到</th>
            <th scope="col">日期</th>
            <th scope="col" class="number">期數</th>
            <th scope="col" class="number">啟用的策略</th>
            <th scope="col" class="number">已計分</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="item in data.categories" :key="item.category">
            <th scope="row">{{ item.category }}</th>
            <td>{{ item.last ?? '還沒有資料' }}</td>
            <td>{{ item.last_date ?? '—' }}</td>
            <td class="number">{{ item.periods.toLocaleString() }}</td>
            <td class="number">{{ item.strategies.toLocaleString() }}</td>
            <td class="number">{{ item.scored.toLocaleString() }}</td>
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
          >▼ 低於 {{ size(LOW_SPACE) }}，大量補算前先騰出空間</span
        >
      </dd>
      <dt>資料庫</dt>
      <dd>{{ size(data.database_bytes) }}，{{ moment(data.database_changed_at) }} 寫入</dd>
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
