<script setup lang="ts">
import { onUnmounted, shallowRef, watch } from 'vue'
import { motion, reaction, type Gift } from './game'
import GiftIcon from './GiftIcon.vue'

interface Throw {
  id:number; item:Gift; still:boolean; style:Record<string,string>
}
const props = defineProps<{root?:HTMLElement}>()
const throws = shallowRef<Throw[]>([])
const timers = new Set<number>()
let nextId = 0
const portrait = (id:number) => props.root?.querySelector(`[data-player="${id}"] .portrait`)?.getBoundingClientRect()

watch(reaction, event=>{
  if(!event || document.hidden) return
  const start = portrait(event.sender), end = portrait(event.target)
  if(!start || !end) return
  const x = end.left+end.width/2, y = end.top+end.height/2
  const dx = start.left+start.width/2-x, dy = start.top+start.height/2-y
  const height = Math.min(158, Math.hypot(dx,dy)*.32+40, y+dy*.5-34)
  const id = nextId++
  const style = {
    left:x+'px',top:y+'px','--size':Math.max(40,end.width*.9)+'px',
    '--dx':dx+'px','--dy':dy+'px','--mx':dx*.5+Math.sign(dy)*Math.min(64,Math.abs(dy)*.18)+'px',
    '--my':dy*.5-height+'px','--spin':(dx<0?1:-1)*390+'deg'
  }
  throws.value = [...throws.value,{id,style,item:event.item,still:!motion.value}]
  const timer = window.setTimeout(()=>{
    throws.value = throws.value.filter(f=>f.id!==id)
    timers.delete(timer)
  },motion.value ? 2300 : 950)
  timers.add(timer)
},{flush:'sync'})
onUnmounted(()=>timers.forEach(t=>clearTimeout(t)))
</script>
<template>
  <div class="reactions" aria-hidden="true">
    <div v-for="gift in throws" :key="gift.id" class="impact" :class="[gift.item,{still:gift.still||!motion}]" :style="gift.style">
      <div class="projectile"><GiftIcon :item="gift.item"/></div>
      <div class="burst">
        <div class="wave"/>
        <svg v-if="gift.item!=='flower'" class="splat" viewBox="0 0 100 100">
          <path fill="currentColor" d="M37 31Q38 38 25 29C6 15 3 36 18 36Q36 40 20 48C9 53 11 64 26 59Q34 56 29 71C22 87 35 91 39 72Q49 62 57 77C63 89 76 81 68 69Q63 55 82 61C92 65 97 50 80 50Q64 48 83 34C93 22 78 20 69 32Q59 40 61 21C63 4 49 10 50 20Q49 33 40 21C30 9 21 23 37 31"/>
          <circle cx="49" cy="47" r="19" fill="var(--core)"/>
          <path d="M36 44Q39 35 48 35" fill="none" stroke="#ffffe2a6" stroke-width="4" stroke-linecap="round"/>
        </svg>
        <i v-for="n in 18" :key="n" class="fragment" :style="{'--angle':`${n*137.5}deg`,'--reach':`${.74+(n%7)*.16}em`,'--speed':`${.56+(n%5)*.08}s`}">
          <b/>
        </i>
      </div>
    </div>
  </div>
</template>
<style scoped>
.reactions{position:fixed;inset:0;z-index:8;pointer-events:none;overflow:hidden}
.impact{position:absolute;font-size:var(--size);width:0;height:0;--flight:.59s;--tone:#ff6192;--core:#ffcfdf;--light:#fff0b8}
.tomato,.egg{font-size:calc(var(--size) * 1.35)}
.tomato{--tone:#ef3128;--core:#ff592f;--light:#ffb138}
.egg{--tone:#fff6da;--core:#ffbe17;--light:#ffdda4}
.projectile,.burst,.wave,.splat,.fragment,.fragment b{position:absolute}
.projectile,.burst{top:-.5em;left:-.5em;width:1em;height:1em}
.projectile{animation:lob var(--flight) both}
.projectile svg{display:block;width:100%;height:100%;filter:drop-shadow(0 .08em .05em #01082077)}
@keyframes lob{
  0%{transform:translate(var(--dx),var(--dy)) rotate(var(--spin)) scale(.32);animation-timing-function:ease-out}
  49%{transform:translate(var(--mx),var(--my)) rotate(calc(var(--spin)*.45)) scale(1.28);animation-timing-function:ease-in}
  95%{opacity:1}
  100%{transform:translate(0,0) rotate(0) scale(.93);opacity:0}
}
.burst{animation:reveal .01s var(--flight) both}
@keyframes reveal{from{opacity:0}to{opacity:1}}
.wave,.splat,.fragment{inset:0}
.wave{border-radius:50%;border:.045em solid var(--light);box-shadow:0 0 .23em var(--tone);animation:ripple .43s var(--flight) ease-out both}
@keyframes ripple{from{transform:scale(.56)}to{opacity:0;transform:scale(2.05)}}
.splat{color:var(--tone);filter:drop-shadow(0 3px 2px #0814254d);animation:splash .88s var(--flight) both}
@keyframes splash{0%{transform:scale(.08)}19%{transform:scale(1.65)}40%,64%{transform:scale(1.3);opacity:.97}100%{transform:translateY(.16em) scale(1.18);opacity:0}}
.fragment{transform:rotate(var(--angle))}
.fragment b{left:45%;top:42%;width:10%;height:16%;border-radius:60%;background:var(--tone);
  animation:scatter var(--speed) var(--flight) cubic-bezier(.12,.65,.3,1) both}
.fragment:nth-child(3n) b{background:var(--core)}
.fragment:nth-child(4n) b{background:var(--light);height:11%}
.egg .fragment:nth-child(3n+1) b{border-radius:1px;clip-path:polygon(10% 0,100% 35%,60% 100%,0 64%)}
@keyframes scatter{from{transform:scale(.4)}52%{opacity:1}to{transform:translateY(calc(-1 * var(--reach))) scale(.4);opacity:0}}
.flower .fragment b{border-radius:90% 15% 95% 20%;width:17%;height:25%;box-shadow:inset -.04em -.02em .05em #ec397842;
  animation-name:petals;animation-duration:calc(var(--speed) + .48s)}
@keyframes petals{0%{transform:scale(.3)}55%{opacity:1}100%{transform:translateY(calc(-1.3 * var(--reach))) rotate(330deg) scale(.5);opacity:0}}
.still .burst{display:none}
.still .projectile{animation:none!important;opacity:1;transform:translate(30%,-35%) scale(.8)}
</style>
