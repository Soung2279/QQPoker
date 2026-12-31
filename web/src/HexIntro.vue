<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { seconds, type Hex } from './game'
import HexEmblem from './HexEmblem.vue'

defineProps<{hex:Hex}>()
const modal = ref<HTMLDialogElement>()
onMounted(()=>modal.value?.showModal())
</script>

<template>
  <dialog ref="modal" class="hex-intro" aria-labelledby="hex-title" aria-describedby="hex-rule" @cancel.prevent>
    <section>
      <HexEmblem class="emblem" :kind="hex.id"/>
      <div class="eyebrow">本手海克斯</div>
      <h2 id="hex-title" tabindex="-1" autofocus>{{hex.title}}</h2>
      <p id="hex-rule">{{hex.description}}</p>
      <time>{{seconds}} 秒后发牌</time>
    </section>
  </dialog>
</template>

<style scoped>
.hex-intro{position:fixed;inset:0;width:100%;height:100%;max-width:none;max-height:none;margin:0;
  padding:20px;border:none;background:transparent;color:#f5f8ff;overscroll-behavior:contain}
.hex-intro[open]{display:grid;place-items:center}
.hex-intro::backdrop{backdrop-filter:blur(9px);background:
  radial-gradient(ellipse at 30% 0%,#0ec3cf35,transparent 47%),
  radial-gradient(ellipse at 82% 85%,#a039e638,transparent 46%),#030820de}
section{position:relative;width:min(94%,630px);text-align:center;animation:arrive .55s ease-out both}
.emblem{width:clamp(68px,13vmin,124px);margin:0 auto 20px;
  filter:drop-shadow(0 0 24px #55ceff66);animation:ignite .8s ease-out}
.eyebrow{font-weight:600;font-size:clamp(13px,1.6vw,17px);letter-spacing:.26em;color:#a1dafa;
  display:flex;align-items:center;justify-content:center;gap:16px}
.eyebrow:before,.eyebrow:after{content:'';height:1px;width:19%;background:linear-gradient(90deg,transparent,#94c6ff)}
.eyebrow:after{transform:rotate(180deg)}
h2{margin:8px 0 16px;font-size:clamp(30px,8.3vw,70px);line-height:1.3;font-weight:900;letter-spacing:.04em;
  background:linear-gradient(105deg,#ffe6a9 4%,#97ffef 28%,#75d4ff 44%,#c0acff 65%,#ffa8df 83%,#ffdcaf);
  color:transparent;background-clip:text;filter:drop-shadow(0 0 22px #9ab2ff44);outline:none}
p{line-height:1.8;font-size:clamp(16px,2.2vw,23px);text-wrap:balance}
time{display:block;margin-top:28px;color:#a0b5d0;letter-spacing:.12em;font-variant-numeric:tabular-nums}
@keyframes arrive{from{opacity:0;transform:translateY(16px) scale(.95)}}
@keyframes ignite{from{filter:drop-shadow(0 0 50px #74ecff) brightness(3);transform:scale(.55) rotate(-20deg)}}
@media(max-height:480px){.emblem{width:50px;margin-bottom:8px}h2{font-size:32px;margin:3px auto}time{margin-top:12px}p{font-size:16px}}
</style>
