<script setup lang="ts">
import { Shrink, RefreshCw, Gem, WandSparkles, Flame, Swords, Coins, Zap, FlaskConical,
  Shuffle, Spade, Dice2, Crown, Snowflake, Layers3, Castle, Dices, Binary, FlameKindling, Eclipse } from 'lucide-vue-next'

defineProps<{kind:string}>()
const icons:Record<string,typeof Gem> = {
  basic:Shrink, refresh:RefreshCw, prism:Gem, mage:WandSparkles, lone:Flame, blade:Swords,
  wealth:Coins, glass:Zap, science:FlaskConical, upgrade:Shuffle, snow:Snowflake, giant:Layers3,
  ace:Spade, two:Dice2, king:Crown,
  stand:Castle, fate:Dices, numbers:Binary, faces:FlameKindling, duality:Eclipse
}
</script>

<template>
  <div class="hex-emblem" aria-hidden="true"><component :is="icons[kind] ?? Gem"/></div>
</template>

<style scoped>
.hex-emblem{position:relative;isolation:isolate;aspect-ratio:.87;display:grid;place-items:center;color:#f5f8ff}
.hex-emblem:before,.hex-emblem:after{content:'';position:absolute;inset:0;clip-path:polygon(50% 0,100% 25%,100% 75%,50% 100%,0 75%,0 25%);z-index:-1;
  background:conic-gradient(from 90deg,#a5ffff,#ffc1f3,#ffa7ca,#ffe9a2,#7deeff,#baacff,#a5ffff)}
.hex-emblem:after{inset:4%;background:conic-gradient(from 60deg,#403686,#143463 16.6%,#363785 16.6%,#342359 33.3%,
  #20295e 33.3%,#5952ac 50%,#164272 50%,#365b8a 66.6%,#277496 66.6%,#4957a5 83.3%,#333f7b 83.3%,#655aaa)}
.hex-emblem svg{width:51%;height:auto;stroke-width:1.7;filter:drop-shadow(0 0 6px #7dfcff)}
</style>
