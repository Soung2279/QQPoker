<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { Bot, Pencil, SmilePlus, X } from 'lucide-vue-next'
import Avatar from './Avatar.vue'
import GiftIcon from './GiftIcon.vue'
import StickerIcon from './StickerIcon.vue'
import { cooldown, throwCooldown, fmt, mine, now, reaction, send, signed, averageScore, status, stickers, table, type Gift, type Sticker, type Seat } from './game'

const props = defineProps<{player:Seat;quick:boolean}>()
const emit = defineEmits<{close:[], open:[key:string]}>()
const items = {flower:'鲜花',tomato:'番茄',egg:'鸡蛋'} as const
const choosing = ref(props.quick)
const self = computed(()=>props.player.id===table.value?.me.id)
const tip = computed(()=>table.value?.tip?.target===props.player.id ? table.value.tip : null)
const limit = computed(()=>table.value?.tipLimit ?? 0)
const amount = ref<number|string>(1000)
const valid = computed(()=>typeof amount.value==='number' && Number.isSafeInteger(amount.value)
  && amount.value>0 && amount.value<=limit.value)
const canTip = computed(()=>!self.value && !!mine.value && props.player.canReceiveTip)
const confirmation = ref<HTMLDialogElement>()
const confirmAfter = ref(0)
const sending = ref(false)
const secondsLeft = computed(()=>Math.max(0,Math.ceil((tip.value?.expires ?? 0)-now.value)))
const readyToSend = computed(()=>canTip.value && valid.value && secondsLeft.value>0
  && status.value==='online' && !cooldown.value && !sending.value)
let requested = false
function startTip(){
  requested=true
  amount.value = limit.value>=1000 ? 1000 : ''
  send('tipStart',{target:props.player.id})
}
function cancelTip(){
  confirmation.value?.close()
  if(requested && status.value==='online') send('tipCancel',{target:props.player.id})
  requested=false
}
function reviewTip(){
  if(!readyToSend.value || confirmation.value?.open) return
  // Ignore a second tap at the same position as the first button.
  confirmAfter.value = now.value + .5
  confirmation.value?.showModal()
}
function confirmTip(){
  if(!confirmation.value?.open || !tip.value || !readyToSend.value || now.value<confirmAfter.value) return
  sending.value = true
  confirmation.value.close()
  send('reaction',{item:'tip',target:props.player.id,amount:amount.value,token:tip.value.token})
}
watch(tip,()=>{ sending.value=false })
watch(reaction,event=>{
  if(event?.item==='tip' && event.sender===mine.value?.id){
    requested=false
    emit('close')
  }
})
const panel = ref<HTMLElement>()
const unavailable = computed(()=>!mine.value ? '入座后互动'
  :props.player.offline ? '已离线' : props.player.away ? '暂离中'
  :mine.value.active && !props.player.active ? '等待入局' : '')
const snow = computed(()=>table.value?.hex?.id==='snow' && table.value.phase==='play'
  && !self.value && !unavailable.value && mine.value?.active && props.player.active)
const wait = computed(()=>self.value || unavailable.value ? cooldown.value : throwCooldown.value)

