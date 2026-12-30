<script setup lang="ts">
import { direction, points } from '../format'

defineProps<{ value: number | null }>()
const SIGNS = { above: '▲', below: '▼', level: '' }
</script>

<template>
  <span class="gain" :class="direction(value)"
    ><span aria-hidden="true">{{ SIGNS[direction(value)] }}</span
    >{{ points(value) }}</span
  >
</template>
