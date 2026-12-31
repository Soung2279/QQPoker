<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue'
import { gsap } from 'gsap'
import { Bot, Plus, UserPlus, Armchair, Trophy, Coins, Crown, Gem, SmilePlus, RefreshCw } from 'lucide-vue-next'
import { choosing, effect, fmt, hexCatalog, mine, motion, people, redraw, seconds, send, signed, type Seat, type Snapshot, type Tier } from './game'
import { deal, boardCards, showdown } from './deal'
import Avatar from './Avatar.vue'
import DealCard from './DealCard.vue'
import Splash from './Splash.vue'
import PlayerPopover from './PlayerPopover.vue'
import ReactionEffects from './ReactionEffects.vue'
import RefillAction from './RefillAction.vue'
import VictoryFx from './VictoryFx.vue'
import DualityFx from './DualityFx.vue'
import LakeFx from './LakeFx.vue'
import TurnRing from './TurnRing.vue'
import StackText from './StackText.vue'
import HexBadge from './HexBadge.vue'
import Fireworks from './Fireworks.vue'
import LimitBurst from './LimitBurst.vue'

const props = defineProps<{ t:Snapshot }>()
const emit = defineEmits<{open:[name:string]}>()
const stage = ref<HTMLElement>()
const street = ref<HTMLElement>()
const selected = ref<number>()
const quickStickers = ref(false)
const opening = computed(()=>props.t.phase==='opening')
const locked = computed(()=>props.t.watchOnly || mine.value?.away || opening.value)
const animateOpening = ref(false)
const dealing = ref(false)
const activeHex = computed(()=>dealing.value || props.t.phase==='intro' ? undefined : props.t.hex?.id)
const sweep = ref<'numbers'|'faces'|'fate'>()
const element = computed(()=>{
  const kind = props.t.hex?.id
  if ((kind==='numbers' || kind==='faces') && props.t.phase!=='intro' && !sweep.value) return kind
})
const fate = computed(()=>props.t.hex?.id==='fate' ? props.t.hex.fate : undefined)
const charging = computed(()=>fate.value && !fate.value.done ? fate.value : undefined)
const charge = computed(()=>Math.min(100,(fate.value?.total ?? 0)/4000*100)+'%')
const flexRank = computed(()=>{
  if (props.t.phase==='result') return ''
  if (activeHex.value==='upgrade') return props.t.hex?.upgradeRank
  // Older servers still announce fixed ranks until they restart.
  if (activeHex.value==='ace') return 'A'
  if (activeHex.value==='two') return '2'
  return !hexCatalog.value && activeHex.value==='king' ? 'K' : ''
})
const community = computed(()=>{
  const {hex,board} = props.t
  const basic = hex?.id==='basic'
  const keep = hex?.flopIndex ?? 0
  const slots = basic && !animateOpening.value ? [keep,3,4] : [0,1,2,3,4]
  return slots.map((index,i)=>{
    const exposed = hex?.id==='blade' && index===keep
    const vanish = basic && index<3 && index!==keep
    const code = board[i] ?? (exposed ? hex.flopCard : undefined) ?? (hex ? '?' : '')
    const prismatic = exposed || (basic && !vanish) || activeHex.value==='science' || fate.value?.done
    return {index,code,exposed,vanish,prismatic}
  })
})
const lone = computed(()=>{
  const hex = props.t.hex
  if (hex?.id!=='lone') return
  const remaining = hex.remaining ?? 10
  const heat = remaining<2 ? 0 : (10-remaining)/8
  return {remaining,heat,percent:hex.lonePercent ?? heat*100}
})
const stand = computed(()=>{
  const hex = props.t.hex
  if (hex?.id!=='stand' || props.t.phase==='intro') return
  return {heat:Math.max(0,((hex.remaining ?? 2)-2)/8),bonus:hex.standBonus ?? 0}
})
const profile = computed(()=>locked.value && !(quickStickers.value && props.t.refillsLeft!==null)
  ? undefined : people.value.find(p=>p.id===selected.value))
