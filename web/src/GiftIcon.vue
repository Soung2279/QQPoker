<script setup lang="ts">
import type { Gift } from './game'
defineProps<{item: Gift}>()
</script>
<template>
  <svg viewBox="0 0 64 64" aria-hidden="true" class="gift-icon">
    <g v-if="item==='tip'" transform="rotate(10 32 32)">
      <rect x="10" y="4" width="44" height="56" rx="7" fill="#c5222a" stroke="#8e1824" stroke-width="2"/>
      <rect x="13" y="7" width="38" height="50" rx="5" fill="#f93b31" stroke="#ffb142"/>
      <path d="M10 13Q10 4 17 4H47Q54 4 54 13V20Q32 38 10 20Z" fill="#ff6042" stroke="#ffbd48" stroke-width="2"/>
      <circle cx="32" cy="29" r="11" fill="#ae2917"/>
      <circle cx="32" cy="27" r="10" fill="#ffbc22" stroke="#fff097" stroke-width="2"/>
      <path d="M32 19Q34 26 40 27Q34 29 32 35Q30 29 24 27Q30 25 32 19" fill="#fff8af"/>
      <path d="M20 49H44" stroke="#ffc269" stroke-linecap="round" stroke-width="2"/>
    </g>
    <g v-else-if="item==='flower'" stroke-linejoin="round">
      <path d="M27 56Q21 47 7 42Q20 39 26 45Q24 37 31 24L36 26Q28 42 32 45Q37 35 52 38Q38 50 33 52L34 61L29 61Z"
        fill="#53bf73" stroke="#135750" stroke-width="2"/>
      <path d="M30 58Q26 43 33 29M30 51L40 43M27 51L17 45" stroke="#ade67a" fill="none" stroke-width="2"/>
      <g transform="translate(35 22) rotate(12)">
        <path v-for="n in 7" :key="n" :transform="`rotate(${n*360/7})`"
          d="M0 2C-15 -8 -9 -27 0 -19C10 -26 13 -7 0 2" fill="#ff6f93" stroke="#d62b64" stroke-width="1.5"/>
        <circle r="10" fill="#fa4269"/><circle r="8" fill="#ffbe37"/>
        <circle cy="-2" r="6" fill="#ffe480"/><circle cx="2" cy="-4" r="2" fill="white"/>
      </g>
    </g>
    <g v-else-if="item==='tomato'">
      <path d="M31 16C55 6 67 34 51 51Q33 66 15 53C-1 39 6 8 31 16" fill="#c4212d" stroke="#871728" stroke-width="2"/>
      <path d="M31 16C56 7 64 34 45 48C24 63 4 47 8 29Q12 12 31 16" fill="#ff4939"/>
      <path d="M15 27Q23 16 36 24Q23 23 14 38Q11 33 15 27" fill="#ff8464"/>
      <path d="M27 16L16 10L29 12L33 4L37 6L35 13L48 11L40 17L49 23L34 20L25 27L26 20L15 19Z" fill="#57bf58" stroke="#236237" stroke-width="1.7" stroke-linejoin="round"/>
      <ellipse cx="17" cy="30" rx="3" ry="5" transform="rotate(34 17 30)" fill="#fff7c4"/>
    </g>
    <g v-else transform="rotate(20 32 32)">
      <path d="M32 4C20 4 10 27 10 40A22 20 0 0 0 54 40C54 27 44 4 32 4" fill="#e9b577" stroke="#a66938" stroke-width="2"/>
      <path d="M32 5C21 5 11 27 11 40C11 58 41 63 47 43Q53 26 39 9Q36 5 32 5" fill="#ffedca"/>
      <path d="M17 34Q18 17 31 12Q22 21 23 34Q20 40 17 34" fill="#fff"/>
      <circle cx="32" cy="42" r="1.5" fill="#ecbe86"/><circle cx="37" cy="38" r="1" fill="#ecbe86"/>
    </g>
  </svg>
</template>
<style>
.gift-icon{width:38px;height:38px;filter:drop-shadow(0 3px 3px #04133766)}
</style>
