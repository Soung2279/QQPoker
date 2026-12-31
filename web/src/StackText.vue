<script setup lang="ts">
import { onUnmounted, ref, watch } from 'vue'
import { fmt, motion, reaction, signed, type Seat } from './game'

const props = defineProps<{player:Seat; refundSource?:HTMLElement}>()
const balance = ref<HTMLElement>()
const flight = ref<{ '--dx':string; '--dy':string }>()
const credit = ref(0)
const pending = ref(0)
const flash = ref(0)
let reveal:number, finish:number
function clear() {
  clearTimeout(reveal)
  clearTimeout(finish)
  flight.value = undefined
  pending.value = credit.value = 0
}
// A sync or reconnect can contain the most recent refund; only animate a new one.
function showCredit(amount:number, delay=false) {
  clear()
  if (!amount) return
  // The owner's basic refund follows the normal pot payout. Anchor the
  // flight to the balance so its destination follows the actual seat.
  if (delay && motion.value && !document.hidden) {
    pending.value = amount
    if (props.refundSource && balance.value) {
      const from = props.refundSource.getBoundingClientRect()
      const to = balance.value.getBoundingClientRect()
      flight.value = {
        '--dx':`${from.left + from.width/2 - to.left - to.width/2}px`,
        '--dy':`${from.top + from.height/2 - to.top - to.height/2}px`
      }
      reveal = window.setTimeout(()=>showCredit(amount),1500)
      return
    }
    reveal = window.setTimeout(()=>pending.value=0,420)
  }
  flash.value++
  credit.value = amount
  finish = window.setTimeout(()=>credit.value=0,1350)
}
watch(()=>props.player.refund?.version,()=>showCredit(props.player.refund?.amount ?? 0,true),{flush:'post'})
watch(motion,enabled=>{ if (!enabled && pending.value) showCredit(pending.value) })
watch(reaction,event=>{
  if (event?.reward && (event.sender===props.player.id || event.target===props.player.id)) showCredit(event.reward)
})
onUnmounted(clear)
</script>

<template>
  <b ref="balance" class="balance"><i class="chip gold"/>{{fmt(player.stack-pending)}}
    <span v-if="flight" class="refund-flight" :style="flight" aria-hidden="true">
      <i v-for="n in 9" :key="n" class="refund-coin" :style="{'--i':n-1}"/>
    </span>
    <span v-if="credit" :key="flash" class="refund" :class="{rebate:refundSource}" role="status">
      {{refundSource?'返还 ':''}}{{signed(credit)}}
    </span>
  </b>
  <span v-if="flight" class="available">返还中…</span>
  <slot v-else/>
</template>

<style scoped>
.balance{position:relative}
.refund-flight{position:absolute;top:50%;left:50%;z-index:4;pointer-events:none}
.refund-coin{position:absolute;width:clamp(15px,2.6vh,23px);aspect-ratio:1;translate:-50% -50%;border-radius:50%;
  border:2px solid #fff2a2;background:radial-gradient(ellipse at 32% 27%,#fffacd,#ffc129 40%,#ef7d04 82%);
  box-shadow:inset 0 0 0 2px #ee9c0d,0 2px 0 #ad500b,0 0 9px #ffdd59;
  --arc:min(22vw,118px);animation:collect .64s calc(.52s + var(--i)*.042s) both}
.refund-coin:nth-child(even){--arc:min(31vw,166px)}
.refund-coin:after{content:'';position:absolute;inset:15%;background:#fff8bd;
  clip-path:polygon(50% 0,65% 35%,100% 50%,65% 65%,50% 100%,35% 65%,0 50%,35% 35%)}
@keyframes collect{
  from{transform:translate(var(--dx),var(--dy)) scale(.35);opacity:0;animation-timing-function:ease-out}
  12%{opacity:1}
  44%{transform:translate(calc(var(--dx)*.6 + var(--arc)),calc(var(--dy)*.86)) rotateY(210deg) scale(1.1);animation-timing-function:ease-in}
  96%{opacity:1}
  to{transform:translate(0,0) rotateY(540deg) scale(.65);opacity:0}
}
.refund{position:absolute;inset:0;text-align:center;z-index:3;pointer-events:none;font-size:max(16px,1.2em);font-weight:900;
  background:linear-gradient(110deg,#ffe687,#6bfcf3,#fea1fc);background-clip:text;color:transparent;
  filter:drop-shadow(0 2px 1px #100e32) drop-shadow(0 0 3px #000);transform:translateY(-195%)}
.refund.rebate{inset:auto auto 0 50%;translate:-50% 0;white-space:nowrap;color:#fff1a3;
  font-size:clamp(14px,2vh,18px);background:#482300ed;border:1px solid #ffdc82;padding:4px 10px;border-radius:20px}
.app:not(.no-motion) .refund{animation:rise 1.35s ease-out forwards}
.app:not(.no-motion) .balance:has(.refund):before{content:'';position:absolute;inset:-28% -15%;border-radius:50%;
  background:linear-gradient(120deg,transparent 34%,#ff77d3ad,#65eaffc9,#fff,#fff897ad,transparent 66%) 100% 0/320% 100%;
  animation:flash .55s ease-out forwards;z-index:1;pointer-events:none}
@keyframes flash{to{background-position:0 0}}
@keyframes rise{0%{opacity:0;transform:scale(.65)}28%{opacity:1;transform:translateY(-160%) scale(1.2)}
  72%{opacity:1}100%{opacity:0;transform:translateY(-310%)}}
</style>
