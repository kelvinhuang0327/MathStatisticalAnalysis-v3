<script setup lang="ts">
import { oneDecimal } from '../format'

const props = defineProps<{ average: number | null; nominal: number }>()

const flagged = () => props.average !== null && props.average < props.nominal * 0.95
</script>

<template>
  <span v-if="flagged()" class="distinct-groups">
    實際不同的組合約 {{ oneDecimal(average!) }} 組
  </span>
</template>

<style scoped>
.distinct-groups {
  display: block;
  margin-top: 2px;
  color: var(--ink-soft);
  font-size: 12px;
  line-height: 1.4;
  white-space: normal;
}

/* 詳情表格的欄位很多，標示換行才不會把最右欄擠出去。 */
th > .distinct-groups {
  max-width: 6em;
}

.metric-card > .distinct-groups {
  margin-bottom: 8px;
}
</style>
