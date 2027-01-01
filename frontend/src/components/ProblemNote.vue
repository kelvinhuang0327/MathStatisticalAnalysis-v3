<script setup lang="ts">
defineProps<{ message: string }>()
defineEmits<{ retry: [] }>()

const NO_DATABASE = '還沒有資料。請先從備份還原。'
</script>

<template>
  <div role="alert" class="problem">
    <p v-if="message === NO_DATABASE">
      目前沒有可顯示的資料。請依 README 的「備份與還原」從備份還原，完成後按「重新讀取」。
    </p>
    <p v-else>{{ message }}</p>
    <button type="button" @click="$emit('retry')">重新讀取</button>
  </div>
</template>
