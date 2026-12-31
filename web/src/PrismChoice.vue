<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Gem, RefreshCw, Timer } from 'lucide-vue-next'
import Card from './Card.vue'
import { choosing, redraw, seconds } from './game'

defineProps<{title:string; cards:string[]}>()
const modal = ref<HTMLDialogElement>()
onMounted(()=>modal.value?.showModal())
</script>

<template>
  <dialog ref="modal" class="prism-choice" aria-labelledby="prism-heading" aria-describedby="prism-rule prism-auto" @cancel.prevent>
    <div class="top">
      <span><Gem :size="18"/>{{title}}</span>
      <time :class="{urgent:seconds<=3}"><Timer :size="16"/>{{seconds}} 秒</time>
    </div>
    <h2 id="prism-heading" tabindex="-1" autofocus>点选一张手牌刷新</h2>
    <p id="prism-rule">换成随机花色的 <b>J、Q、K 或 A</b>，可能与原牌相同。</p>
    <div class="choices">
      <button v-for="(code,index) in cards" :key="index" :disabled="choosing || !seconds" @click="redraw(index)">
        <Card :code="code"/>
        <span><RefreshCw :size="15"/>刷新这张</span>
      </button>
    </div>
    <p id="prism-auto" role="status">{{choosing?'正在刷新…':seconds?'超时将随机替你选一张':'正在自动选牌…'}}</p>
  </dialog>
</template>

<style scoped>
.prism-choice{width:min(430px,93vw);max-width:none;max-height:94dvh;padding:20px clamp(14px,4vw,26px);
  color:#f3faff;text-align:center;overflow:auto;overscroll-behavior:contain;border:1px solid transparent;border-radius:22px;
  background:radial-gradient(ellipse at 50% 0%,#243366,#101a39 67%,#0a142d) padding-box,var(--spectrum) border-box;
  box-shadow:0 12px 48px #0008,0 0 34px #7ecaff30;animation:arrive .24s ease-out}
.prism-choice::backdrop{background:#020927a6;backdrop-filter:blur(5px)}
.top,.top>*,button span{display:flex;align-items:center;gap:7px}
.top{justify-content:space-between;font-weight:700}
.top span{background:linear-gradient(105deg,#82fff1,#b2c7ff,#ffade5,#ffdcab);background-clip:text;color:transparent}
.top svg{color:#98f6ff}
time{font-variant-numeric:tabular-nums;font-size:14px;color:#b0efff}
time.urgent,.urgent svg{color:#ffa695}
h2{margin:16px 0 5px;font-size:clamp(21px,6vw,26px);outline:none}
p{color:#c3d2ee;font-size:14px;text-wrap:balance}
b{color:#fff0b4;white-space:nowrap}
.choices{display:flex;justify-content:center;gap:clamp(12px,4vw,24px);margin:20px auto 16px}
button{--card:clamp(74px,25vw,104px);flex-direction:column;gap:14px;padding:14px clamp(10px,4vw,22px) 12px;
  border-radius:15px;background:#94beff12;border:1px solid #a0dfff52;color:#b6f5ff;font-size:14px;font-weight:700}
button:is(:hover,:focus-visible):enabled{border-color:#8bf4ff;background:#96ddff1c;box-shadow:0 0 24px #6abfff42}
#prism-auto{font-size:13px;color:#a1b7dc}
@keyframes arrive{from{opacity:0;transform:translateY(10px) scale(.97)}}
@media(max-height:470px){
  .prism-choice{padding-block:10px}
  h2{margin:3px 0;font-size:19px}
  .choices{margin:10px auto}
  button{--card:clamp(52px,18dvh,74px);padding:8px 16px;gap:7px}
  p{font-size:13px}
}
</style>
