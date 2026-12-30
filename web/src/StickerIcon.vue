<script setup lang="ts">
import { stickers, type Sticker } from './game'
defineProps<{item:Sticker}>()
</script>

<template>
  <span :class="['sticker',item]"><b>{{stickers[item]}}</b></span>
</template>

<style scoped>
.sticker{display:grid;place-items:end center;aspect-ratio:1;width:100%;background:url(/stickers.webp) 0 0/200% 200% no-repeat;
  filter:drop-shadow(0 2px 3px #03112599)}
.allin{background-position:100% 0}
.mercy{background-position:0 100%}
.shock{background-position:100% 100%}
.sticker b{transform:translateY(22%);font-weight:900;line-height:1.22;letter-spacing:.04em;white-space:nowrap;
  color:#fff6cd;-webkit-text-stroke:.24em #472014;paint-order:stroke fill;text-shadow:0 .12em #472014}
</style>
