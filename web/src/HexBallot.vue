<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { Check, Clock3, Spade, X } from 'lucide-vue-next'
import { mine, people, seconds, send, type HexVote } from './game'
import Avatar from './Avatar.vue'

const props = defineProps<{vote:HexVote}>()
const modal = ref<HTMLDialogElement>()
const voters = computed(()=>props.vote.voters.map(v=>({
  ...v, player:people.value.find(p=>p.id===v.id)
})))
const me = computed(()=>voters.value.find(v=>v.id===mine.value?.id))
const bots = computed(()=>people.value.some(p=>p.bot))
// A table still running the previous server only offers one-hand hex votes.
const enabling = computed(()=>props.vote.target!==false)
const current = computed(()=>enabling.value?'普通德州':'海克斯模式')
const note = computed(()=>{
  if (!enabling.value) return '切回后不再抽取海克斯，可重新添加陪练。'
  if (props.vote.solo) return bots.value?'开启后所有陪练将离桌，需等待其他玩家加入。':'开启后需等待其他玩家加入。'
  return bots.value?'开启后所有陪练将离桌。':'开启后，每手随机抽取一项海克斯。'
})
const sent = ref(false)
function cast(agree:boolean){
  if(sent.value || me.value?.agree!==null || !seconds.value) return
  sent.value=true
  send('hexVote',{voteId:props.vote.id, agree})
}
onMounted(()=>modal.value?.showModal())
</script>

<template>
  <dialog ref="modal" class="hex-modal" :class="{voting:!vote.outcome}" aria-label="全桌模式投票" @cancel.prevent>
    <section v-if="!vote.outcome" class="ballot">
      <div class="meta">
        <span>全桌模式投票</span>
        <time :class="{urgent:seconds<=5}"><Clock3 :size="15"/>{{seconds}} 秒</time>
      </div>
      <Spade v-if="!enabling" class="prism spade" :stroke-width="1.5" aria-hidden="true"/>
      <svg v-else class="prism" viewBox="0 0 100 100" aria-hidden="true">
        <defs>
          <linearGradient id="spectrum" x1="0" y1="0" x2=".9" y2="1">
            <stop stop-color="#fff8bb"/><stop offset=".36" stop-color="#73fffb"/>
            <stop offset=".66" stop-color="#8694ff"/><stop offset="1" stop-color="#ff85ed"/>
          </linearGradient>
        </defs>
        <path d="M50 3 91 26V74L50 97 9 74V26Z" fill="#182651" stroke="url(#spectrum)" stroke-width="3"/>
        <path d="M50 12 83 31V69L50 88 17 69V31Z" fill="url(#spectrum)"/>
        <path d="M50 12V50L17 69V31ZM50 50 83 69 50 88Z" fill="#173eac" opacity=".48"/>
        <path d="M50 12 83 31 50 50 17 31Z" fill="#fff" opacity=".35"/>
        <path d="M50 18Q53 46 75 50Q53 54 50 82Q47 54 25 50Q47 46 50 18" fill="white"/>
      </svg>
      <h2 tabindex="-1" autofocus>{{enabling?'开启海克斯模式？':'切回普通德州？'}}</h2>
      <p>全票同意即切换，拒绝或超时则保持{{current}}。</p>
      <div class="roll" aria-live="polite">
        <div v-for="v in voters" :key="v.id" :class="{yes:v.agree}">
          <Avatar :avatar="v.player?.avatar" :photo="v.player?.photo"/>
          <strong :title="v.player?.name">{{v.player?.name}}</strong>
          <small v-if="v===me">我</small>
          <span class="choice"><Check v-if="v.agree" :size="16"/>{{v.agree?'同意':'待投票'}}</span>
        </div>
      </div>
      <p class="note">{{note}}<br/>{{vote.target==null?'本手结束后重新投票。':'切换后整桌持续生效，直到再次全票切换。'}}</p>
      <div v-if="me?.agree===null && !sent" class="choices">
        <button :disabled="!seconds" @click="cast(true)"><Check/>同意</button>
        <button :disabled="!seconds" @click="cast(false)"><X/>拒绝</button>
      </div>
      <div v-else class="waiting" role="status">{{me?'已同意，等待其他玩家':'本轮无需投票'}} · {{voters.filter(v=>v.agree).length}} / {{voters.length}}</div>
    </section>
    <div v-else-if="vote.outcome==='passed' && enabling" class="success" role="status">
      <i aria-hidden="true"/>
      <strong>海克斯模式开启</strong>
      <span>{{vote.solo?'等待其他玩家加入':'每手随机抽取一项海克斯'}}</span>
    </div>
    <div v-else-if="vote.outcome==='passed'" class="returned" role="status">
      <span>已切回普通德州</span>
      <strong>全票通过 · 海克斯模式已关闭</strong>
    </div>
    <div v-else class="declined" role="status">
      <span v-if="vote.outcome==='veto'"><b>{{vote.veto}}</b> 投了否决票</span>
      <span v-else>投票超时，未全票通过</span>
      <strong>继续使用{{current}}</strong>
    </div>
  </dialog>
