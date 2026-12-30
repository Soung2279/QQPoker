<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { motion } from './game'

const props = defineProps<{ score: number; settling?: boolean }>()
// Special is reserved for a future award, outside the score thresholds.
type Frame = 'base' | 'low' | 'medium' | 'high' | 'special'
const frame = computed<Frame>(() => {
  if (props.score >= 50000) return 'high'
  if (props.score >= 10000) return 'medium'
  if (props.score >= 1000) return 'low'
  return 'base'
})

const equipping = ref(false)
watch(frame, () => {
  equipping.value = !!props.settling && motion.value && !document.hidden
})
</script>

<template>
  <span v-if="frame !== 'base' || equipping" :key="frame" aria-hidden="true"
    class="score-frame" :data-frame="frame" :class="{equipping}" @animationend.self="equipping=false">
    <template v-if="frame !== 'base'">
      <i class="rim"/>
      <i class="glint"/>
      <template v-if="frame==='medium' || frame==='high'">
        <i class="crest">
          <i class="wing left"/><i class="wing right"/>
          <i class="jewel"/>
        </i>
      </template>
      <template v-if="frame==='high'">
        <i class="crown"/>
        <i class="orbit"><i/><i/></i>
      </template>
    </template>
  </span>
</template>

<style scoped>
.score-frame{
  --light:#c6d7e9;
  --metal:conic-gradient(#f3ffff,#549ce3 14%,#d6ffff 26%,#3272ba 40%,#b0f5ff 51%,#3374b4 68%,#fff 87%,#f3ffff);
  --band:4%;
  position:absolute;inset:-1px;border-radius:50%;pointer-events:none;
}
[data-frame=low]{--light:#79dfff;box-shadow:0 0 0 1px #a4eaff,0 0 7px #4ac2ff85}
[data-frame=medium],[data-frame=high]{
  --light:#ffc34e;
  --metal:conic-gradient(#fffdce,#e89930 10%,#fff29b 21%,#bc5d13 35%,#ffe992 50%,#a74b0c 65%,#fff5b8 80%,#ec9e34 92%,#fffdce);
  --band:6%;
  box-shadow:0 0 0 1px #7a410c,0 0 8px #ffbf407a;
}
[data-frame=high]{
  --light:#df9bff;
  --band:8%;
  box-shadow:0 0 0 1px #fff3af,0 0 5px 2px #9a50fe,0 0 15px #d751ffbd;
}
.score-frame i{position:absolute;display:block}
.rim,.glint{
  inset:0;border-radius:50%;padding:var(--band);
  mask:linear-gradient(#000 0 0) content-box,linear-gradient(#000 0 0);
  mask-composite:exclude;
}
.rim{background:var(--metal)}
[data-frame=high] .rim{
  background:radial-gradient(circle closest-side,#7136cd 88%,#f3aeff 92%,transparent 94%),var(--metal);
}
.glint{
  background:conic-gradient(transparent 73%,#fff 85%,transparent 88%);
  animation:frame-spin 6s linear infinite;
}
[data-frame=medium] .glint{animation-duration:4s}
[data-frame=high] .glint{animation-duration:2.8s}
.crest{inset:0}
.wing{
  bottom:0;width:49%;height:34%;
  background:linear-gradient(26deg,#8f420d 10%,#ffe481 33%,#fff6d5 43%,#cb6c13 50%,#ffda58 67%,#ffffdf);
  clip-path:polygon(0 0,46% 53%,74% 72%,100% 81%,100% 100%,41% 89%,20% 67%,40% 71%,8% 42%,29% 50%);
}
.left{left:-1%}
.right{right:-1%;scale:-1 1}
.jewel,.crown:after{
  background:conic-gradient(from 45deg,#0d6a8b,#62fff1,#075577,#d5ffff,#0d6a8b);
  border:1px solid #fff2a0;box-shadow:0 0 0 1px #a35e17,0 0 5px var(--light);
}
.jewel{
  width:14%;aspect-ratio:1;bottom:-5%;left:43%;rotate:45deg;
  animation:gem-pulse 2.4s ease-in-out infinite alternate;
}
[data-frame=high] .wing{height:44%;width:52%}
[data-frame=high] .jewel,.crown:after{
  background:conic-gradient(from 45deg,#6723ac,#edb8ff,#6518cd,#fff,#6723ac);
}
.crown{top:-15%;left:28%;width:44%;height:22%;filter:drop-shadow(0 1px 1px #64206a)}
.crown:before{
  content:"";position:absolute;inset:0;
  background:linear-gradient(125deg,#fffac0 20%,#ffaf28 42%,#fff8b3 62%,#ffb735 80%);
  clip-path:polygon(0 20%,30% 54%,50% 0,70% 54%,100% 20%,88% 100%,50% 88%,12% 100%);
}
.crown:after{content:"";position:absolute;left:39%;top:40%;width:22%;aspect-ratio:1;rotate:45deg}
.orbit{inset:-6%;animation:frame-spin 8s linear infinite reverse}
.orbit i{
  width:16%;aspect-ratio:1;top:42%;left:-8%;background:#fffbe5;
  clip-path:polygon(50% 0,61% 38%,100% 50%,61% 62%,50% 100%,39% 62%,0 50%,39% 38%);
  animation:star-pulse 1.2s ease-in-out infinite alternate;
}
.orbit i+i{left:92%;animation-delay:-.8s}
.equipping{animation:equip-frame .8s ease-out}
.equipping:after{
  content:"";position:absolute;inset:-3%;border:2px solid var(--light);border-radius:50%;
  box-shadow:0 0 12px var(--light);animation:frame-wave .8s ease-out both;
}
@keyframes frame-spin{to{rotate:360deg}}
@keyframes gem-pulse{to{filter:brightness(1.6);scale:1.15}}
@keyframes star-pulse{from{scale:.45;opacity:.45}to{scale:1.12;opacity:1}}
@keyframes equip-frame{
  from{scale:1.48;opacity:0}
  42%{scale:.94;opacity:1;filter:brightness(2)}
  68%{scale:1.08}
  to{scale:1;filter:brightness(1)}
}
@keyframes frame-wave{
  0%,32%{opacity:0;scale:.86}
  45%{opacity:1}
  to{opacity:0;scale:1.55}
}
.no-motion .score-frame i{animation:none}
@media(max-width:760px),(max-aspect-ratio:10/11){
  .other [data-frame=medium] .crest{rotate:180deg}
  .other [data-frame=high] .crest{rotate:-90deg}
}
</style>
