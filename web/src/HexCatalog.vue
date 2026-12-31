<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { BookOpenText, X } from 'lucide-vue-next'
import { hexCatalog, seconds, table, type HexSummary } from './game'
import HexEmblem from './HexEmblem.vue'
import { legacyHexCatalog } from './legacyHexCatalog'

const props = defineProps<{current:HexSummary|null}>()
const emit = defineEmits<{close:[]}>()
const modal = ref<HTMLDialogElement>()
const entries = computed(()=>{
  const pool = hexCatalog.value ?? legacyHexCatalog
  const active = props.current
  return active ? [active,...pool.filter(item=>item.id!==active.id)] : pool
})
onMounted(()=>modal.value?.showModal())
onBeforeUnmount(()=>modal.value?.close())
</script>

<template>
  <dialog ref="modal" class="hex-catalog" aria-labelledby="catalog-title"
    @cancel.prevent="emit('close')" @click.self="emit('close')">
    <section class="dialog">
      <div class="dialog-title">
        <BookOpenText aria-hidden="true"/>
        <h2 id="catalog-title">海克斯图鉴</h2>
        <small>共 {{entries.length}} 项</small>
        <time v-if="table?.legal">轮到你 · {{Math.min(seconds,table.turnSeconds)}}s</time>
        <button aria-label="关闭" @click="emit('close')"><X :size="20"/></button>
      </div>
      <ul class="scroll" tabindex="0" autofocus aria-label="海克斯列表">
        <li v-for="item in entries" :key="item.id" :class="{current:item.id===current?.id}">
          <HexEmblem :kind="item.id"/>
          <div>
            <h3>{{item.title}}</h3>
            <span v-if="item.id===current?.id">本手生效</span>
            <p>{{item.description}}</p>
          </div>
        </li>
      </ul>
    </section>
  </dialog>
</template>

<style scoped>
.hex-catalog{padding:0;border:0;border-radius:21px;background:transparent;color:#f5f8ff;
  width:min(898px,94vw);max-width:none;max-height:none;overflow:visible}
.hex-catalog::backdrop{background:#020d20b5;backdrop-filter:blur(7px)}
.dialog{width:100%;max-height:90vh;max-height:90dvh;
  background:radial-gradient(ellipse at top left,#194167,transparent 48%),
    linear-gradient(135deg,#102741,#101e39 60%,#201d42);border-color:#5b789d}
.dialog-title{flex:none;padding:14px 18px 14px 24px}
.dialog-title>svg{color:#8beaff}
.dialog-title small{margin-right:auto;color:#b7cce2}
.dialog-title button{width:34px;height:34px;border-radius:50%;background:#ffffff0e}
time{color:#ffda8e;font-variant-numeric:tabular-nums}
.scroll{margin:0;padding:6px 22px 12px;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));
  column-gap:26px;list-style:none;overscroll-behavior:contain;outline-offset:-3px}
li{display:flex;align-items:flex-start;gap:13px;padding:14px 0;border-bottom:1px solid #b9d7ff1a}
.hex-emblem{flex:none;margin-top:4px;width:36px}
h3{display:inline;font-size:16px;font-weight:700;line-height:1.4;
  background:linear-gradient(110deg,#b9fff1,#a5daff 45%,#e6c0ff 85%,#ffcfea);background-clip:text;color:transparent}
.scroll p{margin:4px 0 0;line-height:1.55;font-size:14px;color:#ccdbed;text-wrap:balance}
li.current{grid-column:1/-1;background:linear-gradient(95deg,#40e6e61a,#a789ff12);
  border:1px solid #8edffb69;border-radius:12px;padding:12px;margin:8px 0 2px}
li span{display:inline-block;margin-left:10px;padding:1px 7px;font-size:11px;color:#92f8db;
  background:#11645e80;border:1px solid #52ead457;border-radius:12px;vertical-align:2px}
li:last-child{border-bottom-color:transparent}
@media(min-width:781px){
  li:not(.current){padding-block:clamp(7px,calc(6vh - 38px),14px)}
}
@media(max-width:780px){
  .scroll{grid-template-columns:minmax(0,1fr);padding:0 16px 10px}
  .dialog-title{padding:11px 13px 11px 17px;gap:8px}
  .dialog-title h2{font-size:18px}
  li{gap:11px}
  .hex-emblem{width:31px}
}
@media(max-width:370px){
  .dialog-title>svg{display:none}
  .dialog-title{gap:5px}
  .dialog-title small,time{font-size:12px}
}
</style>