</template>

<style scoped>
.hex-modal{position:fixed;inset:0;width:100%;height:100%;max-width:none;max-height:none;
  padding:0;border:0;color:#f3f7ff;background:transparent;overscroll-behavior:contain}
.hex-modal[open]{display:grid;place-items:center}
.hex-modal::backdrop{background:transparent}
.voting::backdrop{background:#01081bb0;backdrop-filter:blur(5px)}
.ballot{display:flex;flex-direction:column;width:min(450px,94vw);max-height:96dvh;
  padding:20px clamp(16px,5vw,28px) 26px;overflow:auto;text-align:center;border-radius:24px;
  border:1px solid transparent;background:radial-gradient(ellipse at 50% -5%,#354a80,transparent 53%) padding-box,
  linear-gradient(#101d3c,#091328) padding-box,linear-gradient(115deg,#76f6fa,#7b94ec 30%,#465079 60%,#d58bea) border-box;
  box-shadow:0 20px 80px #01041899,inset 0 1px 22px #7992ec10}
.meta,.meta time,.roll>div,.choice,.choices,.waiting{display:flex;align-items:center}
.meta{justify-content:space-between;color:#bdcfe5;font-size:13px;letter-spacing:.06em}
.meta time{gap:6px;color:#ffe3a0;font-weight:700;font-variant-numeric:tabular-nums}
.meta .urgent{color:#ff898e}
.prism{width:68px;margin:-3px auto 9px;flex:none;filter:drop-shadow(0 0 16px #53ecff66)}
.spade{height:68px;color:#ffde9c;fill:#996e423d;filter:drop-shadow(0 0 16px #ffcd8366)}
.ballot h2{font-size:clamp(22px,5.8vw,27px);letter-spacing:.04em;outline:none}
.ballot p{font-size:clamp(12px,3.3vw,14px);color:#c3d3ea;margin-top:6px}
.roll{margin:21px 0 8px;overflow:auto;min-height:52px;border-block:1px solid #b6d0ff24}
.roll>div{height:50px;gap:9px;padding:0 7px;color:#eaf2ff}
.roll>div+div{border-top:1px solid #bed8ff16}
.roll .avatar{width:32px;flex:none}
.roll strong{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-size:14px}
.roll small{font-size:11px;border-radius:4px;color:#b3dfff;background:#6596f336;padding:0 4px;flex:none}
.choice{gap:4px;margin-left:auto;color:#a7bad6;font-size:13px;flex:none}
.yes .choice,.waiting{color:#62ecb5}
.ballot .note{font-size:12px;color:#acbedc}
.choices,.waiting{margin-top:16px;gap:14px;justify-content:center;min-height:48px}
.choices button{flex:1;border-radius:12px;font-size:17px;font-weight:700;height:48px;
  color:white;box-shadow:inset 0 1px #ffffff55,0 3px 0 #061123;text-shadow:0 1px 3px #0005;
  background:linear-gradient(170deg,#11a96d,#067350)}
.choices button+button{background:linear-gradient(170deg,#ef5562,#b12946)}
.choices svg{width:21px;stroke-width:3}
.success,.declined,.returned{display:grid;justify-items:center;gap:6px;text-align:center;max-width:90vw}
.success{position:absolute;inset:0;max-width:none;align-content:center;overflow:hidden;
  background:radial-gradient(ellipse,#091638cc,transparent 65%);text-shadow:0 2px 10px #121033}
.success i{position:absolute;inset:-45% 0;transform:translateX(-140%) skew(-18deg);
  background:linear-gradient(90deg,transparent 3%,#b051ff66 24%,#6861ffc7 36%,#2ceaffeb 47%,#fff 51%,#ffda86eb 54%,#ff76d7a8 62%,transparent 91%);
  animation:sweep 1.5s cubic-bezier(.35,0,.28,1) forwards}
.success strong,.success span{position:relative;animation:shine .6s .34s both}
.no-motion .success>*{animation:none}
.no-motion .success i{display:none}
.success strong{font-size:clamp(26px,4vw,52px);letter-spacing:.09em;color:#fffbea;text-shadow:0 2px 12px #25144a,0 0 26px #82fffb}
.success span{letter-spacing:.12em;color:#c8fbff}
@keyframes sweep{to{transform:translateX(140%) skew(-18deg)}}
@keyframes shine{from{opacity:0;transform:scale(.85)}to{opacity:1;transform:scale(1)}}
.declined,.returned{background:#07172ef5;border:1px solid #f9979959;border-radius:16px;padding:17px 26px;
  box-shadow:0 10px 32px #01082177;overflow-wrap:anywhere;font-size:clamp(16px,2vw,24px)}
.returned{color:#ffdf97;border-color:#ffda8975}
.declined b{color:#ff9397}
.declined strong,.returned strong{font-size:14px;color:#c3d3ea}
@media(max-height:540px){
  .ballot{padding-block:10px 14px}.prism{display:none}.ballot h2{font-size:20px}
  .roll,.choices,.waiting{margin:8px 0 0}.roll>div{height:41px}
}
</style>
