<script setup lang="ts">
const props = defineProps<{coins:boolean}>()
// Sample the paths once. A balance update should not restart the shower.
const particles = Array.from({length:props.coins ? 22 : 0},(_,i)=>({
  '--x':`${(i%2?1:-1)*(1+Math.random()*6)}em`,
  '--rise':`${-2-Math.random()*6}em`,
  '--tilt':`${Math.random()*90-45}deg`,
  animationDelay:`${Math.random()*.21}s`,
  animationDuration:`${.72+Math.random()*.46}s`
}))
</script>
<template>
  <span class="hex-burst" aria-hidden="true">
    <i v-for="(path,i) in particles" :key="i" class="coin" :style="path"/>
  </span>
</template>
<style scoped>
.hex-burst{position:absolute;inset:0;z-index:2;pointer-events:none}
.hex-burst:before,.hex-burst:after{content:'';position:absolute;inset:-3.1em -1em;border-radius:50%;
  background:repeating-conic-gradient(#fff8 0 2deg,transparent 4deg 20deg),conic-gradient(#ffd871,#ff83de,#7357ff,#81eeff,#ffd871);
  mask:radial-gradient(#000 15%,transparent 70%);animation:flare .82s ease-out both}
.hex-burst:after{background:white;inset:-1.1em -3.4em;animation-duration:.55s}
.coin{position:absolute;left:45%;top:15%;width:1.08em;aspect-ratio:1;border-radius:50%;border:1px solid #fff5b7;
  background:radial-gradient(ellipse at 36% 28%,#fff9c3 8%,#ffbe15 48%,#fc8d08 80%);
  box-shadow:inset 0 0 0 .11em #e7921a,0 .1em #b15c0a,0 0 .36em #ffe47f;animation:shower ease-out both}
@keyframes flare{from{opacity:1;scale:.15}to{opacity:0;scale:1.65}}
@keyframes shower{
  from{opacity:0;transform:scale(.25)}
  12%,65%{opacity:1}
  48%{transform:translate(calc(var(--x)*.68),var(--rise)) rotate(var(--tilt)) rotateY(245deg);animation-timing-function:ease-in}
  to{opacity:0;transform:translate(var(--x),2em) rotate(var(--tilt)) rotateY(550deg) scale(.66)}
}
</style>
