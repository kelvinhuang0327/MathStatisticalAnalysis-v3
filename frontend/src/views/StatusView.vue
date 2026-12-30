<script setup lang="ts">
import { onMounted, ref } from 'vue'

interface Health {
  version: string
  categories: string[]
}

const health = ref<Health | null>(null)
const failed = ref(false)

async function load() {
  failed.value = false
  try {
    const response = await fetch('/api/health')
    if (!response.ok) throw new Error(String(response.status))
    health.value = (await response.json()) as Health
  } catch {
    health.value = null
    failed.value = true
  }
}

onMounted(load)
</script>

<template>
  <h1>系統狀態</h1>
  <div v-if="failed" role="alert" class="problem">
    <p>無法連線到本機服務。請確認執行 <code>./msa run</code> 的視窗還開著。</p>
    <button type="button" @click="load">重新連線</button>
  </div>
  <p v-else-if="!health" class="empty">讀取中…</p>
  <dl v-else>
    <dt>本機服務</dt>
    <dd>正常</dd>
    <dt>版本</dt>
    <dd>{{ health.version }}</dd>
    <dt>類別</dt>
    <dd>{{ health.categories.join('、') }}</dd>
    <dt>資料</dt>
    <dd>尚未轉入</dd>
  </dl>
</template>
