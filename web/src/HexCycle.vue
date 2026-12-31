<script setup lang="ts">
import { computed } from 'vue'
import { Gem } from 'lucide-vue-next'
import type { Snapshot } from './game'

const props = defineProps<{cycle:NonNullable<Snapshot['hexCycle']>; active:boolean; playing:boolean}>()
const done = computed(()=>props.active ? props.cycle.normalHands : props.cycle.normalHands-props.cycle.remaining)
const label = computed(()=>{
  if (props.active) return '本手是海克斯'
  if (!props.cycle.remaining) return '下一手是海克斯'
  return `距海克斯还有 ${props.cycle.remaining} 手${props.playing?'（含本手）':''}`
})
</script>

<template>
  <div class="hex-cycle" :class="{ready:done===cycle.normalHands}" role="progressbar"
    aria-label="海克斯阶段" :aria-valuenow="done" :aria-valuemax="cycle.normalHands"
    :aria-valuetext="label" aria-live="polite">
    <div class="track" aria-hidden="true">
      <i v-for="i in cycle.normalHands" :key="i" :class="{filled:i<=done, current:playing && i===done+1}"/>
      <Gem :size="16"/>
    </div>
    <strong v-if="active || !cycle.remaining">{{label}}</strong>
    <span v-else>距海克斯还有 <b>{{cycle.remaining}}</b> 手<small v-if="playing">（含本手）</small></span>
  </div>
</template>

<style scoped>
.hex-cycle,.track{display:flex;align-items:center}
.hex-cycle{position:absolute;z-index:1;top:calc(var(--cycle-top) + 5px);left:50%;transform:translateX(-50%);
  gap:10px;white-space:nowrap;color:#e3edff;font-size:13px;line-height:20px;
  padding:3px 14px;background:linear-gradient(95deg,#092337f2,#171e3cee);
  border:1px solid #95d8ff38;border-radius:24px;pointer-events:none}
.track{gap:4px;color:#d1baff}
i{width:28px;height:5px;border-radius:3px;background:#42536b}
.filled{background:linear-gradient(95deg,#65ebd3,#7ddafa)}
.current{background:#275372;box-shadow:inset 0 0 0 1px #8cdeff}
b{color:#87f5e5;font:700 15px/1 "Segoe UI",sans-serif;font-variant-numeric:tabular-nums}
small{color:#b2c0d5;font-size:12px}
.ready{border-color:#b8acff85}
.ready .track{color:#fff0a4}
.ready i{background:linear-gradient(90deg,#74f3e5,#8cbfff)}
.ready i:nth-child(2){background:linear-gradient(90deg,#8cbfff,#ceaeff)}
.ready i:nth-child(3){background:linear-gradient(90deg,#ceaeff,#ffbada)}
strong{background:linear-gradient(100deg,#90fff3,#bddcff,#edc2ff,#ffe1b0);color:transparent;background-clip:text}
@media(max-width:760px),(max-aspect-ratio:10/11),(max-height:650px){
  .hex-cycle{gap:8px;padding:1px 11px;font-size:12px}
  i{width:21px;height:4px}
  small{font-size:11px}
}
</style>
