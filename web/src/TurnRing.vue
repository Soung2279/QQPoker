<script setup lang="ts">
import { remaining } from './game'

defineProps<{duration:number}>()
</script>

<template>
  <span aria-hidden="true" class="turn-ring" :style="{'--clock':Math.min(1,remaining/duration)*360+'deg'}"/>
</template>

<style scoped>
.turn-ring{position:absolute;inset:0;border-radius:50%;pointer-events:none;
  background:conic-gradient(#5af4d0 var(--clock),#203e54 var(--clock))}
</style>
