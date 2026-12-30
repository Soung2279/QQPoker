<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { ChevronDown, MessagesSquare } from 'lucide-vue-next'
import { chat, listening, motion, table } from './game'
import Avatar from './Avatar.vue'

const expanded = defineModel<boolean>('expanded', {required:true})
const list = ref<HTMLElement>()
const width = ref(200)
const rows = ref(3)
const cursor = ref(0)
let following = true
let timer = 0
const clock = new Intl.DateTimeFormat('zh-CN',{timeStyle:'medium',hour12:false})
const preview = computed(()=>{
  const items = chat.value.slice(-3)
  const visible = Math.min(rows.value,items.length)
  return Array.from({length:visible},(_,i)=>{
    const index = cursor.value + items.length-visible+i
    const item = items[index%items.length]
    // The returning line enters at the bottom instead of crossing the other rows.
    return {...item, key:`${item.id}:${Math.floor(index/items.length)}`}
  })
})

// Use the gap to the right of the bottom two players, including their action tags.
function measure(){
  const arena = document.querySelector('.arena')?.getBoundingClientRect()
  if(!arena) return
  const right = arena.right - 12
  const boxes = [...document.querySelectorAll('.s0, .s8')].flatMap(seat =>
    [...seat.querySelectorAll('.player,.seat-label,.pocket,.empty')].map(el=>el.getBoundingClientRect()))
  for(let n=3;n>=1;n--){
    const top = arena.bottom - 12 - 30*n
    const left = Math.max(arena.left, ...boxes.filter(b=>b.bottom>top && b.width).map(b=>b.right))
    const space = Math.floor(right-left-7)
    if(space >= 155 || n===1){
      rows.value = n
      width.value = Math.max(72, Math.min(space, Math.max(160,Math.min(292,arena.width*.19))))
      return
    }
  }
}
function follow(){
  if (list.value && following) list.value.scrollTop = list.value.scrollHeight
}
function position(){
  const el = list.value
  if(el) following = el.scrollHeight - el.clientHeight - el.scrollTop < 30
}
function outside(e:PointerEvent){
  if(!(e.target as Element).closest('.chat-history,.chat-button')) expanded.value = false
}
function rotate(){
  clearInterval(timer)
  cursor.value = 0
  if(!expanded.value && motion.value && chat.value.length>1)
    timer = window.setInterval(()=>cursor.value++, 4200)
}
const resize = new ResizeObserver(measure)
onMounted(()=>{
  const arena = document.querySelector('.arena')
  if(arena) resize.observe(arena)
  document.addEventListener('pointerdown',outside)
  measure()
  rotate()
})
onUnmounted(()=>{
  clearInterval(timer)
  resize.disconnect()
  document.removeEventListener('pointerdown',outside)
})
watch(table,measure,{flush:'post'})
watch([chat,expanded,motion],rotate)
watch(expanded,()=>{ following = true; follow() },{flush:'post'})
watch(chat,follow,{flush:'post'})
</script>

<template>
  <button v-if="!expanded" class="chat-preview" :style="{width:width+'px'}"
    aria-label="展开群聊" @click="expanded=true">
    <TransitionGroup name="roll">
      <span class="snippet" v-for="item in preview" :key="item.key">
        <Avatar :photo="item.photo"/><span dir="auto">{{item.text}}</span>
      </span>
    </TransitionGroup>
  </button>
  <aside v-else class="chat-history" aria-label="QQ 群消息">
    <button class="chat-top" @click="expanded=false" aria-label="收起群聊">
      <MessagesSquare :size="18"/>群聊
      <small>{{listening ? '最近 30 条 · 只读' : '正在重连'}}</small><ChevronDown :size="19"/>
    </button>
    <div ref="list" class="chat-log" role="log" tabindex="0" @scroll="position">
      <div v-for="item in chat" :key="item.id" class="line-item">
        <Avatar :photo="item.photo"/>
        <div>
          <strong dir="auto">{{item.name}}</strong>
          <p dir="auto">{{item.text}}</p>
          <time>{{clock.format(item.time*1000)}}</time>
        </div>
      </div>
    </div>
  </aside>
</template>

<style scoped>
.chat-preview,.chat-history{position:absolute;right:12px;bottom:calc(var(--foot) + 9px + env(safe-area-inset-bottom));z-index:4}
.chat-preview{align-items:stretch;flex-direction:column;gap:4px;overflow:hidden;padding:2px 0;max-height:90px;
  border-radius:15px;background:transparent;text-align:left}
.snippet{display:flex;align-items:center;gap:7px;height:26px;padding:2px 7px 2px 3px;border-radius:14px;
  background:linear-gradient(90deg,#03172db8,#06193265 80%,transparent);text-shadow:0 1px 3px #010818;
  color:#f4f8ff;font-size:13px;line-height:22px}
.snippet .avatar{width:22px;box-shadow:0 0 0 1px #dbf6ff42}
.snippet>span:last-child{overflow:hidden;text-overflow:ellipsis}
.roll-enter-active,.roll-move{transition:transform .35s ease-out,opacity .25s}
.roll-enter-from{opacity:0;transform:translateY(30px)}
.roll-leave-active{display:none}
.chat-history{display:flex;flex-direction:column;width:min(330px,92vw);max-height:min(55dvh,510px);
  border-radius:17px;overflow:hidden;background:#081c30ed;backdrop-filter:blur(18px);border:1px solid #b1cfeb38;
  box-shadow:0 8px 40px #010d2066;animation:appear .18s ease-out}
.chat-top{flex:none;padding:12px 15px;border-bottom:1px solid #a9d9ff20;font-weight:600}
.chat-top svg:first-child{color:#8aecce}
.chat-top small{font-size:12px;font-weight:400;margin-right:auto}
.chat-log{overflow:auto;overscroll-behavior:contain;padding:15px;scrollbar-width:thin;scrollbar-color:#628197 transparent}
.line-item{display:flex;gap:10px;align-items:flex-start}
.line-item+.line-item{margin-top:14px}
.line-item .avatar{width:34px;box-shadow:0 0 0 1px #aacde644}
.line-item>div{min-width:0;overflow-wrap:anywhere}
.line-item strong{display:block;font-size:13px;color:#99dfd6}
.line-item p{margin:4px 0;white-space:pre-wrap;color:#f3f7ff;font-size:14px;line-height:1.5}
.line-item time{display:block;font-size:11px;font-variant-numeric:tabular-nums}
@media(max-width:760px){
  .chat-history{max-height:49dvh}
  .snippet{gap:5px;font-size:12px;padding-right:3px}
}
</style>
