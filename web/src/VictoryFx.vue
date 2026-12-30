<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import type { Tier } from './game'
import './victory.css'

const props = defineProps<{root:HTMLElement;tier:Tier}>()
const canvas = ref<HTMLCanvasElement>()
const tau = Math.PI*2
const level = {low:0,medium:1,high:2,special:3}[props.tier]
const palette = [
  ['#fff5c4','#ffcf69','#fffdf2'],
  ['#ffac3b','#ffe67f','#fffcdd'],
  ['#ff7045','#ffcd62','#fff3ce','#ff90a2'],
  ['#89fff7','#f7c4ff','#fff0a5','#cda7ff']
][level]
let frame = 0
onUnmounted(()=>cancelAnimationFrame(frame))

onMounted(()=>{
  const el = canvas.value!
  const ctx = el.getContext('2d')!
  const {width:w,height:h} = el.getBoundingClientRect()
  const ratio = Math.min(1.75,window.devicePixelRatio,2200/Math.max(w,h))
  el.width = Math.round(w*ratio)
  el.height = Math.round(h*ratio)
  ctx.scale(ratio,ratio)
  const unit = Math.max(.56,Math.min(w/1100,h/760,1.35))
  const draw:((t:number)=>void)[] = []
  const rand = (n:number)=>Math.random()*n

  function star(x:number,y:number,r:number,color:string){
    ctx.fillStyle=color
    ctx.beginPath()
    ctx.moveTo(x,y-r)
    ctx.quadraticCurveTo(x+r*.13,y-r*.12,x+r*.78,y)
    ctx.quadraticCurveTo(x+r*.13,y+r*.12,x,y+r)
    ctx.quadraticCurveTo(x-r*.13,y+r*.12,x-r*.78,y)
    ctx.quadraticCurveTo(x-r*.13,y-r*.12,x,y-r)
    ctx.fill()
  }
  function streak(x:number,y:number,a:number,b:number,color:string,size:number){
    ctx.beginPath()
    ctx.moveTo(x,y)
    ctx.lineTo(a,b)
    ctx.strokeStyle=color
    ctx.lineWidth=size*unit
    ctx.stroke()
  }
  function bloom(x:number,y:number,radius:number,count:number,delay:number,firework=false){
    const colors = firework ? [palette[Math.floor(rand(palette.length))],'#fffcec'] : palette
    const sparks = Array.from({length:count},(_,i)=>{
      const a = tau*(i+rand(.65))/count
      const length = radius*(.48+rand(.64))
      return {dx:Math.cos(a)*length,dy:Math.sin(a)*length,phase:rand(tau),
        size:2+rand(5),color:colors[i%colors.length]}
    })
    draw.push(t=>{
      const dt=t-delay
      if(dt<-.36 || dt>1.48) return
      ctx.globalCompositeOperation='lighter'
      if(dt<0){
        if(!firework) return
        const yp = y+dt*dt*h*3.6
        ctx.globalAlpha=.8
        streak(x,yp,x,yp+42*unit,colors[0],1.5)
        star(x,yp,7*unit,'white')
        return
      }
      const p = Math.min(1,dt/1.48)
      const out = 1-(1-p)**3
      if(dt<.39){
        ctx.globalAlpha=(1-dt/.39)*.6
        ctx.beginPath()
        ctx.arc(x,y,radius*(.12+.8*out),0,tau)
        ctx.strokeStyle=colors[0]
        ctx.lineWidth=2*unit
        ctx.stroke()
      }
      const fall = p*p*radius*(firework?.75:.36)
      for(const s of sparks){
        const sx=x+s.dx*out, sy=y+s.dy*out+fall
        ctx.globalAlpha=(1-p*p)*(.72+.25*Math.cos(s.phase+dt*14))
        const length = (1-p)**2*(firework?.26:.14)
        streak(sx,sy,sx-s.dx*length,sy-s.dy*length-p*9*unit,s.color,1.6)
        star(sx,sy,s.size*unit*(1-p*.62),s.color)
      }
    })
  }

  for(const player of props.root.querySelectorAll('.winner .portrait')){
    const box=player.getBoundingClientRect()
    bloom(box.left+box.width/2,box.top+box.height/2,box.width*1.45,20+level*6,.46)
  }
  const banner=props.root.querySelector('.payout')!.getBoundingClientRect()
  const y=banner.top+banner.height*.5
  for(const x of [banner.left,banner.right]) bloom(x,y,66*unit,12+level*4,.09)

  // Coins arc away from the pot. The two faces vary in width to simulate spin.
  if(level>0){
    const coins=Array.from({length:22+level*7},(_,i)=>({
      offset:rand(.72), range:(i%2?1:-1)*(.09+rand(.37))*w,
      jump:(.17+rand(.72))*h, radius:(4+rand(7))*unit, rotation:rand(tau)
    }))
    draw.push(t=>{
      ctx.globalCompositeOperation='source-over'
      for(const c of coins){
        const p=(t-c.offset)/1.78
        if(p<0 || p>1) continue
        ctx.save()
        ctx.globalAlpha=Math.min(1,p*9,(1-p)*6)
        ctx.translate(w/2+c.range*(1-(1-p)**2),y-c.jump*p*2+(c.jump*2+h*.77)*p*p)
        ctx.rotate(c.rotation+p*10)
        ctx.scale(.16+Math.abs(Math.cos(c.rotation+p*19))*.84,1)
        ctx.fillStyle='#f5a238'
        ctx.strokeStyle='#fff0a8'
        ctx.lineWidth=2*unit
        ctx.beginPath()
        ctx.arc(0,0,c.radius,0,tau)
        ctx.fill()
        ctx.stroke()
        star(0,0,c.radius*.78,'#fff1ac')
        ctx.restore()
      }
    })
  }
  if(level===2){
    for(const sign of [-1,1]){
      bloom(w*(.5+sign*.22),y,150*unit,40,.35)
      bloom(w*(.5+sign*.36),y+h*.2,116*unit,32,.95)
    }
  }
  if(level===3){
    const positions = [[.21,.29],[.79,.26],[.49,.18],[.13,.55],[.86,.58],[.33,.27],[.68,.33],[.5,.22]]
    positions.forEach(([x,y],i)=>bloom(w*x,h*y,(148+rand(83))*unit,58,.38+i*.32,true))
  }
  const start=performance.now()
  ctx.lineCap='round'
  function render(now:number){
    const t=(now-start)/1000
    ctx.clearRect(0,0,w,h)
    if(t>[2,2.6,2.7,4.2][level]) return
    for(const painter of draw) painter(t)
    frame=requestAnimationFrame(render)
  }
  frame=requestAnimationFrame(render)
})
</script>
<template><canvas ref="canvas" class="victory-fx" aria-hidden="true"/></template>