function position(){
  const el = panel.value
  const avatar = document.querySelector(`[data-player="${props.player.id}"] .portrait`)
  const arena = document.querySelector('.arena')
  if(!el || !avatar || !arena) return
  const bounds = arena.getBoundingClientRect(), a = avatar.getBoundingClientRect()
  const x = a.left + a.width/2, y = a.top + a.height/2
  const left = Math.min(bounds.right-el.offsetWidth-10,Math.max(10,x-el.offsetWidth/2))
  const top = y < bounds.top+bounds.height/2 ? a.bottom+13 : a.top-el.offsetHeight-13
  const clamped = Math.max(bounds.top+6,Math.min(top,bounds.bottom-el.offsetHeight-6))
  el.style.left = left+'px'
  el.style.top = clamped+'px'
}
function outside(e:PointerEvent){
  if(!(e.target as Element).closest('.player,.player-card,.self-stickers')) emit('close')
}
function escape(e:KeyboardEvent){
  if(e.key!=='Escape' || confirmation.value?.open) return
  if(tip.value) cancelTip()
  else if(choosing.value && !props.quick) choosing.value=false
  else emit('close')
}
function give(item:Gift|Sticker){
  if(wait.value || unavailable.value) return
  send('reaction',{target:props.player.id,item})
  emit('close')
}
const observer = new ResizeObserver(position)
onMounted(()=>{
  position()
  observer.observe(panel.value!)
  window.addEventListener('resize',position)
  document.addEventListener('pointerdown',outside)
  document.addEventListener('keydown',escape)
})
onUnmounted(()=>{
  cancelTip()
  observer.disconnect()
  window.removeEventListener('resize',position)
  document.removeEventListener('pointerdown',outside)
  document.removeEventListener('keydown',escape)
})
</script>
<template>
  <section ref="panel" class="player-card" role="dialog" :aria-label="quick?'发送表情包':'玩家简介'">
    <div class="identity" v-if="!quick">
      <Avatar :avatar="player.avatar" :photo="player.photo" :frame="player.frame" :diamonds="player.diamonds"/>
      <strong dir="auto">{{player.name}}</strong>
      <button @click="emit('close')" aria-label="关闭简介"><X :size="18"/></button>
    </div>
    <form v-if="tip && table" class="tip-form" @submit.prevent="reviewTip">
      <div class="tip-head"><GiftIcon item="tip"/><strong>打赏红包</strong>
        <small>剩余 {{secondsLeft}}s</small></div>
      <div class="amount">
        <button type="button" :disabled="limit<1000" :class="{picked:amount===1000}" @click="amount=1000">1,000 筹码</button>
        <input type="number" inputmode="numeric" aria-label="自定义打赏金额" placeholder="自定义金额"
          min="1" :max="limit" step="1" v-model.number="amount"/>
      </div>
      <p>最多可打赏 {{fmt(limit)}} 筹码</p>
      <p v-if="valid && mine && Number(amount)>mine.stack" class="warn">发送后剩余筹码 {{fmt(mine.stack-Number(amount))}}，本手另行结算。</p>
      <div class="profile-actions">
        <button type="button" @click="cancelTip">取消</button>
        <button type="submit" class="confirm-tip" :disabled="!readyToSend">{{sending?'发送中…':'发送红包'}}</button>
      </div>
      <dialog v-if="status==='online'" ref="confirmation" :key="tip.token" class="tip-review"
        aria-labelledby="tip-title" aria-describedby="tip-recipient tip-amount">
        <div class="tip-head">
          <GiftIcon item="tip"/><strong id="tip-title">确认发送红包？</strong>
          <button type="button" aria-label="取消打赏" @click="cancelTip"><X :size="18"/></button>
        </div>
        <p id="tip-recipient">发给 <bdi>{{player.name}}</bdi></p>
        <strong id="tip-amount">{{fmt(Number(amount))}} 筹码</strong>
        <p v-if="mine && Number(amount)>mine.stack" class="warn">发送后剩余筹码 {{fmt(mine.stack-Number(amount))}}，本手另行结算。</p>
        <p>确认后立即扣款 · 剩余 {{secondsLeft}}s</p>
        <div class="profile-actions">
          <button type="button" autofocus @click="confirmation?.close()">返回修改</button>
          <button type="button" class="confirm-tip" :disabled="!readyToSend || now<confirmAfter" @click="confirmTip">确认发送</button>
        </div>
      </dialog>
    </form>
    <template v-else-if="!quick">
      <div class="metrics">
        <span>总场数<b>{{fmt(player.hands)}}</b></span>
        <span>总得分<b>{{signed(player.score)}}</b></span>
        <span title="计场对局的累计净得分 ÷ 总场数">场均收益<b>{{averageScore(player.average)}}</b></span>
        <span title="翻出公牌并结算后计一场。每场投入除以净得分，再取平均；零分按 0% 计">平均对局回报率<b>{{player.rate.toFixed(2)}}%</b></span>
      </div>
      <div class="profile-actions">
        <button v-if="self" @click="emit('open','profile')"><Pencil :size="16"/>个人资料</button>
        <button v-if="self && table?.framePrices" @click="emit('open','frames')">头像框</button>
        <button v-if="player.bot" @click="emit('open','bots')"><Bot :size="16"/>管理陪练</button>
        <button class="send-gift" :class="{snow}" aria-label="表情" :aria-expanded="choosing"
          :disabled="(!!unavailable && !canTip) || !!wait" @click="choosing=!choosing">
          <SmilePlus :size="17"/>{{wait?`冷却 ${wait}s`:canTip?'表情':unavailable||'表情'}}
        </button>
      </div>
    </template>
    <div class="gift-tray" v-if="choosing && !tip" role="group" aria-label="选择表情">
      <template v-if="self">
        <button v-for="(label,item) in stickers" :key="item" :aria-label="label" :disabled="!!cooldown" @click="give(item)">
          <StickerIcon :item="item"/>
        </button>
      </template>
      <template v-else>
        <button v-for="(label,item) in items" :key="item" :disabled="!!throwCooldown || !!unavailable" @click="give(item)">
          <GiftIcon :item="item"/>{{label}}
        </button>
        <button v-if="canTip" class="tip-button" aria-label="打赏" :disabled="!!cooldown || table?.tipBusy || !limit" @click="startTip">
          <GiftIcon item="tip"/>{{table?.tipBusy?'打赏中':!limit?'额度为 0':'打赏'}}
        </button>
      </template>
    </div>
    <p class="snow-note" v-if="snow && !tip && table?.hex">
      每 0.5 秒可扔一次
      <template v-if="table.hex.snowThrowsLeft===0"><br>这手的奖励次数已用完，还能继续扔</template>
      <template v-else-if="table.hex.snowReward">
        · 双方各得 {{table.hex.snowReward}} 筹码
        <template v-if="table.hex.snowThrowsLeft!=null"><br>这手还剩 {{table.hex.snowThrowsLeft}} 次奖励</template>
      </template>
    </p>
  </section>