function select(id:number, quick=false){
  selected.value = selected.value===id && quickStickers.value===quick ? undefined : id
  quickStickers.value = quick
}
watch(profile,p=>{ if(!p) selected.value=undefined })
function open(key:string){
  selected.value=undefined
  emit('open',key)
}
const ordered = computed(() => {
  const start = Math.max(0, props.t.seats.findIndex(p => p?.id === props.t.me.id))
  return props.t.seats.slice(start).concat(props.t.seats.slice(0,start))
})
const beforeShowdown = shallowRef<Snapshot>()
function displayed(p:Seat) {
  return beforeShowdown.value?.seats.find(old=>old?.id===p.id) ?? p
}
const resolving = computed(()=>!!beforeShowdown.value)
const limitEffect = computed(()=>{
  const id = activeHex.value
  if ((id==='wealth' || id==='glass') && (props.t.phase!=='result' || resolving.value)) return id
})
defineExpose({resolving})
const celebrating = ref(false)
const duality = computed(()=>props.t.hex?.id==='duality' && props.t.phase==='result' && props.t.board.length>=3)
const paidIds = computed(()=>[...new Set(props.t.awards.filter(a=>a.amount>0).map(a=>a.id))])
const tiers:Tier[] = ['special','high','medium','low']
const winners = computed(()=>resolving.value ? [] : people.value.filter(p=>(p.delta??0)>0))
const winnerIds = computed(()=>new Set(winners.value.map(p=>p.id)))
const tier = computed(()=>tiers.find(level=>winners.value.some(p=>p.tier===level)))
const highlights = computed(() => new Set(winners.value.flatMap(w => w.best || [])))
function winningCard(player:Seat, code:string, index:number) {
  if (!winnerIds.value.has(player.id) || !player.best?.includes(code)) return false
  // A transformed card can duplicate a board card or its neighbour. Mark only
  // as many copies as the winning five actually used, preferring the board.
  const used = props.t.board.filter(c=>c===code).length + (player.cards?.slice(0,index).filter(c=>c===code).length ?? 0)
  return player.best.filter(c=>c===code).length > used
}
const winner = computed(()=>winners.value.find(p=>p.tier===tier.value) || winners.value[0])
const tag = computed(() => {
  if (props.t.paused) return '牌桌已暂停'
  if (mine.value?.away) return '暂离托管'
  if (props.t.queue) return `候补第 ${props.t.queue} 位`
  if (props.t.phase==='result') return '下一手'
  if (!mine.value) return '观战中'
  if (!mine.value.active) return mine.value.stack > 0 ? '本轮观战' : '等待补充'
  if (mine.value.folded) return '已弃牌'
  if (!mine.value.available) return '已全下'
  return ''
})
const seat = (id:number) => stage.value?.querySelector<HTMLElement>(`[data-player="${id}"]`)

let animations = gsap.context(()=>{})
function reset(){
  animations.revert()
  animations = gsap.context(()=>{})
  beforeShowdown.value = undefined
  celebrating.value = false
  sweep.value = undefined
  animateOpening.value = false
  dealing.value = false
}
function onVisibility(){ if(document.hidden) reset() }
onMounted(()=>document.addEventListener('visibilitychange',onVisibility))
onUnmounted(()=>{
  document.removeEventListener('visibilitychange',onVisibility)
  animations.revert()
})
watch(motion,enabled=>{ if(!enabled) reset() })

