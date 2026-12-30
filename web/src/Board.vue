<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, shallowRef, watch } from 'vue'
import { gsap } from 'gsap'
import { Bot, Plus, UserPlus, Armchair, Trophy, Coins, Crown, Gem, SmilePlus } from 'lucide-vue-next'
import { effect, fmt, mine, motion, people, seconds, send, signed, type Seat, type Snapshot, type Tier } from './game'
import { deal, boardCards, showdown } from './deal'
import Avatar from './Avatar.vue'
import DealCard from './DealCard.vue'
import Splash from './Splash.vue'
import PlayerPopover from './PlayerPopover.vue'
import ReactionEffects from './ReactionEffects.vue'
import RefillAction from './RefillAction.vue'
import VictoryFx from './VictoryFx.vue'
import LakeFx from './LakeFx.vue'
import TurnRing from './TurnRing.vue'

const props = defineProps<{ t:Snapshot }>()
const emit = defineEmits<{open:[name:string]}>()
const stage = ref<HTMLElement>()
const selected = ref<number>()
const quickStickers = ref(false)
const locked = computed(()=>props.t.watchOnly || mine.value?.away)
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
defineExpose({resolving})
const celebrating = ref(false)
const tiers:Tier[] = ['special','high','medium','low']
const winners = computed(()=>resolving.value ? [] : people.value.filter(p=>(p.delta??0)>0))
const winnerIds = computed(()=>new Set(winners.value.map(p=>p.id)))
const tier = computed(()=>tiers.find(level=>winners.value.some(p=>p.tier===level)))
const highlights = computed(() => new Set(winners.value.flatMap(w => w.best || [])))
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
  document.body.append(chip)
  gsap.fromTo(chip,{x:from.x+from.width/2-10,y:from.y+from.height/2-10,scale:.5,opacity:0},
    {delay,duration:.48,x:to.x+to.width/2-10,y:to.y+to.height/2-10,
      scale:1,opacity:1,rotation:270,ease:'power2.out',onComplete:()=>chip.remove(),onInterrupt:()=>chip.remove()})
}
watch(()=>props.t, async (n,o) => {
  const fresh = n.hand!==o.hand
  const end = (fresh || o.phase!=='result') && n.phase==='result'
  if(fresh || n.phase==='idle' || n.phase==='starting') reset()
  const changed = fresh || end || n.version!==o.version
  if (!changed || document.hidden) return
  if (n.legal) effect('turn')
  else if (fresh || n.board.length>o.board.length) effect('deal')
  else if (n.phase==='play') effect('bet')
  if (!motion.value || !stage.value) {
    if (end && (mine.value?.delta || 0)>0) effect('win')
    return
  }
  if(end) beforeShowdown.value=o
  const pot = stage.value.querySelector('.pot')
  if (pot && (end || n.board.length>o.board.length)) {
    animations.add(()=>stage.value?.querySelectorAll('.wager').forEach(el=>toss(el,pot)))
  }
  await nextTick()
  if (!stage.value || document.hidden || !motion.value || n.hand!==props.t.hand) return
  const root = stage.value
  animations.add(()=>{
    if (fresh && !end) deal(root)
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
      const dest = owner?.querySelector('.wager')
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
  <div ref="stage" class="poker-table" :data-tier="tier">
    <LakeFx v-if="motion"/>
    <VictoryFx v-if="celebrating && tier && stage" :root="stage" :tier="tier" @done="celebrating=false"/>
    <div class="rail">
      <div class="felt"><div class="line"></div></div>
      <div v-if="motion" class="rim-lights" aria-hidden="true"><i/><i/></div>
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
          <button class="secondary" @click="send('addBot')"><Bot/>添加陪练</button>
        </div>
      </template>
    </div>
    <div v-else class="table-center board">
      <div class="pot" v-if="t.phase==='play'"><i class="chip gold"/>底池 <b>{{fmt(t.pot)}}</b></div>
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
      <div class="community">
        <div v-for="n in 5" :key="`${t.hand}-${n}`" class="slot">
          <DealCard v-if="t.board[n-1]" :code="t.board[n-1]" :high="highlights.has(t.board[n-1])"/>
        </div>
      </div>
      <div class="street">{{t.street}}<template v-if="tag"> · {{tag}}<template v-if="t.phase==='result'"> {{ seconds }}s</template></template></div>
    </div>
    <div v-for="(p,i) in ordered" :key="i" :data-player="p?.id" :data-win="p?.tier"
      :class="['seat',`s${i}`,{hero: p?.id===t.me.id, other:p?.id!==t.me.id,
        acting:!t.paused&&p?.id===t.actor, winner:p&&winnerIds.has(p.id), faded:p?.folded||p?.offline||p?.away}]">
      <button v-if="!p" class="empty" :disabled="locked" :title="locked?undefined:'邀请玩家或添加陪练'" :aria-label="`空位 ${i+1}`" @click="open('invite')"><Plus v-if="!locked"/></button>
      <template v-else>
        <Transition :css="false" @leave="fold">
          <div v-if="p.cards?.length && (!p.folded||p.id===t.me.id)" :key="t.hand" class="pocket" :class="{discarded:p.folded}">
            <div v-for="(c,k) in p.cards" :key="k" class="flying-card">
              <DealCard :code="c" :high="winnerIds.has(p.id)&&p.best?.includes(c)"/>
            </div>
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
            <b><i class="chip gold"/>{{fmt(displayed(p).stack)}}</b>
            <span class="available" :title="t.phase==='play' && p.active?'本手剩余筹码 / 本手带入额度':'下一手可用筹码 / 带入额度'">{{displayed(p).available}}/{{displayed(p).handLimit}}</span>
          </span>
          <small v-if="!t.paused && p.id===t.actor" class="timer">{{Math.min(seconds,p.bot?3:t.turnSeconds)}}s</small>
        </button>
        <button v-if="p.id===t.me.id && (!locked || t.refillsLeft!==null)" class="self-stickers"
          aria-label="发送表情包" title="发送表情包" :aria-expanded="quickStickers && selected===p.id"
          @click="select(p.id,true)"><SmilePlus/></button>
        <div v-if="p.leaving||p.offline||p.away||p.active||p.stack<=0||t.phase==='play'" class="seat-label">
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
