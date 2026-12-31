<script setup lang="ts">
import { computed, ref } from 'vue'
import { Check, Gem } from 'lucide-vue-next'
import Avatar from './Avatar.vue'
import { fmt, send, status, type Frame, type Snapshot } from './game'

const props = defineProps<{table: Snapshot}>()
const frames: {id: Frame; name: string}[] = [
  {id:'base', name:'无框'},
  {id:'low', name:'冰蓝银边'},
  {id:'medium', name:'翡翠金翼'},
  {id:'high', name:'紫金皇冠'},
  {id:'gilt', name:'幻彩鎏金'},
]
const current = computed(()=>props.table.me.frame ?? 'base')
const selected = ref<Frame>(current.value)
const balance = computed(()=>props.table.me.diamonds ?? 0)
const owned = (id: Frame)=>id==='base' || props.table.ownedFrames?.includes(id)
const price = (id: Frame)=> id==='base' ? 0 : props.table.framePrices?.[id]
const available = computed(()=>frames.filter(item=>price(item.id)!=null))
const cost = computed(()=>owned(selected.value) ? 0 : price(selected.value))
const equipped = computed(()=>selected.value===current.value)
function apply(){
  send(owned(selected.value) ? 'equipFrame' : 'redeemFrame', {frame:selected.value})
}
</script>

<template>
  <div class="wallet">可用钻石 <strong><Gem :size="17"/>{{fmt(balance)}}</strong></div>
  <div class="choices">
    <button v-for="item in available" :key="item.id" :aria-pressed="selected===item.id" :class="{gilt:item.id==='gilt'}"
      :aria-label="item.name" @click="selected=item.id">
      <Check v-if="selected===item.id" class="mark" :size="16"/>
      <Avatar :avatar="table.me.avatar" :photo="table.me.photo" :frame="item.id"/>
      <b>{{item.name}}<span v-if="item.id==='gilt'" class="tier">最高档</span></b>
      <small v-if="current===item.id" class="used">{{item.id==='base'?'当前使用':'佩戴中'}}</small>
      <small v-else-if="owned(item.id)">已拥有</small>
      <small v-else><Gem :size="14"/>{{price(item.id)}} 颗钻石</small>
    </button>
  </div>
  <p class="hint">兑换后永久拥有，可随时免费更换。</p>
  <button class="wide primary" @click="apply"
    :disabled="equipped || table.settling || status!=='online' || cost==null || cost>balance">
    <template v-if="table.settling">钻石结算中</template>
    <template v-else-if="equipped">{{current==='base'?'当前未佩戴头像框':'当前已佩戴'}}</template>
    <template v-else-if="selected==='base'">卸下头像框</template>
    <template v-else-if="cost===0">佩戴头像框</template>
    <template v-else-if="cost && cost>balance">还差 {{cost-balance}} 颗钻石</template>
    <template v-else>花费 {{cost}} 颗钻石兑换并佩戴</template>
  </button>
</template>

<style scoped>
.wallet,.wallet strong,small{display:flex;align-items:center;gap:5px}
.wallet{justify-content:space-between;margin-bottom:12px;color:#c0d5e8}
.wallet strong,small{color:#89e6ff}
.choices{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.choices button{position:relative;flex-direction:column;gap:3px;background:#0c2139;
  padding:24px 4px 11px;border:1px solid #395571;border-radius:14px}
.choices button[aria-pressed=true]{border-color:var(--gold);background-color:#213b52;box-shadow:inset 0 0 0 1px var(--gold)}
.mark{position:absolute;right:8px;top:8px;color:var(--gold)}
.choices .avatar{width:clamp(50px,9vh,74px);margin-bottom:12px}
.choices .gilt{grid-column:1/-1;display:grid;grid-template-columns:auto auto;justify-content:center;
  padding:18px 10px;column-gap:26px;row-gap:5px;
  background-image:linear-gradient(115deg,#16d8d822,transparent 42%,#ad68ff24 79%,#ffbd6826)}
.gilt .avatar{grid-row:1/3;margin:0}
.gilt b{align-self:end;color:#ffe4a0;display:flex;align-items:center;gap:8px}
.gilt small{align-self:start}
.tier{font-size:11px;color:#482608;background:linear-gradient(120deg,#fff0b1,#ffbc64);border-radius:5px;padding:1px 5px}
@media(max-height:800px){
  .choices button:not(.gilt){padding:14px 4px 8px}
  .choices button:not(.gilt) .avatar{width:clamp(44px,7vh,53px);margin-bottom:8px}
}
@media(max-height:680px){
  .wallet{margin-bottom:6px}
  .choices{gap:6px}
  .choices button:not(.gilt){padding:11px 4px 6px;gap:2px;line-height:1.15}
  .choices button:not(.gilt) .avatar{margin-bottom:5px}
  .choices .gilt{padding-block:12px;column-gap:18px}
  .choices + .hint{margin:6px 0;line-height:1.4}
  .wide.primary{margin:4px 0}
}
.used{color:#74ebc7}
.hint{text-align:center}
</style>
