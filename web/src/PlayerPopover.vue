<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { Bot, Pencil, SmilePlus, X } from 'lucide-vue-next'
import Avatar from './Avatar.vue'
import GiftIcon from './GiftIcon.vue'
import { cooldown, fmt, mine, send, signed, table, type Gift, type Seat } from './game'

const props = defineProps<{player:Seat}>()
const emit = defineEmits<{close:[], open:[key:string]}>()
const items = {flower:'鲜花',tomato:'番茄',egg:'鸡蛋'} as const
const choosing = ref(false)
const panel = ref<HTMLElement>()
const above = ref(false)
const unavailable = computed(()=>!mine.value ? '入座后互动'
  :props.player.offline ? '已离线' : props.player.away ? '暂离中'
  :mine.value.active && !props.player.active ? '等待入局' : '')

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
  above.value = clamped + el.offsetHeight + 92 > bounds.bottom
}
function outside(e:PointerEvent){
  if(!(e.target as Element).closest('.player,.player-card')) emit('close')
}
function escape(e:KeyboardEvent){
  if(e.key!=='Escape') return
  if(choosing.value) choosing.value=false
  else emit('close')
}
function give(item:Gift){
  if(cooldown.value || unavailable.value) return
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
  observer.disconnect()
  window.removeEventListener('resize',position)
  document.removeEventListener('pointerdown',outside)
  document.removeEventListener('keydown',escape)
})
</script>
<template>
  <section ref="panel" class="player-card" role="dialog" aria-label="玩家简介">
    <div class="identity">
      <Avatar :avatar="player.avatar" :photo="player.photo" :score="player.score"/>
      <strong dir="auto">{{player.name}}</strong>
      <button @click="emit('close')" aria-label="关闭简介"><X :size="18"/></button>
    </div>
    <div class="metrics">
      <span>总场数<b>{{fmt(player.hands)}}</b></span>
      <span>总得分<b>{{signed(player.score)}}</b></span>
      <span title="翻出公牌并结算后计一场。每场投入除以净得分，再取平均；零分按 0% 计">平均对局回报率<b>{{player.rate.toFixed(2)}}%</b></span>
    </div>
    <div class="profile-actions">
      <button v-if="player.id===table?.me.id" @click="emit('open','profile')"><Pencil :size="16"/>个人资料</button>
      <template v-else>
        <button v-if="player.bot" @click="emit('open','bots')"><Bot :size="16"/>管理陪练</button>
        <button class="send-gift" aria-label="表情" :aria-expanded="choosing"
          :disabled="!!unavailable||!!cooldown" @click="choosing=!choosing">
          <SmilePlus :size="17"/>{{unavailable || (cooldown?`冷却 ${cooldown}s`:'表情')}}
        </button>
      </template>
    </div>
    <div class="gift-tray" :class="{above}" v-if="choosing && !unavailable" role="group" aria-label="选择表情">
      <button v-for="(label,item) in items" :key="item" :disabled="!!cooldown" @click="give(item)">
        <GiftIcon :item="item"/>{{label}}
      </button>
    </div>
  </section>
</template>
<style scoped>
.player-card,.gift-tray{border:1px solid #85b8ce59;background:linear-gradient(140deg,#193952fc,#091b31fa 85%);
  border-radius:19px;box-shadow:0 12px 38px #020e2366,inset 0 1px #f4ffff12;animation:appear .17s ease-out}
.player-card{position:fixed;z-index:6;width:min(316px,94vw);padding:16px;user-select:text}
.identity,.profile-actions,.gift-tray{display:flex;align-items:center;gap:10px}
.identity .avatar{width:49px;box-shadow:0 0 0 2px #ffd68a}
.identity strong{flex:1;font-size:17px;line-height:1.35;overflow-wrap:anywhere}
.identity button{align-self:start;color:#aec3d8;padding:4px}
.metrics{display:grid;grid-template-columns:.8fr 1fr 1.3fr;text-align:center;margin:15px 0;
  font-size:12px;color:#b2c8df}
.metrics span+span{border-left:1px solid #b4d7ff26}
.metrics b{display:block;color:#ffe09b;margin-top:3px;font-size:16px;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
.profile-actions button{font-weight:600;font-size:14px;min-height:39px;border-radius:11px;flex:1;background:#93c5ff17}
.profile-actions .send-gift{color:#33220e;background:linear-gradient(#ffe4a6,#ffc565)}
.gift-tray{position:absolute;right:0;top:calc(100% + 7px);padding:6px;gap:4px}
.gift-tray.above{top:auto;bottom:calc(100% + 7px)}
.gift-tray button{flex-direction:column;font-size:12px;gap:2px;width:66px;height:66px;border-radius:13px}
.gift-tray button:hover,.gift-tray button:focus-visible{background:#a3daff21;color:var(--gold)}
.gift-tray button:hover svg{transform:rotate(-12deg) scale(1.12);transition:transform .18s}
</style>
