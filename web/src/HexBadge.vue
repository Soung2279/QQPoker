<script setup lang="ts">
import { ref, watch } from 'vue'
import { CircleAlert, X } from 'lucide-vue-next'
import type { Hex } from './game'

defineProps<{hex:Hex}>()
const trigger = ref<HTMLButtonElement>()
const panel = ref<HTMLElement>()
const expanded = ref(false)

function close(){
  expanded.value = false
  trigger.value?.focus({preventScroll:true})
}
watch(panel, (el, _, cleanup)=>{
  if (!el) return
  el.focus({preventScroll:true})
  function outside(e:PointerEvent){
    const target = e.target as Node
    if (!el?.contains(target) && !trigger.value?.contains(target)) expanded.value = false
  }
  function escape(e:KeyboardEvent){
    if (e.key==='Escape') close()
  }
  document.addEventListener('pointerdown',outside)
  document.addEventListener('keydown',escape)
  cleanup(()=>{
    document.removeEventListener('pointerdown',outside)
    document.removeEventListener('keydown',escape)
  })
})
</script>

<template>
  <button ref="trigger" class="hex-name" :aria-label="`查看${hex.title}的详细机制`" aria-haspopup="dialog"
    :aria-expanded="expanded" @click="expanded=!expanded">
    <strong>{{hex.title}}</strong>
    <CircleAlert :size="16" aria-hidden="true"/>
  </button>
  <Teleport to="body">
    <section v-if="expanded" ref="panel" role="dialog" tabindex="-1" aria-labelledby="hex-rules-title" class="hex-rules">
      <div class="heading">
        <div>
          <small>本手海克斯</small>
          <h2 id="hex-rules-title">{{hex.title}}</h2>
        </div>
        <button @click="close" aria-label="关闭机制说明"><X :size="20"/></button>
      </div>
      <p v-for="line in hex.details ?? [hex.description]" :key="line">{{line}}</p>
    </section>
  </Teleport>
</template>

<style scoped>
.hex-name{gap:6px;padding:4px 7px 4px 11px;min-height:30px;line-height:1.25;border:1px solid transparent;
  border-radius:99px;background:linear-gradient(120deg,#103551,#292354) padding-box,
  linear-gradient(115deg,#7df0f2,#9daee7 50%,#eda6ed) border-box;box-shadow:0 2px 5px #060f2f40}
.hex-name strong,h2{color:transparent;font-weight:800;
  background:linear-gradient(110deg,#fff1b4,#87fff6 31%,#a1dbff 53%,#d2b5ff 76%,#ffb5ea);background-clip:text}
.hex-name svg{color:#d2f9ff;stroke-width:2.25}
.hex-rules{position:fixed;z-index:8;inset:0 0 14vh;margin:auto;padding:19px 22px 22px;outline:none;
  width:min(390px,92vw);height:max-content;max-height:60vh;max-height:60dvh;overflow:auto;overscroll-behavior:contain;
  border-radius:18px;border:1px solid transparent;color:#e6f0ff;white-space:normal;text-align:left;
  font-size:14px;line-height:1.7;font-weight:400;letter-spacing:normal;user-select:text;
  background:radial-gradient(ellipse at left top,#1c5273,transparent 60%) padding-box,
    linear-gradient(135deg,#142445,#111833) padding-box,
    linear-gradient(125deg,#81fff0,#6271a6 55%,#e4a4fa) border-box;
  box-shadow:0 14px 48px #01091f99}
.heading{display:flex;justify-content:space-between;align-items:center;
  border-bottom:1px solid #b5deff33;padding-bottom:12px}
.heading small{color:#a7cfec;letter-spacing:.13em}
.heading h2{font-size:22px;line-height:1.4}
.heading button{height:34px;width:34px;border-radius:50%;background:#ffffff12;color:#c8e7ff}
.hex-rules p{margin-top:12px;white-space:pre-line}
@media(max-width:760px),(max-aspect-ratio:10/11){
  .hex-name{gap:4px;padding:3px 6px 3px 9px;min-height:26px;font-size:13px}
  .hex-rules{padding:15px 17px 18px}
}
@media(max-width:375px){
  .hex-name{gap:3px;padding-inline:6px 4px;font-size:12px;letter-spacing:0}
  .hex-name svg{width:14px}
}
</style>
