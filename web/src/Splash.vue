<script setup lang="ts">
import Card from './Card.vue'
</script>
<template>
  <div class="splash" aria-hidden="true">
    <div class="light"></div>
    <div class="fan">
      <Card code="?"/><Card code="Ah"/><Card code="As"/>
    </div>
    <div v-for="(n,i) in [4,2,1,3]" :key="i" :class="`tower tower${i}`">
      <i v-for="j in n" :key="j" class="chip" :style="{bottom:(j-1)*.108+'em'}"></i>
    </div>
    <b class="glint g1"></b><b class="glint g2"></b><b class="glint g3"></b><b class="glint g4"></b>
  </div>
</template>
<style>
.splash{font-size:min(.117vw,.148vh,1.46px);width:300em;height:146em;position:relative;isolation:isolate;margin:0 auto 12px}
.splash:before{position:absolute;content:'';inset:84% 9% -4%;background:radial-gradient(ellipse,#031d28bd,transparent 68%)}
.light{position:absolute;inset:-40% -5% -25%;background:radial-gradient(ellipse,#bffce32b,transparent 66%);z-index:-1}
.fan{position:absolute;bottom:13em;left:50%;--card:83em;animation:rise .55s .06s cubic-bezier(.2,.75,.2,1.2) both}
.fan .playing-card{position:absolute;bottom:0;left:-41.5em;transform-origin:50% 100%;box-shadow:0 1em 1em #bdc4c1,0 5em 12em #0015227a}
.fan .playing-card:first-child{transform:translate(-32em,1em) rotate(-24deg)}
.fan .playing-card:nth-child(2){transform:translate(-3em,-7em) rotate(-4deg)}
.fan .playing-card:nth-child(3){transform:translate(27em,-3em) rotate(18deg)}
.tower{position:absolute;bottom:6em;left:27em;width:47em;height:33em;filter:drop-shadow(0 5em 3em #06252f88)}
.chip{--base:#d6484b;--rim:#89232e;width:1em;height:1em;display:inline-block;border-radius:50%;vertical-align:middle;
 background:repeating-conic-gradient(#fff2cc 0 16deg,var(--base) 16deg 45deg);box-shadow:0 0 0 .045em var(--rim),0 .11em var(--rim);position:relative;flex:none}
.chip:before{content:'';position:absolute;inset:15%;border-radius:50%;background:var(--base);box-shadow:inset 0 0 0 .025em #fff1ac,inset 0 .06em .09em #26150555}
.chip:after{content:'♠';display:flex;position:absolute;inset:0;align-items:center;justify-content:center;color:#fff4d5;font:700 .55em Georgia}
.tower .chip{font-size:47em;transform:scaleY(.55) rotate(-12deg);position:absolute;left:0;box-shadow:0 0 0 .032em var(--rim),-.027em .16em var(--rim),-.032em .19em #140c16}
.tower1{left:60em;bottom:-1em}
.tower1 .chip,.tower3 .chip,.chip.gold{--base:#f6ad3c;--rim:#ab5b1e}
.tower2{left:192em;bottom:0}
.tower2 .chip{--base:#338aca;--rim:#204880}
.tower3{left:227em;bottom:10em}
.glint{position:absolute;width:15em;height:21em;clip-path:polygon(50% 0,62% 36%,100% 50%,62% 64%,50% 100%,38% 64%,0 50%,38% 36%);background:#ffe393;
 animation:glimmer 3.5s ease-in-out infinite alternate}
.g1{top:23%;left:9%}.g2{top:52%;left:3%;width:8em;height:12em;animation-delay:-2s}
.g3{top:8%;right:14%;width:10em;height:14em;animation-delay:-1s}.g4{top:39%;right:3%;animation-delay:-3s}
@keyframes glimmer{0%{opacity:.45;transform:scale(.7)}60%,100%{opacity:1;transform:scale(1)}}
@keyframes rise{from{opacity:0;transform:translateY(18em) scale(.87)}}
</style>
