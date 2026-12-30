<script setup lang="ts">
defineProps<{ message: string }>()
defineEmits<{ retry: [] }>()
</script>

<template>
  <div role="alert" class="problem">
    <p>{{ message }}</p>
    <button type="button" @click="$emit('retry')">重新讀取</button>
  </div>
</template>
