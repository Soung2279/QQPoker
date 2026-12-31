<script setup lang="ts">
import { onUnmounted, ref, watch } from 'vue'
import { fmt, motion, signed, type Seat } from './game'

const props = defineProps<{player:Seat}>()
const credit = ref(0)
const beforeCredit = ref(false)
let reveal:number, finish:number
function clear() {
  clearTimeout(reveal)
  clearTimeout(finish)
}
// A sync or reconnect can contain the most recent refund; only animate a new one.
watch(()=>props.player.refund?.version,()=>{
  clear()
  credit.value = props.player.refund?.amount ?? 0
  beforeCredit.value = motion.value && !document.hidden
  reveal = window.setTimeout(()=>beforeCredit.value=false,420)
  finish = window.setTimeout(()=>credit.value=0,1350)
})
onUnmounted(clear)
</script>

<template>
  <b class="balance"><i class="chip gold"/>{{fmt(player.stack-(beforeCredit ? credit : 0))}}
    <span v-if="credit" :key="player.refund?.version" class="refund" role="status">{{signed(credit)}}</span>
  </b>
</template>

<style scoped>
.balance{position:relative}
.refund{position:absolute;inset:0;text-align:center;z-index:3;pointer-events:none;font-size:max(16px,1.2em);font-weight:900;
  background:linear-gradient(110deg,#ffe687,#6bfcf3,#fea1fc);background-clip:text;color:transparent;
  filter:drop-shadow(0 2px 1px #100e32) drop-shadow(0 0 3px #000);transform:translateY(-195%)}
.app:not(.no-motion) .refund{animation:rise 1.35s ease-out forwards}
.app:not(.no-motion) .balance:has(.refund):before{content:'';position:absolute;inset:-28% -15%;border-radius:50%;
  background:linear-gradient(120deg,transparent 34%,#ff77d3ad,#65eaffc9,#fff,#fff897ad,transparent 66%) 100% 0/320% 100%;
  animation:flash .55s ease-out forwards;z-index:1;pointer-events:none}
@keyframes flash{to{background-position:0 0}}
@keyframes rise{0%{opacity:0;transform:scale(.65)}28%{opacity:1;transform:translateY(-160%) scale(1.2)}
  72%{opacity:1}100%{opacity:0;transform:translateY(-310%)}}
</style>
