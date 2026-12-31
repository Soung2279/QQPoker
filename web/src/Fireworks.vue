<script setup lang="ts">
// Keep the blooms around the rail; the centre is hidden by the felt.
const sky = [
  [11,24,'#ffd98e'],[92,53,'#88fdff'],[78,19,'#ff97d6'],[6,67,'#b5c1ff'],
  [56,13,'#ffebbc'],[90,78,'#ff9ee6'],[4,39,'#96ffea'],[95,29,'#c9acff']
]
// Each colour shares a single path. Separate M commands restart the dash pattern.
function ray(i:number) {
  const angle = i*Math.PI/20
  const r = i%2 ? 57+i%5*4 : 95-i%3*6
  const x = Math.cos(angle)*r, y = Math.sin(angle)*r
  return `M${x} ${y}Q${x*.75} ${y*.75-9} ${x*.44} ${y*.44-9}`
}
const outer = Array.from({length:20},(_,i)=>ray(i*2)).join('')
const inner = Array.from({length:20},(_,i)=>ray(i*2+1)).join('')
</script>
<template>
  <div class="fireworks" aria-hidden="true">
    <span v-for="([x,y,color],i) in sky" :key="i"
      :style="{left:`${x}%`,top:`${y}%`,color:String(color),'--lag':`${i*.59}s`}">
      <svg viewBox="-100 -100 200 200" fill="none" stroke="currentColor" stroke-linecap="round">
        <path :d="outer"/>
        <path :d="inner"/>
      </svg>
    </span>
  </div>
</template>
<style scoped>
.fireworks{position:fixed;inset:0;pointer-events:none;overflow:hidden}
span{position:absolute;width:clamp(120px,31vmin,340px);aspect-ratio:1;translate:-50% -50%}
span:nth-child(3n){width:clamp(96px,24vmin,245px)}
span:before{content:'';position:absolute;top:50%;left:50%;width:2px;height:15%;border-radius:50%;
  background:linear-gradient(white,currentColor,transparent);animation:launch 4.72s var(--lag) linear infinite both}
svg{width:100%;height:100%;stroke-width:2.3;stroke-dasharray:1 4 .35 5 8 90;
  background:radial-gradient(closest-side,currentColor,transparent 80%);
  animation:bloom 4.72s var(--lag) infinite both}
path:last-child{stroke:white;stroke-width:1.65;stroke-dasharray:1.4 5 2 7 .8 90}
@keyframes launch{
  0%,8%,100%{opacity:0}
  0%{translate:0 19vh}
  6%{opacity:1}
  8%{translate:0 0}
}
@keyframes bloom{
  0%,7%,44%,100%{opacity:0}
  7%{transform:scale(.02);animation-timing-function:ease-out}
  11%{opacity:1}
  24%{opacity:.82;transform:translateY(2%) scale(.88);animation-timing-function:ease-in}
  44%,100%{transform:translateY(26%) scale(1.08)}
}
</style>
