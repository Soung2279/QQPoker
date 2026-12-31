<script setup lang="ts">
import { onUnmounted, shallowRef, watch } from 'vue'
import { fmt, motion, reaction, stickers, type Gift, type Sticker } from './game'
import GiftIcon from './GiftIcon.vue'
import StickerIcon from './StickerIcon.vue'

interface Throw {
  id:number; target:number; item:Gift|Sticker; amount?:number; still:boolean; style:Record<string,string>
  snow:boolean
  fragments:Record<string,string>[]
}
const isSticker = (item:Gift|Sticker):item is Sticker=>item in stickers
const props = defineProps<{root?:HTMLElement}>()
const throws = shallowRef<Throw[]>([])
const timers = new Set<number>()
let nextId = 0
const portrait = (id:number) => props.root?.querySelector(`[data-player="${id}"] .portrait`)?.getBoundingClientRect()
const counts = {flower:38,tomato:46,egg:30,tip:18}
function fragments(item:Gift|Sticker){
  if(!motion.value || isSticker(item)) return []
  // Keep individual throws detailed; share the particle budget during a burst.
  const used = throws.value.reduce((sum,gift)=>sum+gift.fragments.length,0)
  const count = item==='tip' ? counts.tip : Math.min(counts[item],Math.max(6,88-used))
  // Sample once per throw so simultaneous reactions don't move earlier particles.
  return Array.from({length:count},(_,n)=>{
    const angle = n*2.4+Math.random()*.35
    const reach = (.78+Math.random()*1.32)*(item==='flower'?1.35:1)
    return {
      '--angle':`${angle}rad`, '--reach':`${reach}em`,
      '--x':`${Math.sin(angle)*reach}em`, '--y':`${-Math.cos(angle)*reach}em`,
      '--speed':`${.56+n%5*.08}s`, '--lag':`${n%4*.035}s`,
      '--turn':`${(n%2?1:-1)*(150+n%5*55)}deg`
    }
  })
}

watch(reaction, event=>{
  if(!event || document.hidden) return
  const start = portrait(event.sender), end = portrait(event.target)
  if(!start || !end) return
  const sticker = isSticker(event.item)
  // Snow throws keep the light effect after the reward cap (reward=0).
  // A delayed event can arrive after the table has already settled.
  const snow = event.reward!=null && !sticker && event.item!=='tip'
  const size = sticker ? Math.min(112,Math.max(66,end.width*1.45)) : Math.max(40,end.width*.9)
  const center = end.left+end.width/2
  const x = sticker ? Math.max(size/2+3,Math.min(innerWidth-size/2-3,center)) : center
  const y = end.top+end.height/2
  const dx = start.left+start.width/2-x, dy = start.top+start.height/2-y
  const arena = props.root?.closest('.arena')?.getBoundingClientRect()
  const top = Math.max(arena?.top??0,document.querySelector('header .info')?.getBoundingClientRect().bottom??0)
  const height = Math.min(158, Math.hypot(dx,dy)*.32+40, y+dy*.5-top-size*.8)
  const id = nextId++
  const spin = event.item==='tip' ? 28 : snow ? 115 : 390
  const style = {
    left:x+'px',top:y+'px','--size':size+'px',
    '--ceiling':`${top-y}px`,'--floor':`${y-(arena?.bottom??innerHeight)}px`,
    '--dx':dx+'px','--dy':dy+'px','--mx':dx*.5+Math.sign(dy)*Math.min(64,Math.abs(dy)*.18)+'px',
    '--my':dy*.5-height+'px','--spin':(dx<0?1:-1)*spin+'deg'
  }
  if(sticker || event.item==='tip') throws.value = throws.value.filter(f=>f.target!==event.target || !isSticker(f.item))
  throws.value = [...throws.value,{id,style,item:event.item,target:event.target,amount:event.amount,
    still:!motion.value,snow,fragments:snow ? [] : fragments(event.item)}]
  const timer = window.setTimeout(()=>{
    throws.value = throws.value.filter(f=>f.id!==id)
    timers.delete(timer)
  },sticker ? 2600 : event.item==='tip' ? 2300 : !motion.value ? 950 : snow ? 650 : event.item==='flower' ? 2300 : 1750)
  timers.add(timer)
},{flush:'sync'})
onUnmounted(()=>timers.forEach(t=>clearTimeout(t)))
</script>
<template>
  <div class="reactions" aria-hidden="true">
    <div v-for="gift in throws" :key="gift.id" v-memo="[gift,motion]" class="impact" :class="[gift.item,{still:gift.still||!motion,snow:gift.snow}]" :style="gift.style">
      <StickerIcon v-if="isSticker(gift.item)" :item="gift.item"/>
      <template v-else>
        <template v-if="!gift.still && motion && !gift.snow && gift.item!=='tip'">
          <i v-for="n in gift.fragments.length>12?6:2" :key="n" class="trail" :style="{'--n':n}"/>
        </template>
        <div class="projectile"><GiftIcon :item="gift.item"/></div>
        <strong v-if="gift.amount" class="tip-value">+{{fmt(gift.amount)}}</strong>
        <div v-if="!gift.still && motion && !gift.snow" class="burst">
          <div class="wave"/>
          <svg v-if="gift.item==='egg'||gift.item==='tomato'" class="splat" viewBox="0 0 100 100">
            <path fill="currentColor" d="M37 31Q38 38 25 29C6 15 3 36 18 36Q36 40 20 48C9 53 11 64 26 59Q34 56 29 71C22 87 35 91 39 72Q49 62 57 77C63 89 76 81 68 69Q63 55 82 61C92 65 97 50 80 50Q64 48 83 34C93 22 78 20 69 32Q59 40 61 21C63 4 49 10 50 20Q49 33 40 21C30 9 21 23 37 31"/>
            <g v-if="gift.item==='egg'">
              <ellipse cx="49" cy="50" rx="19" ry="17" fill="#ee8b13"/>
              <ellipse cx="49" cy="47" rx="18" ry="17" fill="#ffc326"/>
              <ellipse cx="44" cy="42" rx="11" ry="9" fill="#ffda43"/>
            </g>
            <g v-else>
              <circle cx="49" cy="47" r="19" fill="var(--core)"/>
              <path d="M39 55l3 3m15-17 2-1m-5 15-1 3" stroke="#ffda76" stroke-width="3" stroke-linecap="round"/>
            </g>
            <path d="M36 44Q39 35 48 35" fill="none" stroke="#ffffe2a6" stroke-width="4" stroke-linecap="round"/>
          </svg>
          <i v-for="(style,n) in gift.fragments" :key="n" class="fragment" :style="style">
            <b/>
          </i>
        </div>
      </template>
    </div>
  </div>