function toss(start:Element, end:Element, delay=0) {
  const from = start.getBoundingClientRect(), to = end.getBoundingClientRect()
  const chip = document.createElement('i')
  chip.className = 'chip gold flying'
  // Keep payouts inside the table's stacking context, below open dialogs.
  stage.value!.append(chip)
  gsap.fromTo(chip,{x:from.x+from.width/2-10,y:from.y+from.height/2-10,scale:.5,opacity:0},
    {delay,duration:.48,x:to.x+to.width/2-10,y:to.y+to.height/2-10,
      scale:1,opacity:1,rotation:270,ease:'power2.out',onComplete:()=>chip.remove(),onInterrupt:()=>chip.remove()})
}
watch(()=>props.t, async (n,o) => {
  const fresh = n.hand!==o.hand
  const end = (fresh || o.phase!=='result') && n.phase==='result'
  if(n.hexVote || n.phase==='intro') {
    selected.value=undefined
    if(!o.hexVote) reset()
    return
  }
  if(fresh || n.phase==='idle' || n.phase==='starting') reset()
  if (fresh && opening.value && motion.value && !document.hidden) {
    animateOpening.value = true
    dealing.value = true
    // Give both rounds and all five backs time to land even at a full table.
    animations.add(()=>{ gsap.delayedCall(1.52,()=>dealing.value=false) })
  }
  if (!opening.value) animateOpening.value = dealing.value = false
  const swaps = (n.hex?.id==='refresh' || n.hex?.id==='prism') && !fresh ? n.seats.filter(p=>p?.redraw==='used'
    && o.seats.some(prev=>prev?.id===p.id && prev.redraw==='pending')) : []
  const changed = fresh || end || n.phase!==o.phase || n.version!==o.version || swaps.length
  if (!changed || document.hidden) return
  if (n.legal || (charging.value && n.actor===n.me.id)) effect('turn')
  else if (fresh || swaps.length || n.board.length>o.board.length) effect('deal')
  else if (n.phase==='play') effect('bet')
  if (!motion.value || !stage.value) {
    if (end && (mine.value?.delta || 0)>0) effect('win')
    return
  }
  if (fresh && opening.value && (n.hex?.id==='numbers' || n.hex?.id==='faces')) sweep.value=n.hex.id
  if (charging.value && !o.hex?.fate) sweep.value='fate'
  if(end) beforeShowdown.value=o
  const pot = stage.value.querySelector('.pot')
  if (pot && (end || n.board.length>o.board.length || (charging.value && !o.hex?.fate))) {
    animations.add(()=>stage.value?.querySelectorAll('.wager').forEach(el=>toss(el,pot)))
  }
  await nextTick()
  if (!stage.value || document.hidden || !motion.value || n.hand!==props.t.hand) return
  const root = stage.value
  animations.add(()=>{
    if (fresh && !end) deal(root,opening.value)
    for (const p of swaps) {
      const cards = p && seat(p.id)?.querySelectorAll('.prismatic .turn-card')
      if (cards?.length) gsap.fromTo(cards,{rotationY:540, rotationZ:-15, y:-10, scale:.7},
        {rotationY:0,rotationZ:0,y:0,scale:1,duration:.6,stagger:.08,ease:'power2.out',clearProps:'transform'})
    }
    const wait = boardCards(root,fresh ? 0 : o.board.length)
    if (end) {
      const reveal = showdown(root,wait)
      gsap.delayedCall(reveal,()=>{
        beforeShowdown.value=undefined
        celebrating.value=true
        if ((mine.value?.delta || 0)>0) effect('win')
      })
      n.awards.forEach(award=>{
        const target = seat(award.id)
        if (target) for (let j=0;j<5;j++) toss(root,target,reveal+.19+.056*j+award.pool*.14)
      })
    } else if (o.actor && !fresh) {
      const owner = seat(o.actor)
      const dest = o.hex?.fate && !o.hex.fate.done && (n.hex?.fate?.total ?? 0)>o.hex.fate.total
        ? root.querySelector('.pot') : owner?.querySelector('.wager')
      if (owner && dest) toss(owner,dest)
    }
  })
})
function fold(el:Element, done:()=>void) {
  if (!motion.value || props.t.phase!=='play') return done()
  gsap.to(el,{rotation:18,scale:.4,opacity:0,y:12,duration:.28,onComplete:done})
}
</script>

