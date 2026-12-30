<script setup lang="ts">
import { Coins, SmilePlus } from 'lucide-vue-next'
import { cooldown, fmt, send, table } from './game'
</script>

<template>
  <button v-if="table?.canRefill" class="primary" @click="send('refill',{balance:table.me.stack})">
    <Coins/>补充 {{fmt(table.refillAmount)}} · 今日剩 {{table.refillsLeft}} 次
  </button>
  <button v-else-if="table?.refillsLeft===0" class="primary" :disabled="!!cooldown"
    @click="send('reaction',{target:table.me.id,item:'beg'})">
    <SmilePlus/>今日次数用完 · {{cooldown?'冷却 1s':'求打赏'}}
  </button>
</template>