</template>
<style scoped>
.player-card{border:1px solid #85b8ce59;background:linear-gradient(140deg,#193952fc,#091b31fa 85%);
  border-radius:19px;box-shadow:0 12px 38px #020e2366,inset 0 1px #f4ffff12;animation:appear .17s ease-out}
.player-card{position:fixed;z-index:6;width:min(316px,94vw);padding:16px;user-select:text}
.identity,.profile-actions,.gift-tray{display:flex;align-items:center;gap:10px}
.identity .avatar{width:49px;box-shadow:0 0 0 2px #ffd68a}
.identity strong{flex:1;font-size:17px;line-height:1.35;overflow-wrap:anywhere}
.identity button{align-self:start;color:#aec3d8;padding:4px}
.metrics{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));row-gap:10px;text-align:center;margin:15px 0;
  font-size:12px;color:#b2c8df}
.metrics span:nth-child(even){border-left:1px solid #b4d7ff26}
.metrics b{display:block;color:#ffe09b;margin-top:3px;font-size:16px;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
.profile-actions button{font-weight:600;font-size:14px;min-height:39px;border-radius:11px;flex:1;background:#93c5ff17}
.profile-actions .send-gift{color:#33220e;background:linear-gradient(#ffe4a6,#ffc565)}
.profile-actions .send-gift.snow{color:#161330;background:var(--spectrum) 0 0/260% 100%;box-shadow:0 0 12px #a89cfa55}
.app:not(.no-motion) .send-gift.snow{animation:hex-flow 2.4s ease-in-out infinite alternate}
.snow-note{text-align:center;color:#bdefff;font-size:12px;margin-top:10px}
.gift-tray{gap:6px;justify-content:center}
.profile-actions+.gift-tray{margin-top:12px}
.gift-tray button{flex-direction:column;font-size:13px;gap:2px;width:66px;height:66px;border-radius:13px}
.gift-tray .sticker{width:90%;font-size:15px}
.tip-button,.tip-head{color:var(--gold)}
.tip-form{margin-top:12px;border-top:1px solid #a3daff21}
.tip-head,.amount{display:flex;align-items:center;gap:8px;margin:12px 0}
.tip-head small{margin-left:auto;color:var(--muted)}
.amount button,.amount input{border:1px solid #7198ad;background:#06172a;border-radius:10px;padding:9px 12px}
.amount button.picked{color:#ffe7af;border-color:var(--gold);background:#594026}
.amount input{flex:1;min-width:0}
.tip-form p{font-size:13px;color:#c5dbee}
.tip-form .warn{color:#ffbf88}
.tip-form .profile-actions{margin-top:14px}
.profile-actions .confirm-tip{background:linear-gradient(#ff6146,#c0272c);color:#fff4ce}
.tip-review{width:min(336px,92vw);padding:20px;border-radius:19px;border:1px solid #85b8ce59;
  color:inherit;text-align:center;background:linear-gradient(145deg,#193952,#091b31 85%);box-shadow:0 16px 44px #020e2399}
.tip-review::backdrop{background:#020d20ad;backdrop-filter:blur(4px)}
.tip-review .tip-head{margin:0 0 16px;font-size:17px}
.tip-review .tip-head button{margin-left:auto;padding:5px;color:#c5dbee}
.tip-review bdi{font-size:16px;font-weight:600;color:white;overflow-wrap:anywhere}
#tip-amount{display:block;font-size:30px;color:var(--gold);margin:4px 0 10px;overflow-wrap:anywhere}
.gift-tray button:hover,.gift-tray button:focus-visible{background:#a3daff21;color:var(--gold)}
.gift-tray button:hover svg{transform:rotate(-12deg) scale(1.12);transition:transform .18s}
</style>
