<script setup lang="ts">
import { ref } from 'vue'
import { avatarStyle } from './game'
import ScoreFrame from './ScoreFrame.vue'

defineProps<{ photo?: string|null; avatar?: number; score?: number; settling?: boolean }>()
const failed = ref('')
</script>

<template>
  <span class="avatar" :style="avatarStyle(avatar ?? 0)">
    <img v-if="photo && failed!==photo" :key="photo" :src="photo" alt=""
      @error="failed=($event.target as HTMLImageElement).getAttribute('src') ?? ''"/>
    <ScoreFrame v-if="score!=null" :score="score" :settling="settling"/>
  </span>
</template>

<style scoped>
.avatar{position:relative}
.avatar:has(img){background-image:none}
.avatar img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;border-radius:inherit}
</style>
