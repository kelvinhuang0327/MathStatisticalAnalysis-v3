<script setup lang="ts" generic="T extends string | number">
defineProps<{ label: string; name: string; choices: { id: T; label: string }[]; chosen: T }>()
defineEmits<{ choose: [id: T] }>()
</script>

<template>
  <fieldset class="choice">
    <legend>{{ label }}</legend>
    <label v-for="item in choices" :key="item.id" :class="{ chosen: item.id === chosen }">
      <input
        type="radio"
        :name="name"
        :value="item.id"
        :checked="item.id === chosen"
        @change="$emit('choose', item.id)"
      />{{ item.label }}
    </label>
  </fieldset>
</template>
