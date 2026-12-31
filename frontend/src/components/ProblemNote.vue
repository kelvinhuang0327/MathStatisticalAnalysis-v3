<script setup lang="ts">
defineProps<{ message: string }>()
defineEmits<{ retry: [] }>()

const NO_DATABASE = '還沒有資料。先轉入舊系統的結果。'
</script>

<template>
  <div role="alert" class="problem">
    <p v-if="message === NO_DATABASE">
      目前沒有可顯示的研究資料。第一次使用時，請依 README 的「轉入舊系統的結果」完成一次轉入。
      已有備份的話，也可以從備份還原。完成後按「重新讀取」。
    </p>
    <p v-else>{{ message }}</p>
    <button type="button" @click="$emit('retry')">重新讀取</button>
  </div>
</template>
