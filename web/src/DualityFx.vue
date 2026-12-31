<script setup lang="ts">
import { onMounted, onUnmounted, ref, shallowRef } from 'vue'
import Card from './Card.vue'
import GiftIcon from './GiftIcon.vue'

const props = defineProps<{root:HTMLElement; board:string[]; paidIds:number[]}>()
const emit = defineEmits<{done:[]}>()
const rain = ref<HTMLCanvasElement>()
const burst = ref<HTMLCanvasElement>()
const tau = 2*Math.PI
const rand = (max:number)=>Math.random()*max
const center = (el:Element)=>{
  const box = el.getBoundingClientRect()
  return {x:box.x+box.width/2,y:box.y+box.height/2}
}
const flights = shallowRef<ReturnType<typeof layout>>([])
const travel = .84
const scatter = .89
const delay = (i:number)=>.48 + i*.53
const payoutAt = delay(props.board.length-1)+.3
const duration = payoutAt+travel+scatter
const colors = props.board.map(code=>/[hd]$/.test(code))
const redCount = colors.filter(Boolean).length
const blackCount = colors.length-redCount

function layout(){
  const table = center(props.root)
  const cards = props.root.querySelectorAll('.community .slot')
  const winners = props.paidIds.flatMap(id=>{
    const el = props.root.querySelector(`[data-player="${id}"] .portrait`)
    return el ? [{...center(el),id}] : []
  })
  return props.board.map((code,i)=>{
    const from = center(cards[i])
    const red = colors[i]
    // Count every card, then launch just one award per qualifying color.
    const pays = i===colors.lastIndexOf(red) && (red ? redCount>=blackCount : blackCount>=redCount)
    const targets = !pays ? [] : red ? [{...table,id:0}] : winners
    return {
      code, red, targets,
      style:{left:`${from.x}px`,top:`${from.y}px`,'--delay':`${delay(i)}s`,'--payout':`${payoutAt}s`,'--travel':`${travel}s`}
    }
  })
}

// Vary reach and spin once, then reuse a small coin sprite for every burst.
const sparks = (count:number)=>Array.from({length:count},(_,i)=>{
  const angle = tau*(i+rand(.8))/count
  const reach = .38+rand(.66)
  return {dx:Math.cos(angle)*reach,dy:Math.sin(angle)*reach,spin:rand(tau),size:.045+rand(.057)}
})
const showers = colors.map(red=>sparks(red ? 36 : Math.max(9,Math.ceil(32/Math.max(1,props.paidIds.length)))))
let frame = 0
let resize:ResizeObserver
onMounted(()=>{
  const sky = rain.value!, front = burst.value!
  const bg = sky.getContext('2d')!, fx = front.getContext('2d')!
  if(!bg || !fx) return emit('done')
  const sprite = document.createElement('canvas')
  sprite.width = sprite.height = 40
  const pen = sprite.getContext('2d')!
  pen.fillStyle = '#ad520e'
  pen.beginPath(); pen.arc(20,22,18,0,tau); pen.fill()
  const gold = pen.createLinearGradient(5,3,34,37)
  gold.addColorStop(0,'#fff4ae')
  gold.addColorStop(.42,'#ffc125')
  gold.addColorStop(1,'#ef7600')
  pen.fillStyle = gold
  pen.strokeStyle = '#ffed99'
  pen.lineWidth = 3
  pen.beginPath(); pen.arc(20,18,16.5,0,tau); pen.fill(); pen.stroke()
  pen.strokeStyle = '#da740f'
  pen.lineWidth = 2
  pen.beginPath(); pen.arc(20,18,13,0,tau); pen.stroke()
  pen.fillStyle = '#fff6bf'
  pen.fill(new Path2D('M20 6Q22 17 31 18Q22 20 20 30Q18 20 9 18Q18 17 20 6'))
  function coin(ctx:CanvasRenderingContext2D,x:number,y:number,r:number,spin:number){
    const half = r*(.2+.8*Math.abs(Math.cos(spin)))
    ctx.drawImage(sprite,x-half,y-r,2*half,2*r)
  }

  let width:number,height:number,unit:number
  function measure(){
    width=front.clientWidth
    height=front.clientHeight
    unit=Math.min(170,Math.max(78,Math.min(width,height)*.21))
    const density=Math.min(1.3,devicePixelRatio,1800/Math.max(width,height))
    for(const layer of [front,sky]){
      layer.width=Math.round(width*density)
      layer.height=Math.round(height*density)
      layer.getContext('2d')!.scale(density,density)
    }
    flights.value=layout()
  }
  measure()
  resize=new ResizeObserver(measure)
  resize.observe(front)
  resize.observe(props.root)
  const drops = Array.from({length:Math.max(46,Math.min(120,Math.round(front.clientWidth/12)))},()=>({
    x:rand(1),phase:rand(1),speed:.33+rand(.44),size:.045+rand(.076)
  }))
  const start=performance.now()
  let last=-Infinity
  function render(now:number){
    const t=(now-start)/1000
    if(t>=duration) return emit('done')
    frame=requestAnimationFrame(render)
    if(now-last<1000/60-1) return
    last=now
    bg.clearRect(0,0,width,height)
    fx.clearRect(0,0,width,height)
    bg.globalAlpha=Math.min(.93,t*3,(duration-t)*2.8)
    for(const d of drops){
      const p=(d.phase+t*d.speed)%1
      coin(bg,width*d.x+unit*.11*Math.sin(9*p),p*(height+40)-20,d.size*unit,10*t+d.phase*13)
    }
    for(const [i,flight] of flights.value.entries()){
      const p=(t-payoutAt-travel)/scatter
      if(p<0 || p>=1) continue
      const out=1-(1-p)**3
      fx.globalAlpha=Math.min(1,(1-p)*2.3)
      for(const target of flight.targets){
        for(const s of showers[i]){
          coin(fx,target.x+unit*s.dx*out,target.y+unit*(s.dy*out+p*p*.64),
            unit*s.size*(1-.31*p),s.spin+11*p)
        }
      }
    }
  }
  frame=requestAnimationFrame(render)
})
onUnmounted(()=>{
  resize?.disconnect()
  cancelAnimationFrame(frame)
})
</script>

