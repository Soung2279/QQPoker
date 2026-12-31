<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { Activity, Trophy, Users, History, Volume2, VolumeX, Settings, BookOpen, BookOpenText,
  ChevronRight, ChevronDown, X, Check, UserPlus, Bot, ExternalLink, LogOut,
  Plus, Minus, RefreshCw, Copy, Armchair, Layers3, Radio, MessagesSquare, Coffee, Vote, Clock3 } from 'lucide-vue-next'
import Board from './Board.vue'
import Card from './Card.vue'
import Actions from './Actions.vue'
import Entry from './Entry.vue'
import Avatar from './Avatar.vue'
import GiftIcon from './GiftIcon.vue'
import FramePicker from './FramePicker.vue'
import GroupChat from './GroupChat.vue'
import HexBallot from './HexBallot.vue'
import HexCycle from './HexCycle.vue'
import HexIntro from './HexIntro.vue'
import HexCatalog from './HexCatalog.vue'
import PrismChoice from './PrismChoice.vue'
import {
  connect, rejoin, loginError, table as t, status, toast, notify, rounds, send, sound, effect, motion,
  mine, ownQQ, people, ranking, tipRanking, avatarStyle, fmt, signed, averageScore, independent, changeAccount, chat, listening, remote, invitation, reaction, seconds, redraw, choosing
} from './game'

const panel = ref('')
const rankTab = ref<'score'|'tips'>('score')
const rankedPlayers = computed(()=>{
  const rows = rankTab.value==='tips'
    ? (tipRanking.value ?? []).map(p=>({...p, count:`${p.times} 次`, value:`${fmt(p.sent)} 筹码`}))
    : ranking.value.map(p=>({...p, count:`${p.hands} 场`, value:signed(p.score)}))
  return rows.map(row=>{
    const seat = people.value.find(player=>player.id===row.id)
    return seat ? {...row, frame:seat.frame, diamonds:seat.diamonds} : row
  })
})
function switchRankTab(){
  rankTab.value = rankTab.value==='score' ? 'tips' : 'score'
  document.getElementById(`rank-${rankTab.value}`)?.focus()
}
const board = ref<InstanceType<typeof Board>>()
const name = ref('')
const avatar = ref(0)
const expanded = ref(0)
const bots = computed(()=>people.value.filter(p=>p.bot))
const opening = computed(()=>t.value?.phase==='opening')
const playing = computed(()=>opening.value||t.value?.phase==='play'||t.value?.phase==='result')
const full = computed(()=>!t.value?.seats.includes(null))
const canAdd = computed(()=>!full.value && mine.value && !t.value?.hexActive)
const chatOpen = ref(false)
const showChat = computed(()=>!!t.value?.me.member && playing.value && !opening.value && !!chat.value.length)
const chatTitle = computed(()=>showChat.value?(chatOpen.value?'收起群聊':'展开群聊'):listening.value?'等待群消息':'群聊暂未连接，可继续游戏')
watch(showChat, visible=>{ if(!visible) chatOpen.value = false })
watch(status, value=>{ if(value==='removed') panel.value='' })
function toggleChat(){
  if (!chat.value.length) return notify(chatTitle.value)
  chatOpen.value = !chatOpen.value
}
function switchPlayer(){
  open('')
  changeAccount()
}
const link = ref('')
const url = computed(()=>link.value || location.origin + '/')
async function inviteLink(){
  link.value = await invitation()
}
const titles:Record<string,string> = {
  frames:'头像框', profile:'个人资料', invite:'邀请入桌', bots:'管理陪练', settings:'牌桌设置',
  ranking:'排行榜', history:'牌局记录', guide:'牌型大小', events:'牌桌动态'
}
const guide = [
  ['同花顺','As Ks Qs Js Ts'],['四条','Kh Kc Ks Kd 3c'],['葫芦','Qh Qc Qs 7d 7c'],
  ['同花','Ad Jd 8d 6d 2d'],['顺子','9s 8h 7c 6h 5d'],['三条','8h 8s 8c 6s 3c'],
  ['两对','Ad Ac 6s 6h 3h'],['一对','Jh Jc 8c 5s 3d'],['高牌','As Jd 8c 5h 3d']
]
function open(key:string){
  if(key && key!=='catalog' && t.value?.watchOnly) return
  chatOpen.value = false
  if (key==='invite') void inviteLink()
  if (key==='ranking') rankTab.value='score'
  if (key==='profile' && t.value) {
    name.value=t.value.me.name
    avatar.value=t.value.me.avatar
  }
  if (key==='history'||key==='ranking') {
    expanded.value=0
    send(key)
  }
  panel.value=key
}
function edit(){
  if(!name.value.trim()) return notify('请先填写昵称')
  send('edit',{name:name.value.trim(), avatar:avatar.value})
  open('')
}
function toggleSound(){
  sound.value=!sound.value
  localStorage.setItem('qqpoker.sound',sound.value?'on':'off')
  if(sound.value) effect('turn')
}
function toggleMotion(){
  motion.value=!motion.value
  localStorage.setItem('qqpoker.motion',motion.value?'on':'off')
}
async function copy(){
  const wasPublic = !!link.value
  await inviteLink()
  if (wasPublic && !link.value) return notify('正在更新好友链接，请稍后重试')
  try {
    await navigator.clipboard.writeText(url.value)
    notify(link.value?'已复制好友邀请链接':'已复制本机链接')
  }catch{notify('请选中地址复制')}
}
function addBot(){
  send('addBot')
  open('')
}
const clock = (time:number)=>new Date(time*1000).toLocaleTimeString('zh-CN',{hour12:false})
const when = (d:string)=>new Date(d).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})
watch(()=>t.value?.phase, phase=>{
  if (t.value?.hexVote || phase==='intro' || phase==='opening') open('')
  if (phase==='result'&&!t.value?.watchOnly&&['history','ranking'].includes(panel.value)) send(panel.value)
})
watch(()=>t.value?.actor, actor=>{
  if (panel.value==='catalog' && actor && actor===t.value?.me.id) open('')
})
watch(()=>t.value?.hex?.fate?.max!=null, choosing=>{
  if (choosing) open('')
})
watch(()=>t.value?.settlementVersion, ()=>{
  if(panel.value==='ranking' && !t.value?.watchOnly) send('ranking')
})
watch(reaction,event=>{
  if(event?.item==='tip' && panel.value==='ranking') send('ranking')
})
watch(()=>t.value?.watchOnly, (watching, wasWatching)=>{
  if(watching) panel.value=''
  if(wasWatching && watching===false && mine.value?.active){
    chatOpen.value=false
  }
})
onMounted(()=>{
  window.addEventListener('keydown',e=>{ if(e.key==='Escape') open('') })
  connect()
})
</script>

