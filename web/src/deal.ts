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

export function deal(root:HTMLElement, opening=false) {
  const rect = root.getBoundingClientRect()
  const hands = [...root.querySelectorAll<HTMLElement>('.pocket')]
  hands.forEach((pair,i) => {
    pair.querySelectorAll<HTMLElement>('.deal-card').forEach((el,j)=>{
      const card = el.getBoundingClientRect()
      // Giant's third card follows both regular rounds and all five board backs.
      const delay = j===2 ? 1.2+i*.046 : (i+j*hands.length)*.042
      gsap.fromTo(el,{x:rect.x+rect.width*.5-card.x-card.width/2,
        y:rect.y+rect.height*.45-card.y-card.height/2,opacity:0,scale:.36,rotation:-124},
        {x:0,y:0,scale:1,rotation:0,opacity:1,duration:.35,ease:'power3.out',delay,clearProps:'transform,opacity'})
      if(!el.classList.contains('concealed')) {
        const reveal = j===2 ? delay+.35 : el.matches('.other .exposed') ? 2.05 : .35+hands.length*.042+j*.13
        turn(el,reveal,16,j?1:-1)
      }
    })
  })
  if (opening) {
    // Deal five backs first. Only the server-selected sword card has a face.
    const cards = root.querySelectorAll<HTMLElement>('.community .deal-card')
    gsap.fromTo(cards,{opacity:0,y:-24,scale:.8,rotation:-10},
      {opacity:1,y:0,scale:1,rotation:0,delay:.42,duration:.32,stagger:.08,clearProps:'transform,opacity'})
    cards.forEach(el=>{ if (el.classList.contains('exposed')) turn(el,1.26,15,1) })
  }
}

export function boardCards(root:HTMLElement, start:number) {
  const incoming = [...root.querySelectorAll<HTMLElement>('.community .slot')].slice(start)
    .flatMap(slot=>[...slot.querySelectorAll<HTMLElement>('.deal-card:not(.concealed,.exposed)')])
  incoming.forEach((el,i)=>{
    const delay = i*.16 + (start+i>=3 ? i*.08 : 0)
    if(!root.dataset.hex) {
      gsap.fromTo(el,{x:-18,y:-30,opacity:0,rotation:-14,scale:.67},
        {x:0,y:0,rotation:0,opacity:1,scale:1,duration:.29,ease:'power3.out',delay,clearProps:'transform,opacity'})
    }
    turn(el,delay+(root.dataset.hex ? 0 : .18),15,1)
  })
  return incoming.length ? .66+(incoming.length-1)*(start+incoming.length>3?.24:.16) : 0
}

export function showdown(root:HTMLElement, wait:number) {
  const shown = [...root.querySelectorAll<HTMLElement>('.other .pocket .deal-card:not(.concealed,.exposed)')]
  shown.forEach((el,i)=>turn(el,wait+i*.047,12,i%2?1:-1))
  return wait+(shown.length ? .45+(shown.length-1)*.047 : 0)
}