<template>
  <canvas ref="rain" class="dual-rain" aria-hidden="true"/>
  <div class="duality-fx" aria-hidden="true">
    <div v-for="(flight,i) in flights" :key="i" class="dual-source" :class="flight.red?'ruby':'sapphire'" :style="flight.style">
      <div v-for="target in flight.targets" :key="target.id" class="dual-flight" :data-recipient="target.id || undefined"
        :style="{'--dx':`calc(${target.x}px - ${flight.style.left})`,'--dy':`calc(${target.y}px - ${flight.style.top})`}">
        <GiftIcon v-if="flight.red" item="tip"/>
        <Card v-else :code="flight.code"/>
      </div>
    </div>
    <canvas ref="burst" class="dual-burst"/>
  </div>
</template>

<style scoped>
canvas,.duality-fx{position:fixed;inset:0;width:100%;height:100%;pointer-events:none}
.duality-fx{overflow:hidden;z-index:4}
.dual-source{position:absolute;--glow:#18a9ff;--shine:#a4efff}
.ruby{--glow:#ff1a3c;--shine:#ffad7a}
.dual-source:before{content:'';position:absolute;top:0;left:0;translate:-50% -50%;width:calc(var(--card)*2.6);
  aspect-ratio:1;border-radius:50%;background:radial-gradient(closest-side,#fff 4%,var(--shine) 20%,var(--glow) 48%,transparent),
    repeating-conic-gradient(#fff9 0 4deg,transparent 4deg 20deg);
  mask:radial-gradient(closest-side,#000 45%,transparent);animation:flash .52s calc(var(--delay) - .22s) both}
.dual-flight{position:absolute;translate:-50% -50%;animation:launch var(--travel) var(--payout) both;
  filter:drop-shadow(0 0 7px var(--glow))}
.gift-icon{display:block;width:calc(var(--card)*1.28);height:auto;filter:none}
@keyframes flash{
  0%{opacity:0;transform:scale(.12)}
  36%{opacity:1}
  100%{opacity:0;transform:scale(1.35) rotate(18deg)}
}
@keyframes launch{
  0%{opacity:0;transform:scale(.65)}
  16%{opacity:1;transform:translateY(-20%) scale(1.1);animation-timing-function:ease-out}
  54%{transform:translate(calc(var(--dx)*.5),calc(var(--dy)*.5 - min(16vw,100px))) rotate(-16deg);animation-timing-function:ease-in}
  95%{opacity:1}
  100%{opacity:0;transform:translate(var(--dx),var(--dy)) rotate(16deg) scale(.7)}
}
</style>
