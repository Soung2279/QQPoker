<script setup lang="ts">
import Card from './Card.vue'
defineProps<{code:string;high?:boolean;original?:string}>()
</script>
<template>
  <div class="deal-card" :class="{concealed:code==='?'}">
    <div class="turn-card">
      <Card :code="code" :class="{high}"/>
      <Card v-if="original" class="original" :code="original" aria-hidden="true"/>
      <template v-if="code!=='?'">
        <Card class="cover" code="?" aria-hidden="true"/>
        <div class="gleam"/>
      </template>
    </div>
  </div>
</template>
<style>
.deal-card{position:relative;perspective:720px}
.turn-card{position:relative;transform-style:preserve-3d}
.turn-card>*{backface-visibility:hidden;-webkit-backface-visibility:hidden}
.turn-card .cover{position:absolute;inset:0;transform:rotateY(180deg)}
.turn-card .gleam{position:absolute;inset:0;border-radius:9%;pointer-events:none;opacity:0;
  background:linear-gradient(115deg,transparent 37%,#ffe4a16e 42%,#fff 49%,#fff7d8ae 53%,transparent 61%)
    100% 50%/340% 100% no-repeat;transform:translateZ(.5px)}
.turn-card .high+.cover+.gleam{top:-4px;bottom:4px}
</style>
