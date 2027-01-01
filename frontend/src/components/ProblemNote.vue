<script setup lang="ts">
defineProps<{ message: string }>()
defineEmits<{ retry: [] }>()

const NO_DATABASE = '還沒有資料。請先更新期次。'
</script>

<template>
  <div role="alert" class="problem">
    <p v-if="message === NO_DATABASE">
      目前沒有可顯示的研究資料。請先更新期次，或從備份還原，再按「重新讀取」。
    </p>
    <p v-else>{{ message }}</p>
    <button type="button" @click="$emit('retry')">重新讀取</button>
  </div>
</template>
