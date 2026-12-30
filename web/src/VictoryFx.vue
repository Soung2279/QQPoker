<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import type { Tier } from './game'
import './victory.css'

const props = defineProps<{root:HTMLElement;tier:Tier}>()
const emit = defineEmits<{done:[]}>()
const canvas = ref<HTMLCanvasElement>()
const backdrop = ref<HTMLCanvasElement>()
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
  const back = backdrop.value!
  const bg = back.getContext('2d')!
  const density = Math.min(1,ratio)
  back.width = Math.round(w*density)
  back.height = Math.round(h*density)
  bg.scale(density,density)
  const unit = Math.max(.56,Math.min(w/1100,h/760,1.35))
  const draw:((t:number)=>void)[] = []
  const rand = (n:number)=>Math.random()*n

  function star(x:number,y:number,r:number,color:string,pen=ctx){
    pen.fillStyle=color
    pen.beginPath()
    pen.moveTo(x,y-r)
    pen.quadraticCurveTo(x+r*.13,y-r*.12,x+r*.78,y)
    pen.quadraticCurveTo(x+r*.13,y+r*.12,x,y+r)
    pen.quadraticCurveTo(x-r*.13,y+r*.12,x-r*.78,y)
    pen.quadraticCurveTo(x-r*.13,y-r*.12,x,y-r)
    pen.fill()
  }
  function coin(pen:CanvasRenderingContext2D,x:number,y:number,r:number,tilt:number,spin:number){
    pen.save()
    pen.translate(x,y)
    pen.rotate(tilt)
    pen.scale(.16+Math.abs(Math.cos(spin))*.84,1)
    pen.scale(r,r)
    pen.fillStyle='#b7540f'
    pen.beginPath()
    pen.arc(0,.13,1,0,tau)
    pen.fill()
    pen.fillStyle='#ffac26'
    pen.strokeStyle='#fff0a8'
    pen.lineWidth=.16
    pen.beginPath()
    pen.arc(0,0,.92,0,tau)
    pen.fill()
    pen.stroke()
    pen.strokeStyle='#e78312'
    pen.lineWidth=.09
    pen.beginPath()
    pen.arc(0,0,.73,0,tau)
    pen.stroke()
    star(0,0,.68,'#fff5bd',pen)
    pen.restore()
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

  // The back canvas sits before the opaque rail, so these fountains pass behind every seat.
  const duration = [2,2.6,2.7,4.2][level]
  const fountain = Array.from({length:96+level*44},(_,i)=>({
    right:i%2===0, gold:i%5===0, phase:rand(tau), delay:rand(duration-1.6),
    life:1.25+rand(.48), start:.09+rand(.22), drift:.1+rand(.26),
    peak:.43+rand(.46), size:(i%5===0 ? 7+rand(10) : 2+rand(5))*unit,
    color:palette[i%palette.length]
  }))
  const radius = Math.hypot(w,h)*.56
  const glow = bg.createRadialGradient(w/2,h/2,0,w/2,h/2,radius)
  glow.addColorStop(0,palette[0]+'00')
  glow.addColorStop(.62,palette[1]+'80')
  glow.addColorStop(1,palette[0]+'00')
  draw.push(t=>{
    bg.save()
    const fade = Math.min(1,t*6,(duration-t)*2.5)
    bg.globalCompositeOperation='lighter'
    bg.globalAlpha=fade*(.34+.08*level+.13*Math.sin(t*6))
    bg.fillStyle=glow
    bg.fillRect(0,0,w,h)
    bg.translate(w/2,h/2)
    bg.rotate(t*.19)
    bg.beginPath()
    for(let i=0;i<32;i++){
      bg.moveTo(0,0)
      bg.lineTo(radius,-radius*.035)
      bg.lineTo(radius,radius*(i%2?.014:.06))
      bg.rotate(tau/32)
    }
    bg.fillStyle=palette[0]+'42'
    bg.fill()
    bg.restore()
    for(const s of fountain){
      const p=(t-s.delay)/s.life
      if(p<0 || p>=1) continue
      const edge=s.start-s.drift*p+Math.sin(s.phase+p*5)*.032
      const x=w*(s.right ? 1-edge : edge)
      const y=h*(.83+.25*p-4*s.peak*p*(1-p))
      bg.globalAlpha=fade*Math.min(1,p*8,(1-p)*5)
      if(s.gold) coin(bg,x,y,s.size,s.phase+p*4,s.phase+p*14)
      else star(x,y,s.size*(.8+.35*Math.sin(s.phase+p*16)),s.color,bg)
    }
    bg.globalAlpha=1
  })

  for(const player of props.root.querySelectorAll('.winner .portrait')){
    const box=player.getBoundingClientRect()
    bloom(box.left+box.width/2,box.top+box.height/2,box.width*1.45,20+level*6,.46)
  }
  const banner=props.root.querySelector('.payout')!.getBoundingClientRect()
  const y=banner.top+banner.height*.5
  for(const x of [banner.left,banner.right]) bloom(x,y,66*unit,12+level*4,.09)

  const targets = [...props.root.querySelectorAll('.winner:not([data-win="low"]) .portrait')]
  if(level>0 && targets.length){
    const count = 22+level*7
    const coins=Array.from({length:count},(_,i)=>{
      const angle = tau*(i+rand(.8))/count
      const distance = (.14+rand(.21))*Math.min(w,h)
      return {
        target:i%targets.length, offset:rand(.36), flight:.65+rand(.38),
        dx:Math.cos(angle)*distance, dy:Math.sin(angle)*distance,
        radius:(4+rand(7))*unit, rotation:rand(tau)
      }
    })
    draw.push(t=>{
      if(t>1.85) return
      const bounds = el.getBoundingClientRect()
      const centers = targets.map(target=>{
        const box = target.getBoundingClientRect()
        return {x:(box.left+box.width/2-bounds.left)*w/bounds.width,
                y:(box.top+box.height/2-bounds.top)*h/bounds.height}
      })
      ctx.globalCompositeOperation='source-over'
      for(const c of coins){
        const age=t-c.offset
        if(age<0 || age>.46+c.flight) continue
        // Ease out from the pot, then accelerate along an arc into the portrait.
        const scatter = 1-(1-Math.min(1,age/.46))**3
        const p = Math.max(0,(age-.46)/c.flight)
        const pull = p*p
        const target = centers[c.target]
        const x = (w/2+c.dx*scatter)*(1-pull)+target.x*pull
        const cy = (y+c.dy*scatter)*(1-pull)+target.y*pull-64*unit*Math.sin(p*Math.PI)
        ctx.globalAlpha=Math.min(1,age*12,(1-p)*22)
        coin(ctx,x,cy,c.radius,c.rotation+age*7,c.rotation+age*13)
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
  let last=-Infinity
  ctx.lineCap='round'
  function render(now:number){
    const t=(now-start)/1000
    if(t>=duration){
      emit('done')
      return
    }
    frame=requestAnimationFrame(render)
    // Avoid redrawing both full-screen canvases at high display refresh rates.
    if(now-last<1000/60-1) return
    last=now
    ctx.clearRect(0,0,w,h)
    bg.clearRect(0,0,w,h)
    for(const painter of draw) painter(t)
  }
  frame=requestAnimationFrame(render)
})
</script>
<template>
  <canvas ref="backdrop" class="victory-back" aria-hidden="true"/>
  <canvas ref="canvas" class="victory-fx" aria-hidden="true"/>
</template>
