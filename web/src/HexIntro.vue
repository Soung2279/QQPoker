<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Shrink, RefreshCw, Gem, WandSparkles, Flame, Swords, Coins, Zap, FlaskConical, Spade, Crown, Snowflake, Layers3 } from 'lucide-vue-next'
import { seconds, type Hex } from './game'

defineProps<{hex:Hex}>()
const icons = {
  basic:Shrink, refresh:RefreshCw, prism:Gem, mage:WandSparkles, lone:Flame, blade:Swords,
  wealth:Coins, glass:Zap, science:FlaskConical, ace:Spade, king:Crown, snow:Snowflake, giant:Layers3
}
const modal = ref<HTMLDialogElement>()
onMounted(()=>modal.value?.showModal())
</script>

<template>
  <dialog ref="modal" class="hex-intro" aria-labelledby="hex-title" aria-describedby="hex-rule" @cancel.prevent>
    <section>
      <div class="emblem" aria-hidden="true"><component :is="icons[hex.id]"/></div>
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
.emblem{isolation:isolate;width:clamp(68px,13vmin,124px);aspect-ratio:.87;margin:0 auto 20px;display:grid;
  place-items:center;filter:drop-shadow(0 0 24px #55ceff66);animation:ignite .8s ease-out}
.emblem:before,.emblem:after{content:'';position:absolute;inset:0;clip-path:polygon(50% 0,100% 25%,100% 75%,50% 100%,0 75%,0 25%);z-index:-1;
  background:conic-gradient(from 90deg,#a5ffff,#ffc1f3,#ffa7ca,#ffe9a2,#7deeff,#baacff,#a5ffff)}
.emblem:after{inset:4%;background:conic-gradient(from 60deg,#403686,#143463 16.6%,#363785 16.6%,#342359 33.3%,
  #20295e 33.3%,#5952ac 50%,#164272 50%,#365b8a 66.6%,#277496 66.6%,#4957a5 83.3%,#333f7b 83.3%,#655aaa)}
.emblem svg{width:51%;height:auto;stroke-width:1.7;filter:drop-shadow(0 0 6px #7dfcff)}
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