</template>
<style scoped>
.reactions{position:fixed;inset:0;z-index:8;pointer-events:none;overflow:hidden}
.impact{position:absolute;font-size:var(--size);width:0;height:0;--flight:.59s;--tone:#ff6192;--core:#ffcfdf;--light:#fff0b8}
.impact .sticker{position:absolute;width:var(--size);transform:translate(-50%,-64%);font-size:calc(var(--size)*.245)}
.tip{--tone:#ff9922;--light:#fff4ac;font-size:max(68px,var(--size))}
.tip-value{position:absolute;left:0;top:0;transform:translate(-50%,-120%);color:#fff2a9;z-index:1;
  font-size:clamp(17px,2vw,28px);line-height:1.1;text-shadow:0 2px 3px #781718;background:#c0252f;
  border:2px solid #ffd16a;border-radius:20px;padding:3px 8px;white-space:nowrap}
.tip:not(.still) .tip-value{animation:tip-rise 1.65s var(--flight) both}
@keyframes tip-rise{0%{scale:.6;opacity:0}18%,80%{scale:1;opacity:1}100%{translate:0 -20px;opacity:0}}
.tip .burst .fragment b{left:37%;top:37%;width:26%;height:26%;border:2px solid #fff1a2;border-radius:50%;
  background:radial-gradient(circle at 35% 30%,#fff7a4,#ffc124 48%,#e37702 72%);box-shadow:inset 0 0 0 2px #ed9507,0 2px 0 #a44004,0 0 6px #ffe56e;
  animation-name:coins;animation-duration:calc(var(--speed) + .48s)}
@keyframes coins{from{transform:scale(.3)}60%{opacity:1}to{transform:translateY(calc(-1.6 * var(--reach))) rotateY(520deg);opacity:0}}
.tomato,.egg{font-size:calc(var(--size) * 1.35)}
.tomato{--tone:#ee2623;--core:#ff592f;--light:#ff9d38}
.egg{--tone:#fff6da;--core:#ffbe17;--light:#ffdda4}
.trail{position:absolute;inset:-.075em;width:.15em;height:.15em;background:var(--light);
  box-shadow:0 0 .13em .04em var(--tone);border-radius:50%;animation:lob var(--flight) calc(var(--n)*.022s) both}
.trail:nth-child(odd){background:var(--tone);width:.11em;height:.11em}
.flower .trail{border-radius:90% 12%;background:var(--tone)}
.projectile,.burst,.wave,.splat,.fragment,.fragment b{position:absolute}
.projectile,.burst{top:-.5em;left:-.5em;width:1em;height:1em}
.projectile{animation:lob var(--flight) both}
.projectile svg{display:block;width:100%;height:100%;filter:drop-shadow(0 .08em .05em #01082077)}
/* At a half-second cooldown keep just the icon and one short, unfiltered ring. */
.snow:not(.still){--flight:.38s;font-size:clamp(32px,calc(var(--size)*.8),48px)}
.snow:not(.still) .projectile svg{filter:none}
.snow:not(.still):after{content:'';position:absolute;inset:-.5em;
  border-radius:50%;border:2px solid var(--tone);animation:snow-hit .23s var(--flight) ease-out both}
@keyframes snow-hit{
  from{opacity:0;transform:scale(.42)}
  22%{opacity:.86}
  to{opacity:0;transform:scale(1.25)}
}
@keyframes lob{
  0%{transform:translate(var(--dx),var(--dy)) rotate(var(--spin)) scale(.32);animation-timing-function:ease-out}
  49%{transform:translate(var(--mx),var(--my)) rotate(calc(var(--spin)*.45)) scale(1.28);animation-timing-function:ease-in}
  95%{opacity:1}
  100%{transform:translate(0,0) rotate(0) scale(.93);opacity:0}
}
.burst{animation:reveal .01s var(--flight) both}
.impact:not(.tip) .burst{clip-path:inset(calc(var(--ceiling) + .5em) -100vw calc(var(--floor) + .5em))}
@keyframes reveal{from{opacity:0}to{opacity:1}}
.wave,.splat,.fragment{inset:0}
.wave{border-radius:50%;border:.045em solid var(--light);box-shadow:0 0 .23em var(--tone);animation:ripple .43s var(--flight) ease-out both}
@keyframes ripple{from{transform:scale(.56)}to{opacity:0;transform:scale(2.05)}}
.splat{color:var(--tone);filter:drop-shadow(0 3px 2px #0814254d);animation:splash .88s var(--flight) both}
.egg .splat{width:145%;height:145%;inset:-22.5%;animation-duration:1.08s}
@keyframes splash{0%{transform:scale(.08)}17%{transform:scale(1.76,1.56)}38%,60%{transform:scale(1.4);opacity:.97}100%{transform:translateY(.32em) scale(1.18,1.42);opacity:0}}
.tip .fragment{transform:rotate(var(--angle))}
.fragment b{left:45%;top:42%;width:10%;height:16%;border-radius:60%;background:var(--tone);
  animation:scatter var(--speed) var(--flight) cubic-bezier(.12,.65,.3,1) both}
.impact:not(.tip) .fragment b{animation-delay:calc(var(--flight) + var(--lag))}
.fragment:nth-child(3n) b{background:var(--core)}
.fragment:nth-child(4n) b{background:var(--light);height:11%}
.tomato .fragment b{border-radius:50% 50% 45% 45% / 32% 32% 76% 76%;
  box-shadow:inset .02em .025em .01em #fff9d480,0 .02em .025em #88152075}
.tomato .fragment:nth-child(odd) b{width:7%;height:22%;background:#ff3924}
.tomato .fragment:nth-child(3n) b:after{content:"";position:absolute;top:125%;left:30%;
  background:#ff633c;width:65%;height:40%;border-radius:50%}
.egg .fragment:nth-child(3n+1) b{width:19%;height:23%;border-radius:40%;background:linear-gradient(140deg,#fff7dd 56%,#d49659);
  clip-path:polygon(0 0,33% 24%,51% 2%,70% 32%,100% 9%,85% 87%,38% 100%,7% 68%)}
@keyframes scatter{
  0%{transform:rotate(var(--angle)) scale(.2);opacity:0}
  18%{opacity:1}
  58%{transform:translate(var(--x),var(--y)) rotate(var(--angle));opacity:1;animation-timing-function:ease-in}
  100%{transform:translate(calc(var(--x)*1.18),calc(var(--y) + .86em)) rotate(calc(var(--angle) + 1rad)) scale(.52);opacity:0}
}
.flower .fragment b{left:41%;top:38%;border-radius:90% 15% 95% 20%;width:18%;height:26%;
  box-shadow:inset .025em .03em .04em #fff9eeaa,inset -.04em -.02em .05em #ac164756;
  animation-name:petals;animation-duration:calc(var(--speed) + .65s)}
.flower .fragment:nth-child(4n) b{background:#ff387a;width:14%;height:20%}
@keyframes petals{
  0%{transform:scale(.1);opacity:0}
  12%{opacity:1}
  38%{transform:translate(var(--x),var(--y)) rotate(var(--turn));animation-timing-function:ease-in-out}
  66%{transform:translate(calc(var(--x)*1.14),calc(var(--y) + .55em)) rotate(calc(var(--turn)*1.6)) rotateY(76deg);opacity:1}
  100%{transform:translate(var(--x),calc(var(--y) + 1.7em)) rotate(calc(var(--turn)*2)) rotateY(185deg);opacity:0}
}
.still .projectile{animation:none!important;opacity:1;transform:translate(30%,-35%) scale(.8)}
</style>