<template>
  <div ref="stage" class="poker-table" :data-tier="tier" :data-hex="t.hex?.id" :data-element="element" :class="{'hex-opening':animateOpening}">
    <div v-if="sweep" class="hex-sweep" :class="sweep" aria-hidden="true" @animationend.self="sweep=undefined"/>
    <Fireworks v-if="motion && activeHex==='snow' && t.phase!=='result'"/>
    <LakeFx v-else-if="motion"/>
    <DualityFx v-if="celebrating && duality && stage" :root="stage" :board="t.board" :paid-ids="paidIds" @done="celebrating=false"/>
    <VictoryFx v-else-if="celebrating && tier && stage" :root="stage" :tier="tier" @done="celebrating=false"/>
    <div class="rail">
      <div v-if="lone" class="lone-aura" :style="{'--heat':lone.heat}" aria-hidden="true"/>
      <div v-if="stand" class="stand-aura" :style="{'--heat':stand.heat}" aria-hidden="true"/>
      <div class="felt"><div class="line"></div></div>
    </div>
    <div class="table-center" v-if="t.phase==='idle'||t.phase==='starting'">
      <Splash/>
      <template v-if="t.settling">
        <h1>钻石结算中</h1>
        <p>已进入房间，结算完成后自动恢复开局</p>
      </template>
      <template v-else-if="mine?.away">
        <h1>暂离托管中</h1>
        <p>每手自动弃牌，正常扣盲注</p>
        <button class="primary" @click="send('resume')"><Armchair/>返回对局</button>
      </template>
      <template v-else-if="t.refillsLeft!==null">
        <h1>筹码已用完</h1>
        <p>{{t.canRefill?'每日可补充 3 次':'北京时间零点恢复补充次数'}}</p>
        <RefillAction/>
      </template>
      <template v-else-if="t.phase==='starting'">
        <h1>即将开局 <em>{{seconds}}</em></h1>
        <p>{{people.length}} 人在座 · 盲注 {{t.blinds.join(' / ')}}</p>
      </template>
      <template v-else-if="!mine">
        <h1>{{ t.queue ? `候补第 ${t.queue} 位` : '你已离座' }}</h1>
        <button class="primary" @click="send(t.queue?'leave':'join')"><Armchair/>{{t.queue?'取消候补':'回到牌桌'}}</button>
      </template>
      <template v-else>
        <h1>等待玩家加入<span class="dots"><i/><i/><i/></span></h1>
        <p>再来 1 人即可自动开局</p>
        <div class="lobby-actions">
          <button class="primary" @click="emit('open','invite')"><UserPlus/>邀请好友</button>
          <button v-if="!t.hexActive" class="secondary" @click="send('addBot')"><Bot/>添加陪练</button>
        </div>
      </template>
    </div>
    <div v-else-if="!t.hexVote && t.phase!=='intro'" class="table-center board">
      <div v-if="charging" class="pot fate-meter" aria-live="polite">
        已投 <b>{{fmt(charging.total)}}</b><span>/</span>
        <template v-if="charging.target">目标 <b>{{fmt(charging.target)}}</b></template>
        <template v-else>已满级</template>
      </div>
      <div class="pot" v-else-if="t.phase==='play' || opening"><i class="chip gold"/>底池 <b>{{fmt(t.pot)}}</b>
        <span class="lone-rate" v-if="lone && lone.remaining>1">摊牌 +{{lone.percent}}%</span>
        <span class="stand-rate" v-if="stand?.bonus">摊牌 +{{fmt(stand.bonus)}}</span>
      </div>
      <div class="pot" v-else-if="resolving">摊牌中</div>
      <div class="payout" v-else>
        <component :is="tier==='special'?Crown:tier==='high'?Gem:tier==='medium'?Coins:Trophy" :size="19"/>
        <template v-if="winner">
          <strong>{{winner.name}}</strong>
          <b>{{signed(winner.delta||0)}}</b>
          <span v-if="winners.length>1">等 {{winners.length}} 人分池</span>
          <span v-else-if="tier==='medium'">{{winner.rank ? winner.rank+' · ' : ''}}大额获胜</span>
          <span v-else-if="winner.rank">{{winner.rank}}</span>
        </template>
        <template v-else>平分底池</template>
      </div>
      <div class="community" :class="{'fate-cards':fate,'fate-charging':charging}" :style="fate && {'--charge':charge}">
        <div v-for="card in community" :key="`${t.hand}-${card.index}`" class="slot" :class="{vanish:card.vanish}">
          <DealCard v-if="card.code" :code="card.code" :high="highlights.has(card.code)"
            :class="{prismatic:card.prismatic, exposed:card.exposed}"/>
        </div>
      </div>
      <div ref="street" class="street">
        <HexBadge v-if="t.hex" :key="t.hand" :hex="t.hex"/>
        <span>{{opening?(t.hex?.id==='refresh'?'换牌中':t.hex?.id==='prism'?'选牌中':'发牌中'):t.street}}</span>
        <span v-if="tag && !opening" class="street-tag"> · {{tag}}<template v-if="t.phase==='result'"> {{ seconds }}s</template></span>
      </div>
    </div>
    <div v-for="(p,i) in ordered" :key="i" :data-player="p?.id" :data-win="p?.tier"
      :class="['seat',`s${i}`,{hero: p?.id===t.me.id, other:p?.id!==t.me.id,
        acting:!t.paused&&p?.id===t.actor, winner:p&&winnerIds.has(p.id), faded:p?.folded||p?.offline||p?.away}]">
      <button v-if="!p" class="empty" :disabled="locked" :title="locked?undefined:t.hexActive?'邀请玩家':'邀请玩家或添加陪练'" :aria-label="`空位 ${i+1}`" @click="open('invite')"><Plus v-if="!locked"/></button>
      <template v-else>
        <Transition :css="false" @leave="fold">
          <div v-if="p.cards?.length && (!p.folded||p.id===t.me.id)" :key="t.hand" class="pocket" :class="{discarded:p.folded, triple:p.cards.length===3}">
            <div v-for="(c,k) in p.cards" :key="k" class="flying-card">
              <DealCard :code="c" :high="winningCard(p,c,k)" :key="t.hex?.id==='prism' && p.hexIndex===k ? 'prism':'dealt'"
                :wild="p.id===t.me.id && c[0]===flexRank"
                :class="{prismatic:k===2 || p.hexIndex===k || (t.hex?.id==='refresh' && p.redraw==='used'), third:k===2, exposed:t.hex?.id==='blade' && p.hexIndex===k}"/>
            </div>
            <button v-if="opening && t.hex?.id==='refresh' && p.id===t.me.id && p.redraw==='pending'" class="redraw" aria-label="刷新手牌"
              title="刷新两张手牌" :disabled="choosing || !seconds" @click="redraw(true)"><RefreshCw/>刷新</button>
          </div>
        </Transition>
        <button class="player" :disabled="locked" :title="locked?undefined:`查看 ${p.name} 的简介`" :aria-label="locked?p.name:`查看 ${p.name} 的简介`"
          :aria-expanded="locked?undefined:selected===p.id" @click="select(p.id)">
          <div class="portrait">
            <TurnRing v-if="!t.paused && p.id===t.actor" :duration="p.bot?2.3:t.turnSeconds"/>
            <span v-if="displayed(p).streak>=3" class="flames" :title="`${displayed(p).streak} 连胜`">
              <i v-for="n in 9" :key="n" :style="{'--n':n}"/>
            </span>
            <Avatar :key="p.id" :avatar="p.avatar" :photo="p.photo" :diamonds="p.diamonds"
              :frame="p.frame"/>
            <b v-if="p.dealer" class="dealer">D</b>
            <b v-if="p.bot" class="bot"><Bot :size="14"/></b>
          </div>
          <span class="player-info">
            <strong><span>{{p.name}}</span></strong>
            <StackText :key="`${t.hand}-${p.id}`" :player="displayed(p)"
              :refund-source="t.hex?.id==='basic' && p.id===t.me.id ? street : undefined">
              <span class="available" :class="p.active && limitEffect"
                :title="displayed(p).dualReward?'物法皆修奖励，已到账，不计分':(t.phase==='play'||opening) && p.active?'本手剩余筹码 / 本手带入额度':'下一手可用筹码 / 带入额度'">
                <span class="dual-credit" v-if="displayed(p).dualReward">另得 {{signed(displayed(p).dualReward!)}}</span>
                <template v-else>{{displayed(p).available}}/{{displayed(p).handLimit}}</template>
                <LimitBurst v-if="animateOpening && p.active && limitEffect" :coins="limitEffect==='wealth'"/>
              </span>
            </StackText>
          </span>
          <small v-if="!t.paused && p.id===t.actor" class="timer">{{Math.min(seconds,p.bot?3:t.turnSeconds)}}s</small>
        </button>
        <button v-if="p.id===t.me.id && !opening && (!locked || t.refillsLeft!==null)" class="self-stickers"
          aria-label="发送表情包" title="发送表情包" :aria-expanded="quickStickers && selected===p.id"
          @click="select(p.id,true)"><SmilePlus/></button>
        <div v-if="p.leaving||p.offline||p.away||p.active||p.stack<=0||t.phase==='play'" class="seat-label"
          :title="p.bonus && !resolving?`含${p.bonus>0?'加成':'额外扣除'} ${signed(p.bonus)}`:undefined">
          {{p.leaving?'本手后离座':p.delta!=null&&!resolving?signed(p.delta):p.away?'暂离托管':p.offline?(p.active?'离线托管':'已离线'):!p.active?(p.stack<=0?'等待补充':'下手加入'):p.folded?'弃牌':p.id===t.actor?'行动中':!p.available?'全下':p.action||''}}
        </div>
        <div v-if="p.bet" class="wager"><i class="chip"/>{{fmt(p.bet)}}</div>
      </template>
    </div>
    <PlayerPopover v-if="profile" :key="`${profile.id}-${quickStickers}`" :player="profile" :quick="quickStickers"
      @close="selected=undefined" @open="open"/>
    <ReactionEffects :root="stage"/>
  </div>
</template>
