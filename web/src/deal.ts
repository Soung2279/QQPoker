import { gsap } from 'gsap'

/** The back faces the player during flight. Only server-visible cards have a front. */
function turn(el:HTMLElement, delay:number, height:number, direction:number) {
  const flip = el.querySelector('.turn-card')!
  gsap.timeline({delay})
    .fromTo(flip,{rotationY:180*direction, y:0, scale:1, rotationZ:0},
      {rotationY:90*direction, y:-height, scale:1.13, rotationZ:direction*4, duration:.18, ease:'power2.in'},0)
    .to(flip,{rotationY:0, rotationZ:0, y:0, scale:1, duration:.31, ease:'back.out(1.55)', clearProps:'transform'})
    .fromTo(el.querySelector('.gleam'),{opacity:0,backgroundPosition:'100% 50%'},
      {opacity:.94, backgroundPosition:'0% 50%', duration:.4, ease:'sine.out'},.21)
    .set(el.querySelector('.gleam'),{opacity:0},.62)
}

export function deal(root:HTMLElement) {
  const rect = root.getBoundingClientRect()
  const hands = [...root.querySelectorAll<HTMLElement>('.pocket')]
  hands.forEach((pair,i) => {
    pair.querySelectorAll<HTMLElement>('.deal-card').forEach((el,j)=>{
      const card = el.getBoundingClientRect()
      const delay = (i+j*hands.length)*.042
      gsap.fromTo(el,{x:rect.x+rect.width*.5-card.x-card.width/2,
        y:rect.y+rect.height*.45-card.y-card.height/2,opacity:0,scale:.36,rotation:-124},
        {x:0,y:0,scale:1,rotation:0,opacity:1,duration:.35,ease:'power3.out',delay,clearProps:'transform,opacity'})
      if(!el.classList.contains('concealed')) turn(el,.35+hands.length*.042+j*.13,16,j?1:-1)
    })
  })
}

export function boardCards(root:HTMLElement, start:number) {
  const incoming = [...root.querySelectorAll<HTMLElement>('.community .deal-card')].slice(start)
  incoming.forEach((el,i)=>{
    const delay = i*.16 + (start+i>=3 ? i*.08 : 0)
    gsap.fromTo(el,{x:-18,y:-30,opacity:0,rotation:-14,scale:.67},
      {x:0,y:0,rotation:0,opacity:1,scale:1,duration:.29,ease:'power3.out',delay,clearProps:'transform,opacity'})
    turn(el,delay+.18,15,1)
  })
  return incoming.length ? .66+(incoming.length-1)*(start+incoming.length>3?.24:.16) : 0
}

export function showdown(root:HTMLElement, wait:number) {
  const shown = [...root.querySelectorAll<HTMLElement>('.other .pocket .deal-card:not(.concealed)')]
  shown.forEach((el,i)=>turn(el,wait+i*.047,12,i%2?1:-1))
  return wait+(shown.length ? .45+(shown.length-1)*.047 : 0)
}
