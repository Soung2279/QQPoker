<script setup lang="ts">
import { computed, useId } from 'vue'
const props = defineProps<{ code: string; wild?: boolean }>()
const symbol = useId()
const shapes: Record<string, string> = {
  h: 'M50 92C40 76 4 58 4 32C4 6 35-3 50 22C65-3 96 6 96 32C96 58 60 76 50 92Z',
  s: 'M50 3C41 20 5 35 5 60C5 83 32 87 45 71C44 81 39 89 33 95H67C61 89 56 81 55 71C68 87 95 83 95 60C95 35 59 20 50 3Z',
  d: 'M50 2L88 50L50 98L12 50Z',
  c: 'M50 5C27 5 22 30 37 43C17 31 0 49 6 67C11 83 33 87 45 71C44 82 38 91 32 95H68C62 91 56 82 55 71C67 87 89 83 94 67C100 49 83 31 63 43C78 30 73 5 50 5Z'
}
const suit = computed(() => props.code.slice(-1))
const rank = computed(() => props.code[0] === 'T' ? '10' : props.code[0])
const names: Record<string, string> = {h:'红桃',s:'黑桃',d:'方片',c:'梅花'}
</script>
<template>
  <div class="playing-card" :class="{back:code==='?',red:!wild&&(suit==='h'||suit==='d')}"
    :aria-label="code==='?'?'暗牌':(wild?'任意花色':names[suit])+rank" role="img">
    <svg viewBox="0 0 72 100" v-if="code!=='?'">
      <defs v-if="wild">
        <linearGradient :id="`${symbol}-color`" x2="1" y2="1">
          <stop stop-color="#0083bc"/><stop offset=".4" stop-color="#453ad7"/>
          <stop offset=".7" stop-color="#bb1e9c"/><stop offset="1" stop-color="#f6513a"/>
        </linearGradient>
      </defs>
      <g v-if="wild" :fill="`url(#${symbol}-color)`">
        <g v-for="position in ['translate(5,26) scale(.18)','rotate(180,36,50) translate(5,26) scale(.18)','translate(17,31) scale(.38)']"
          :key="position" :transform="position">
          <path v-for="(shape,key,i) in shapes" :key="key" class="wild-suit" :d="shape"
            :transform="`translate(${i%2*50},${Math.floor(i/2)*50}) scale(.5)`" :style="{'--i':i}"/>
        </g>
      </g>
      <g v-for="turn in [0,180]" :key="turn" :transform="`rotate(${turn},36,50)`">
        <text x="14" y="24" text-anchor="middle" font-size="24" font-weight="750"
          :letter-spacing="rank==='10'?-2:-1" :textLength="rank==='10'?23:undefined" lengthAdjust="spacingAndGlyphs">{{rank}}</text>
        <path v-if="!wild" :d="shapes[suit]" transform="translate(6,27) scale(.16)"/>
      </g>
      <path v-if="!wild" :d="shapes[suit]" transform="translate(19,33) scale(.34)"/>
    </svg>
    <svg v-else viewBox="0 0 72 100">
      <rect x="5" y="5" width="62" height="90" rx="4" fill="none" stroke="currentColor"/>
      <g fill="none" stroke="currentColor" stroke-width=".85">
        <path d="M10 50L36 11 62 50 36 89Z M8 33L24 8H8Z M64 33L48 8H64Z M8 67L24 92H8Z M64 67L48 92H64Z"/>
        <circle cx="36" cy="50" r="20"/>
      </g>
      <path :d="shapes.s" transform="translate(21,34) scale(.3)"/>
    </svg>
  </div>
</template>
<style>
.playing-card{width:var(--card, 64px);aspect-ratio:.72;flex:none;background:linear-gradient(125deg,#fff,#fffdf4 65%,#e6e7e5);
  border-radius:calc(var(--card,64px)*.087);color:#102238;box-shadow:0 2px 0 #b7bfc0,0 5px 10px #001b2785;position:relative}
.playing-card.red{color:#df3647}
.playing-card svg{display:block;width:100%;height:100%;fill:currentColor;font-family:Arial,sans-serif}
.playing-card.back{color:#ffdb84;border:2px solid #ffe8b8;background:
  repeating-linear-gradient(45deg,#7394c226 0 1px,transparent 1px 5px),
  repeating-linear-gradient(-45deg,#7394c226 0 1px,transparent 1px 5px),
  linear-gradient(145deg,#204886,#101b40)}
.playing-card.high{outline:2px solid #ffdb80;box-shadow:0 0 18px #fed06696;top:-4px}
.app:not(.no-motion) .wild-suit{transform:none;animation:wild-cycle 3.2s calc((var(--i) - 4)*.8s) linear infinite}
@keyframes wild-cycle{0%,19%,100%{opacity:1}25%,94%{opacity:0}}
</style>
