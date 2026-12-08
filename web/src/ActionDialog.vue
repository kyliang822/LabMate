<script setup lang="ts">
import { onMounted, ref } from 'vue'
defineProps<{title:string; busy?:boolean}>()
const emit = defineEmits<{close:[]}>()
const dialog = ref<HTMLDialogElement>()
onMounted(() => dialog.value?.showModal())
</script>
<template>
  <dialog ref="dialog" :aria-label="title" @cancel.prevent="!busy && emit('close')">
    <header class="dialog-head"><h2>{{ title }}</h2><button type="button" class="quiet" aria-label="关闭窗口" :disabled="busy" @click="emit('close')">×</button></header>
    <slot/>
  </dialog>
</template>
