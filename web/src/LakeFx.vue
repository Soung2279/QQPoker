<script setup lang="ts">
// Leave the middle of the sky clear: the rail hides most of it on wide screens.
const lights = Array.from({length:26},(_,i)=>{
  const sky = i%3===0
  const edge = Math.random()*13
  return {
    left:`${sky ? Math.random()*100 : i%2 ? edge : 100-edge}%`,
    top:`${sky ? 10+Math.random()*16 : 30+Math.random()*67}%`,
    width:`${2+Math.random()*3}px`,
    '--x':`${(Math.random()-.5)*90}px`,
    '--y':`${20+Math.random()*44}px`,
    animationDuration:`${5+Math.random()*6}s`,
    animationDelay:`${-Math.random()*11}s`
  }
})
</script>
<template>
  <div class="lake-fx" aria-hidden="true">
    <i v-for="(style,i) in lights" :key="i" :style="style"/>
    <b/><b/>
  </div>
</template>
<style scoped>
.lake-fx{position:fixed;inset:0;pointer-events:none;overflow:hidden}
i,b{position:absolute;border-radius:50%;color:#93faff;background:currentColor;box-shadow:0 0 5px 1px currentColor,0 0 13px currentColor}
i{aspect-ratio:1;animation:drift ease-in-out infinite;
  box-shadow:0 0 5px 1px currentColor,0 0 13px currentColor,
    var(--x) var(--y) 0 -.4px currentColor,var(--x) var(--y) 6px currentColor}
i:nth-child(3n+1){color:#ffe39b}
i:nth-child(5n){color:#d3ffbc}
i:nth-child(even):before,i:nth-child(even):after{content:"";position:absolute;inset:-115% 28%;background:currentColor;border-radius:50%}
i:nth-child(even):after{transform:rotate(90deg)}
@keyframes drift{
  0%{opacity:0;transform:translate(-6px,4vh) scale(.3)}
  32%{opacity:.86;transform:translate(9px,0) scale(1)}
  58%{opacity:.32;transform:translate(-5px,-3vh) scale(.6)}
  73%{opacity:.76}
  100%{opacity:0;transform:translate(8px,-10vh) scale(.4)}
}
b{top:8%;left:86%;width:4px;height:4px;animation:meteor 12s linear infinite}
b:last-child{left:45%;animation-delay:-6s}
b:before{content:"";position:absolute;top:1px;width:clamp(72px,11vw,160px);height:2px;
  transform-origin:left;transform:rotate(-31deg);background:linear-gradient(90deg,#edffff,#7be3ff8a,transparent)}
@keyframes meteor{
  0%,9%,100%{opacity:0}
  2%,5%{opacity:1}
  9%,100%{transform:translate(-34vmin,20.4vmin)}
}
@media(max-width:760px){i:nth-child(3n+2){display:none}}
</style>
