<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ArrowUp, Minus, Plus, X, Armchair, Eye } from 'lucide-vue-next'
import RefillAction from './RefillAction.vue'
import { table, mine, seconds, remaining, send, fmt, status, notify } from './game'

const opened = ref(false)
const pending = ref(false)
const value = ref(0)
const legal = computed(()=>table.value?.legal)
const fate = computed(()=>{
  const round = table.value?.hex?.fate
  if (round?.max == null || round.done || !round.target) return
  return {max:round.max, gap:round.target-round.total, goal:['两张字母牌','一对','三张同花色','三条'][round.level]}
})
const stake = ref('')
const validStake = computed(()=>/^[0-9]+$/.test(stake.value) && +stake.value>0 && +stake.value<=(fate.value?.max ?? 0))
const min = computed(()=>legal.value?.min ?? 0)
const max = computed(()=>legal.value?.max ?? 0)
const canRaise = computed(()=>!!min.value && !!max.value)
const clamp = (n:number)=>Math.min(max.value, Math.max(min.value, Math.round(n)))
const shortcuts = computed(()=>{
  const pot = (table.value?.pot || 0) + (legal.value?.call || 0)
  return [ ['半池',.5], ['3/4 池',.75], ['满池',1], ['全下',Infinity] ].map(([label, size]) =>
    ({label, amount:clamp((legal.value?.matched || 0) + pot * Number(size))}))
})
watch(()=>[table.value?.hand,table.value?.version,status.value,!!legal.value].join(':'),()=>{
  opened.value = pending.value = false
  value.value = min.value
  stake.value = ''
},{immediate:true})
function move(action:string, amount?:number) {
  if ((!legal.value && !fate.value) || pending.value || status.value!=='online' || !seconds.value) return
  if(action==='invest' && !validStake.value) return
  if(action==='raise' && (!Number.isInteger(value.value) || value.value<min.value || value.value>max.value)){
    return notify(`请输入 ${min.value} 至 ${max.value} 的整数`)
  }
  pending.value = true
  send('move',{move:action,hand:table.value!.hand,version:table.value!.version,amount:action==='raise'?value.value:amount})
  setTimeout(()=>pending.value=false, 850)
  opened.value = false
}
</script>
<template>
  <div class="decisions" v-if="table">
    <div v-if="!table.paused && (legal || fate)" class="turn-progress" role="progressbar" aria-label="剩余思考时间"
      :aria-valuemax="table.turnSeconds" :aria-valuenow="Math.min(seconds,table.turnSeconds)"
      :class="{urgent:seconds<=5, warning:seconds<=10}">
      <div :key="`${table.hand}-${table.version}`"
        :style="{transform:`scaleX(${Math.min(1,remaining/table.turnSeconds)})`}"/>
    </div>
    <template v-if="mine?.away">
      <span class="turn-message">{{table.paused?'牌桌暂停':'托管中 · 照扣盲注'}}</span>
      <button class="primary" @click="send('resume')"><Armchair/>返回对局</button>
    </template>
    <form v-else-if="fate" class="fate-actions" aria-label="命运投注" @submit.prevent="move('invest',+stake)">
      <div id="fate-note">
        <b>{{fate.max?`最多投 ${fmt(fate.max)}`:'余额不足'}}</b>
        <span>直接扣余额 · 不进底池</span>
      </div>
      <button type="button" class="secondary" :disabled="pending" @click="move('pass')">不投注</button>
      <input v-model="stake" type="text" inputmode="numeric" autocomplete="off" placeholder="金额"
        :disabled="pending || !fate.max" aria-label="命运投注金额" aria-describedby="fate-note" :aria-invalid="!!stake && !validStake"/>
      <button type="submit" class="call" :disabled="pending || !validStake">投注</button>
      <button type="button" class="primary" :disabled="pending || fate.gap>fate.max"
        :aria-label="`补 ${fmt(fate.gap)} 到下一档：${fate.goal}`" @click="move('fill')">
        补 {{fmt(fate.gap)}}<small>{{fate.goal}}</small>
      </button>
    </form>
    <template v-else-if="legal">
      <div class="raise-box" v-if="opened">
        <div><strong>{{legal.matched?'加注到':'下注'}} · {{ Math.min(seconds,table.turnSeconds) }}s</strong><button aria-label="关闭加注" @click="opened=false"><X/></button></div>
        <div class="presets"><button v-for="item in shortcuts" :key="item.label" :class="{chosen:item.amount===value}" @click="value=item.amount">{{item.label}}</button></div>
        <div class="stepper">
          <button @click="value=clamp(value-10)" aria-label="减少 10"><Minus/></button>
          <input type="number" aria-label="下注金额" inputmode="numeric" v-model.number="value" :min="min" :max="max"/>
          <button @click="value=clamp(value+10)" aria-label="增加 10"><Plus/></button>
        </div>
        <input type="range" aria-label="调整下注" v-model.number="value" :min="min" :max="max"/>
        <div class="bounds"><span>{{fmt(min)}}</span><span>{{fmt(max)}}</span></div>
      </div>
      <button class="fold" :disabled="pending||!legal.fold" @click="move('fold')">弃牌</button>
      <button class="call" :disabled="pending" @click="move('call')">{{legal.call?(legal.call===mine?.available?'全下 ':'跟注 ')+fmt(legal.call):'过牌'}}</button>
      <button class="primary" :disabled="pending||!canRaise" @click="opened?move('raise'):opened=true">
        <template v-if="opened">确认 {{fmt(value||0)}}</template>
        <template v-else>{{legal.matched?'加注':'下注'}}<ArrowUp :size="17"/></template>
      </button>
    </template>
    <RefillAction v-else-if="table.refillsLeft!==null"/>
    <div v-else-if="table.watchOnly && (mine || table.queue)" class="watch-status" role="status">
      <Eye :size="18"/>
      <span v-if="table.queue">观战中 · 候补第 {{table.queue}} 位</span>
      <span v-else>本轮观战 · 下一手自动加入</span>
    </div>
    <button v-else-if="!mine||mine.leaving" class="primary" @click="send('join')">
      <Armchair/>{{mine?.leaving?'取消离座':'回到牌桌'}}
    </button>
    <div v-else class="turn-message">
      {{table.phase==='result'?`本手已结束 · ${seconds}s`:!mine.active?'等待下一手…':mine.folded?'已弃牌 · 观战中':`等待 ${table.seats.find(p=>p?.id===table?.actor)?.name} 行动`}}
    </div>
  </div>
</template>