<template>
  <main class="app" :class="{'no-motion':!motion, playing, hex:!!t?.hex}">
    <Entry v-if="status==='entry'"/>
    <header v-if="t">
      <div class="identity">
        <div class="brand"><img src="/mark.svg" alt=""/><strong>QQ<span>Poker</span></strong></div>
        <div class="connection" :class="{warn:status!=='online'}"><i/>{{status==='online'?'已连接':'连接中'}}</div>
      </div>
      <div v-if="t" class="info">
        <span class="blind"><i class="chip gold"/>盲注 <b>{{t.blinds.join(' / ')}}</b></span>
        <span><Users :size="17"/><b>{{people.length}} <i>/ {{t.seats.length}}</i></b></span>
        <span v-if="playing" class="number"><Layers3 :size="16"/>第 {{ t.hand }} 手</span>
        <button v-if="t.canRequestHexVote || t.hexVotePending" class="mode-vote"
          :disabled="!t.canRequestHexVote || status!=='online'" aria-live="polite"
          :title="`${playing?'本手结算后':'现在'}投票切换至${t.hexActive?'普通德州':'海克斯模式'}`"
          @click="send('requestHexVote',{hand:t.hand, target:!t.hexActive})">
          <Clock3 v-if="t.hexVotePending" :size="16"/><Vote v-else :size="16"/>
          {{t.hexVotePending?'结算后投票':t.hexActive?'投票回普通':'投票开海克斯'}}
        </button>
      </div>
      <nav :inert="opening">
        <button class="catalog-button" title="海克斯图鉴" aria-label="海克斯图鉴" aria-haspopup="dialog"
          @click="open('catalog')"><BookOpenText aria-hidden="true"/><b><span>海克斯</span>图鉴</b></button>
        <button v-if="!t.watchOnly && !t.me.member && !mine?.active" class="member-login" title="使用 QQ 号入桌" aria-label="使用 QQ 号入桌" @click="switchPlayer">QQ<span>入桌</span></button>
        <button v-if="t.me.member && playing" class="chat-button" :class="{live:listening, unread:chat.length&&!chatOpen}"
          :title="chatTitle" aria-label="群聊" :aria-expanded="chatOpen" @click="toggleChat"><MessagesSquare/></button>
        <template v-if="!t.watchOnly">
          <button @click="open('history')" aria-label="牌局记录"><History/><span>牌局记录</span></button>
          <button @click="open('ranking')" aria-label="排行榜"><Trophy/><span>排行榜</span></button>
          <span class="divider"></span>
        </template>
        <button v-else-if="!mine && !t.queue" @click="switchPlayer" aria-label="切换账号"><Users/><span>切换账号</span></button>
        <button class="circle" @click="toggleSound" :aria-label="sound?'关闭音效':'开启音效'" :title="sound?'关闭音效':'开启音效'">
          <Volume2 v-if="sound"/><VolumeX v-else/>
        </button>
        <button v-if="!t.watchOnly" class="circle" @click="open('settings')" aria-label="设置" title="设置"><Settings/></button>
      </nav>
    </header>

    <div class="arena" v-if="t" :class="{'with-cycle':t.hexCycle}">
      <HexCycle v-if="t.hexCycle" :cycle="t.hexCycle" :active="!!t.hex" :playing="t.phase==='play'"/>
      <Board ref="board" :t="t" @open="open"/>
    </div>
    <GroupChat v-if="showChat" v-model:expanded="chatOpen"/>
    <footer v-if="t">
      <button class="feed" :disabled="t.watchOnly || opening" @click="open('events')" aria-label="牌桌动态">
        <Activity/><strong>牌桌动态</strong><span class="divider"></span>
        <span class="last">{{board?.resolving?'正在摊牌…':t.events.at(-1)?.text||'等待开局'}}</span><ChevronRight v-if="!t.watchOnly" :size="16"/>
      </button>
      <div class="decisions" v-if="opening">
        <template v-if="t.hex?.id==='refresh' && mine?.redraw==='pending'">
          <span class="turn-message">刷新两张或保留 · {{seconds}}s</span>
          <button class="secondary" :disabled="choosing || !seconds" @click="redraw(false)">保留手牌</button>
        </template>
        <span class="turn-message" v-else-if="t.paused">牌桌暂停</span>
        <span class="turn-message" v-else-if="t.hex?.id==='refresh'">{{mine?.redraw==='used'?'已刷新':mine?.redraw==='kept'?'已保留':'等待换牌'}} · {{seconds}}s</span>
        <span class="turn-message" v-else-if="t.hex?.id==='prism'">{{mine?.redraw==='used'?'已刷新一张':mine?.redraw==='pending'?'选择一张手牌':'等待选牌'}} · {{seconds}}s</span>
        <span class="turn-message" v-else>即将开始下注 · {{seconds}}s</span>
      </div>
      <div v-else-if="board?.resolving" class="turn-message">正在结算…</div>
      <Actions v-else-if="playing"/>
      <div class="tools" v-else-if="!t.watchOnly && !mine?.away">
        <button @click="open('guide')"><BookOpen/>牌型说明</button>
        <button v-if="bots.length" @click="open('bots')"><Bot/>管理陪练</button>
        <button v-if="mine" @click="send('leave')"><LogOut/>离开座位</button>
        <button v-else @click="send(t.queue?'leave':'join')"><Armchair/>{{t.queue?'取消候补':'入座'}}</button>
      </div>
    </footer>
    <HexCatalog v-if="panel==='catalog' && t && status==='online'" :current="t.hex" @close="open('')"/>
    <Transition name="veil">
      <div class="overlay" v-if="panel && panel!=='catalog' && t" @click.self="open('')">
        <section class="dialog" role="dialog" aria-modal="true" :aria-label="titles[panel]" :key="panel">
          <div class="dialog-title">
            <h2>{{ titles[panel] }}</h2><button aria-label="关闭" @click="open('')"><X/></button>
          </div>
          <template v-if="panel==='ranking'">
            <div class="rank-tabs" role="tablist" aria-label="排行榜类型">
              <button v-for="tab in (['score','tips'] as const)" :key="tab" :id="`rank-${tab}`"
                role="tab" aria-controls="rank-list" :aria-selected="rankTab===tab" :tabindex="rankTab===tab?0:-1"
                @click="rankTab=tab" @keydown.left.prevent="switchRankTab" @keydown.right.prevent="switchRankTab">
                <Trophy v-if="tab==='score'" :size="18"/><GiftIcon v-else item="tip"/>
                {{tab==='score'?'得分榜':'打赏榜'}}
              </button>
            </div>
            <div class="scroll rank-list" id="rank-list" role="tabpanel" :aria-labelledby="`rank-${rankTab}`" :key="rankTab" tabindex="0">
              <div v-if="!tipRanking && rankTab==='tips'" class="blank"><GiftIcon item="tip"/>牌桌服务更新后可查看打赏榜</div>
              <div class="blank" v-else-if="!rankedPlayers.length">
                <template v-if="rankTab==='tips'"><GiftIcon item="tip"/>还没有人送出红包</template>
                <template v-else><Trophy/>打完第一手后查看排名</template>
              </div>
              <div v-for="(p,i) in rankedPlayers" :key="p.id" class="row">
                <strong class="value">{{i+1}}</strong><Avatar :avatar="p.avatar" :photo="p.photo" :frame="p.frame" :diamonds="p.diamonds"/><b class="clip-name">{{p.name}}</b>
                <small>{{p.count}}</small><strong class="push" :class="{value:rankTab==='tips',plus:rankTab==='score'&&p.score>0}">{{p.value}}</strong>
              </div>
              <p v-if="tipRanking" class="hint">{{rankTab==='tips'?'按本期累计送出的筹码排名，收到的红包不抵扣。':'只统计本期牌局得分和场次，个人资料保留总成绩。'}}</p>
              <p v-else class="hint">当前牌桌仍使用旧版计分，服务更新后会自动校正红包收支。</p>
            </div>
          </template>
          <div class="scroll" v-else>
            <template v-if="panel==='invite'">
              <p v-if="link">把完整链接发给群里的朋友，输入 QQ 号即可加入这一桌。</p>
              <p v-else>当前仅限本机访问。启动好友联机后，可在这里复制邀请链接。</p>
              <div class="copy"><input :aria-label="link?'好友邀请链接':'本机链接'" readonly :value="url" @focus="($event.target as HTMLInputElement).select()"/><button @click="copy"><Copy :size="16"/>复制</button></div>
              <p class="hint" v-if="link">本次联机结束后链接失效，请只发给熟悉的群友。</p>
              <a v-if="!remote" class="secondary action" href="/?guest" target="_blank" rel="noopener" @click="open('')"><ExternalLink/>本机另开游客窗口</a>
              <button v-if="canAdd" class="wide secondary" @click="addBot"><Bot/>添加一位陪练</button>
              <button v-if="bots.length" class="row full" @click="open('bots')">管理陪练<ChevronRight/></button>
            </template>
            <FramePicker v-else-if="panel==='frames' && t.framePrices" :table="t"/>
            <template v-else-if="panel==='profile'">
              <div v-if="t.me.member" class="member-profile">
                <Avatar :avatar="t.me.avatar" :photo="t.me.photo" :frame="t.me.frame" :diamonds="t.me.diamonds"/>
                <strong>{{t.me.name}}</strong>
                <small>QQ {{ownQQ}} · 群名片与头像已同步</small>
              </div>
              <div class="stats">
                <span>总场数<b>{{fmt(t.me.hands)}}</b></span><span>总得分<b>{{signed(t.me.score)}}</b></span>
                <span>场均收益<b>{{averageScore(t.me.average)}}</b></span><span>平均回报率<b>{{t.me.rate.toFixed(2)}}%</b></span>
              </div>
              <p class="hint"><strong>可用钻石 {{fmt(t.me.diamonds ?? 0)}} 颗</strong> · 每周日北京时间 10:00，每满 10,000 筹码兑换 1 颗钻石，随后所有账户筹码重置为 5,000，欠款清零。</p>
              <p class="hint">共获胜 {{fmt(t.me.wins)}} 场。翻出公牌并结算计一场，翻牌前结束只计得分。平均回报率按每场投入 ÷ 净得分取平均，零分算 0%。</p>
              <form v-if="!t.me.member" @submit.prevent="edit">
                <label for="name">昵称</label>
                <input id="name" type="text" maxlength="10" v-model="name" placeholder="输入你的昵称" autocomplete="off"/>
                <label>选择头像</label>
                <div class="avatars">
                  <button type="button" v-for="n in 9" :key="n" :aria-label="`头像 ${n}`" class="avatar" :class="{selected:avatar===n-1}"
                    :style="avatarStyle(n-1)" @click="avatar=n-1"><Check v-if="avatar===n-1"/></button>
                </div>
                <button class="primary wide" type="submit">保存资料</button>
              </form>
              <button class="secondary wide" :disabled="!!mine?.active" @click="switchPlayer">
                {{t.me.member?'切换账号':'使用 QQ 号入桌'}}
              </button>
              <p v-if="mine?.active" class="hint">本手结束并离座后可以切换账号。</p>
            </template>
            <template v-else-if="panel==='bots'">
              <div v-for="b in bots" :key="b.id" class="row">
                <Avatar :avatar="b.avatar" :frame="b.frame"/><strong>{{b.name}}</strong><span class="value">{{fmt(b.stack)}}</span>
                <button class="push" :disabled="b.leaving||!mine" @click="send('removeBot',{id:b.id})">
                  <Minus v-if="!b.leaving" :size="16"/>{{b.leaving?'本手后离座':'移除'}}
                </button>
              </div>
              <p class="hint">陪练只参与对局，不上排行榜。真人满座时，陪练会在本手结束后让座。</p>
              <button class="wide primary" :disabled="!canAdd" @click="addBot"><Plus/>添加陪练</button>
            </template>
            <template v-else-if="panel==='settings'">
              <button class="row full" @click="open('profile')"><Avatar :avatar="t.me.avatar" :photo="t.me.photo" :frame="t.me.frame" :diamonds="t.me.diamonds"/><b class="clip-name">{{t.me.name}}</b><ChevronRight/></button>
              <button class="row full" :disabled="!!mine?.active" @click="switchPlayer"><Users/>{{t.me.member?'切换账号':'使用 QQ 号入桌'}}<ChevronRight/></button>
              <div class="row"><span>游戏音效</span><button class="toggle" :class="{on:sound}" @click="toggleSound" aria-label="游戏音效" role="switch" :aria-checked="sound"/></div>
              <div class="row"><span>牌桌动画</span><button class="toggle" :class="{on:motion}" @click="toggleMotion" aria-label="牌桌动画" role="switch" :aria-checked="motion"/></div>
              <button v-if="!mine?.away" class="row full" @click="open('invite')"><UserPlus/>邀请入桌<ChevronRight/></button>
              <button v-if="!mine?.away && !t.hexActive" class="row full" @click="open('bots')"><Bot/>管理陪练<ChevronRight/></button>
              <button class="row full" @click="open('guide')"><BookOpen/>牌型说明<ChevronRight/></button>
              <button v-if="mine?.away || (mine?.active && !mine.leaving && t.me.stack>0)" class="row full away-option"
                @click="send(mine.away?'resume':'away'); open('')"><Coffee/>
                <span>{{mine.away?'返回对局':'暂离托管'}}<small>保留座位，每手自动弃牌，正常扣盲注</small></span><ChevronRight/>
              </button>
              <button class="row full" @click="send(mine&&!mine.leaving||t.queue?'leave':'join'); open('')"><LogOut/>
                {{mine?.leaving?'取消离座':mine?(mine.active?'本手后离座':'离开座位'):t.queue?'取消候补':'加入牌桌'}}<ChevronRight/></button>
              <p class="hint">{{t.me.member?'QQ 群成员 · 开局后可查看群消息':independent?'临时玩家 · 关闭此窗口后身份失效':'游客 · 档案保存在当前浏览器和本机'}}<br/>{{t.hex?.id==='wealth'&&t.phase==='play'?'本手最多投入':'每手最多投入'}} {{fmt(t.handCap)}}（含盲注）· 每次行动 {{t.turnSeconds}} 秒 · 超时自动过牌或弃牌</p>
            </template>
            <template v-else-if="panel==='events'">
              <div class="row log" v-for="e in [...t.events].reverse()" :key="e.id" :class="e.kind"><time>{{clock(e.time)}}</time>{{e.text}}</div>
            </template>
            <template v-else-if="panel==='history'">
              <div class="blank" v-if="!rounds.length"><History/>还没有完成的牌局</div>
              <div v-for="r in rounds" :key="r.hand" class="round">
                <button class="row full" @click="expanded=expanded===r.hand?0:r.hand">
                  <span>第 {{r.hand}} 手<small v-if="r.hex" class="hex-history">{{r.hex.title}}</small></span><div class="tiny"><Card v-for="(c,k) in r.mine" :key="k" :code="c"/></div>
                  <time>{{when(r.date)}}</time><b :class="r.delta>=0?'plus':'minus'">{{signed(r.delta)}}</b><ChevronDown :size="16"/>
                </button>
                <div class="details" v-if="expanded===r.hand">
                  <div class="tiny" v-if="r.board.length"><Card v-for="(c,k) in r.board" :key="k" :code="c"/></div>
                  <div class="row" v-for="p in r.results" :key="p.id"><bdi>{{p.name}}</bdi>
                    <div class="tiny"><Card v-for="(c,k) in p.cards" :key="k" :code="c"/></div>
                    <span v-if="p.rank" class="rank">{{p.rank}}</span><b class="push">{{signed(p.delta)}}
                      <small v-if="p.bonus" class="hex-history">{{p.bonus>0?'含加成':'含额外扣除'}} {{signed(p.bonus)}}</small>
                      <small v-if="p.covered" class="hex-history">系统垫付 {{fmt(p.covered)}}</small>
                      <small v-if="p.refund" class="hex-history">另返 {{signed(p.refund)}}</small>
                      <small v-if="p.snowReward" class="hex-history">互动另得 {{signed(p.snowReward)}}</small>
                      <small v-if="p.dualReward" class="hex-history">公牌奖励 {{signed(p.dualReward)}}</small>
                      <small v-if="p.fatePaid" class="hex-history">命运投注 −{{fmt(p.fatePaid)}}</small>
                    </b>
                  </div>
                  <div class="detail-log" v-for="(line,j) in r.log" :key="j">{{ line }}</div>
                </div>
              </div>
            </template>
            <template v-else-if="panel==='guide'">
              <p class="hint">从强到弱排列。{{t.hex?.id==='giant'?'三张手牌最多用两张，也可以只用公共牌。':'用两张手牌与公共牌组合。'}}自动取其中最强的五张。</p>
              <div v-for="([label,cards],i) in guide" :key="label" class="row">
                <small>{{i+1}}</small><b>{{label}}</b>
                <div class="tiny push"><Card v-for="c in cards.split(' ')" :key="c" :code="c"/></div>
              </div>
            </template>
          </div>
        </section>
      </div>
    </Transition>
    <div class="overlay" v-if="status!=='online' && status!=='entry'">
      <div class="reconnect" v-if="status==='removed'">
        <Radio/>{{ loginError }}
        <button class="primary" @click="rejoin"><RefreshCw/>重新入桌</button>
        <button class="secondary" @click="switchPlayer">切换账号</button>
      </div>
      <div class="reconnect" v-else-if="status==='taken'">
        <Radio/>这个玩家正在另一个窗口使用
        <button class="primary" @click="connect()"><RefreshCw/>切回此窗口</button>
        <button class="secondary" @click="switchPlayer">切换账号</button>
      </div>
      <div class="reconnect" v-else><RefreshCw class="spin"/>{{t?'正在恢复连接…':'正在连接牌桌…'}}</div>
    </div>
    <HexBallot v-if="t?.hexVote && status==='online'" :key="t.hexVote.id" :vote="t.hexVote"/>
    <HexIntro v-if="t?.phase==='intro' && t.hex && status==='online'" :hex="t.hex"/>
    <PrismChoice v-if="opening && t?.hex?.id==='prism' && status==='online' && !t.watchOnly
      && mine?.redraw==='pending' && !mine.away && mine.cards?.length===2"
      :key="t.hand" :title="t.hex.title" :cards="mine.cards"/>
    <Transition name="veil"><div v-if="toast" role="status" class="toast">{{toast}}</div></Transition>
  </main>
</template>
