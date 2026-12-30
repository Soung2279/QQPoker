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
]
const current = computed(()=>props.table.me.frame ?? 'base')
const selected = ref<Frame>(current.value)
const balance = computed(()=>props.table.me.diamonds ?? 0)
const owned = (id: Frame)=>id==='base' || props.table.ownedFrames?.includes(id)
const price = (id: Frame)=> id==='base' ? 0 : props.table.framePrices?.[id]
const cost = computed(()=>owned(selected.value) ? 0 : price(selected.value))
const equipped = computed(()=>selected.value===current.value)
function apply(){
  send(owned(selected.value) ? 'equipFrame' : 'redeemFrame', {frame:selected.value})
}
</script>

<template>
  <div class="wallet">可用钻石 <strong><Gem :size="17"/>{{fmt(balance)}}</strong></div>
  <div class="choices">
    <button v-for="item in frames" :key="item.id" :aria-pressed="selected===item.id"
      :aria-label="item.name" @click="selected=item.id">
      <Check v-if="selected===item.id" class="mark" :size="16"/>
      <Avatar :avatar="table.me.avatar" :photo="table.me.photo" :frame="item.id"/>
      <b>{{item.name}}</b>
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
.choices button[aria-pressed=true]{border-color:var(--gold);background:#213b52;box-shadow:inset 0 0 0 1px var(--gold)}
.mark{position:absolute;right:8px;top:8px;color:var(--gold)}
.choices .avatar{width:clamp(50px,9vh,74px);margin-bottom:12px}
.used{color:#74ebc7}
.hint{text-align:center}
</style>
